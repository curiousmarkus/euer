from ..db import row_to_dict
from .decisions import booking_write, record_booking
from .internal_transfers import validate_linked_expense_update
from .utils import is_private_account

USAGE_CONTRIBUTION_CATEGORY = "Fahrtkosten (Nutzungseinlage)"
COMMUTE_ALLOWANCE_CATEGORY = "Entfernungspauschale (Wohnung–Betriebsstätte)"


def classify_expense_private_paid(
    *,
    account: str | None,
    category_name: str | None,
    private_accounts: list[str],
    manual_override: bool = False,
    category_eur_key: str | None = None,
    commute_mode: str | None = None,
) -> tuple[bool, str]:
    """Klassifiziert eine Ausgabe als private Sacheinlage."""
    if manual_override:
        return (True, "manual")

    if category_eur_key == "vehicle_use_contribution" or (
        category_name and category_name == USAGE_CONTRIBUTION_CATEGORY
    ):
        return (True, "category_rule")

    if category_eur_key == "commute_allowance" or (
        category_name and category_name == COMMUTE_ALLOWANCE_CATEGORY
    ):
        if commute_mode == "private_car":
            return (True, "category_rule")
        if account:
            normalized = account.strip().lower()
            for item in private_accounts:
                if normalized == item.strip().lower():
                    return (True, "account_rule")
        return (False, "none")

    if account:
        normalized = account.strip().lower()
        for item in private_accounts:
            if normalized == item.strip().lower():
                return (True, "account_rule")

    return (False, "none")


def classify_income_private_received(
    *,
    account: str | None,
    private_accounts: list[str],
) -> tuple[bool, str]:
    """Klassifiziert eine Einnahme anhand von Privatkonten und reservierten Namen."""
    if is_private_account(account, private_accounts):
        return (True, "auto")
    return (False, "none")


@booking_write
def reconcile_private_expenses(
    conn,
    *,
    private_accounts: list[str],
    audit_user: str,
    year: int | None,
    dry_run: bool,
    auto_commit: bool = True,
) -> tuple[int, int, int, list[tuple[int, bool, str, bool, str]]]:
    query = "SELECT * FROM expenses WHERE deleted_at IS NULL"
    params: list[object] = []
    if year is not None:
        query += " AND strftime('%Y', COALESCE(payment_date, invoice_date)) = ?"
        params.append(str(year))
    query += " ORDER BY COALESCE(payment_date, invoice_date) ASC, id ASC"

    category_rows = conn.execute(
        "SELECT id, name, eur_key FROM categories WHERE type = 'expense'"
    ).fetchall()
    category_lookup = {row["id"]: (row["name"], row["eur_key"]) for row in category_rows}

    checked = 0
    changed = 0
    skipped_manual = 0
    changes: list[tuple[int, bool, str, bool, str]] = []

    rows = conn.execute(query, params).fetchall()
    for row in rows:
        checked += 1
        old_is_private_paid = bool(row["is_private_paid"])
        old_classification = row["private_classification"] or "none"

        if old_classification == "manual":
            skipped_manual += 1
            continue

        category_info = category_lookup.get(row["category_id"])
        category_name = category_info[0] if category_info else None
        category_eur_key = category_info[1] if category_info else None
        commute_mode = row["commute_mode"] if "commute_mode" in row.keys() else None
        new_is_private_paid, new_classification = classify_expense_private_paid(
            account=row["account"],
            category_name=category_name,
            private_accounts=private_accounts,
            category_eur_key=category_eur_key,
            commute_mode=commute_mode,
        )

        if new_is_private_paid == old_is_private_paid and new_classification == old_classification:
            continue

        changed += 1
        changes.append(
            (
                row["id"],
                old_is_private_paid,
                old_classification,
                new_is_private_paid,
                new_classification,
            )
        )

        if new_is_private_paid:
            validate_linked_expense_update(
                conn,
                expense_id=row["id"],
                new_account=row["account"],
                new_amount_eur=row["amount_eur"],
                new_payment_date=row["payment_date"],
                new_is_private_paid=True,
            )
        if dry_run:
            continue

        old_data = row_to_dict(row)

        conn.execute(
            """UPDATE expenses
               SET is_private_paid = ?, private_classification = ?
               WHERE id = ?""",
            (1 if new_is_private_paid else 0, new_classification, row["id"]),
        )
        record_booking(
            conn,
            "expenses",
            row["id"],
            "MIGRATE",
            record_uuid=row["uuid"],
            old_data=old_data,
            user=audit_user,
        )

    return checked, changed, skipped_manual, changes


@booking_write
def reconcile_private_income(
    conn,
    *,
    private_accounts: list[str],
    audit_user: str,
    year: int | None,
    dry_run: bool,
    auto_commit: bool = True,
) -> tuple[int, int, list[tuple[int, bool, str, bool, str]]]:
    query = "SELECT * FROM income WHERE deleted_at IS NULL"
    params: list[object] = []
    if year is not None:
        query += " AND strftime('%Y', COALESCE(payment_date, invoice_date)) = ?"
        params.append(str(year))
    query += " ORDER BY COALESCE(payment_date, invoice_date) ASC, id ASC"

    checked = 0
    changed = 0
    changes: list[tuple[int, bool, str, bool, str]] = []

    for row in conn.execute(query, params).fetchall():
        checked += 1
        old_is_private = bool(row["is_private_received"])
        old_classification = row["private_classification"] or "none"

        new_is_private, new_classification = classify_income_private_received(
            account=row["account"],
            private_accounts=private_accounts,
        )

        if new_is_private == old_is_private and new_classification == old_classification:
            continue

        changed += 1
        changes.append(
            (
                row["id"],
                old_is_private,
                old_classification,
                new_is_private,
                new_classification,
            )
        )

        if dry_run:
            continue

        old_data = row_to_dict(row)
        conn.execute(
            """UPDATE income
               SET is_private_received = ?, private_classification = ?
               WHERE id = ?""",
            (1 if new_is_private else 0, new_classification, row["id"]),
        )
        record_booking(
            conn,
            "income",
            row["id"],
            "MIGRATE",
            record_uuid=row["uuid"],
            old_data=old_data,
            user=audit_user,
        )

    return checked, changed, changes
