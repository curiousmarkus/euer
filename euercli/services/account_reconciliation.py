from __future__ import annotations

import calendar
import sqlite3
from decimal import Decimal, InvalidOperation

from ..db import register_db_functions
from .errors import ValidationError
from .utils import validate_business_account, validate_cent_amount

CENT = Decimal("0.01")


def _dec(value: object) -> Decimal:
    try:
        result = Decimal(str(value or 0)).quantize(CENT)
    except InvalidOperation as exc:
        raise ValidationError(
            f"Ungültiger Betrag im Kontoauszug: {value}", code="invalid_amount"
        ) from exc
    if not result.is_finite():
        raise ValidationError(f"Ungültiger Betrag im Kontoauszug: {value}", code="invalid_amount")
    return result


def reconcile_account(
    conn: sqlite3.Connection,
    *,
    account: str,
    year: int,
    month: int | None = None,
    opening_balance: float | None = None,
    closing_balance: float | None = None,
    private_accounts: list[str] | None = None,
) -> dict:
    """Erstellt einen rein lesenden Kontenabgleich für ein Betriebskonto."""
    norm_account = validate_business_account(
        account,
        private_accounts,
        field_label="Konto",
        required=True,
    )
    assert norm_account is not None

    if not 1 <= year <= 9999:
        raise ValidationError(
            f"Ungültiges Jahr: {year}. Erwartet 1 bis 9999.",
            code="invalid_year",
            details={"year": year},
        )
    if month is not None and not 1 <= month <= 12:
        raise ValidationError(
            f"Ungültiger Monat: {month}. Erwartet 1 bis 12.",
            code="invalid_month",
            details={"month": month},
        )

    if (opening_balance is None) != (closing_balance is None):
        raise ValidationError(
            "--opening-balance und --closing-balance müssen gemeinsam angegeben oder weggelassen werden.",
            code="incomplete_balances",
        )

    if opening_balance is not None and closing_balance is not None:
        opening_balance = validate_cent_amount(opening_balance, field_label="Anfangssaldo")
        closing_balance = validate_cent_amount(closing_balance, field_label="Endsaldo")

    if month is not None:
        last_day = calendar.monthrange(year, month)[1]
        period_start = f"{year:04d}-{month:02d}-01"
        period_end = f"{year:04d}-{month:02d}-{last_day:02d}"
    else:
        period_start = f"{year:04d}-01-01"
        period_end = f"{year:04d}-12-31"

    register_db_functions(conn)

    conn.execute("SAVEPOINT reconcile_account")
    try:
        return _period_report(
            conn,
            norm_account,
            year,
            month,
            period_start,
            period_end,
            opening_balance,
            closing_balance,
        )
    finally:
        conn.execute("RELEASE reconcile_account")


def _period_report(
    conn, norm_account, year, month, period_start, period_end, opening_balance, closing_balance
):
    income_rows = conn.execute(
        """SELECT amount_eur
           FROM income
           WHERE is_private_received = 0 AND deleted_at IS NULL
             AND payment_date IS NOT NULL
             AND payment_date BETWEEN ? AND ?
             AND py_norm_account(account) = ?""",
        (period_start, period_end, norm_account),
    ).fetchall()
    income_sum = sum((_dec(r["amount_eur"]) for r in income_rows), Decimal("0.00"))

    expense_rows = conn.execute(
        """SELECT amount_eur
           FROM expenses
           WHERE is_private_paid = 0 AND deleted_at IS NULL
             AND payment_date IS NOT NULL
             AND payment_date BETWEEN ? AND ?
             AND py_norm_account(account) = ?""",
        (period_start, period_end, norm_account),
    ).fetchall()
    expense_sum = sum((_dec(r["amount_eur"]) for r in expense_rows), Decimal("0.00"))

    transfer_in_rows = conn.execute(
        """SELECT amount_eur
           FROM internal_transfers
           WHERE deleted_at IS NULL
             AND target_account = ?
             AND target_date IS NOT NULL
             AND target_date BETWEEN ? AND ?""",
        (norm_account, period_start, period_end),
    ).fetchall()
    transfer_in_sum = sum((_dec(r["amount_eur"]) for r in transfer_in_rows), Decimal("0.00"))

    transfer_out_rows = conn.execute(
        """SELECT amount_eur
           FROM internal_transfers
           WHERE deleted_at IS NULL
             AND source_account = ?
             AND source_date IS NOT NULL
             AND source_date BETWEEN ? AND ?""",
        (norm_account, period_start, period_end),
    ).fetchall()
    transfer_out_sum = -sum((_dec(r["amount_eur"]) for r in transfer_out_rows), Decimal("0.00"))

    deposit_rows = conn.execute(
        """SELECT amount_eur
           FROM private_transfers
           WHERE deleted_at IS NULL
             AND type = 'deposit'
             AND date BETWEEN ? AND ?
             AND py_norm_account(account) = ?""",
        (period_start, period_end, norm_account),
    ).fetchall()
    deposits_sum = sum((_dec(r["amount_eur"]) for r in deposit_rows), Decimal("0.00"))

    withdrawal_rows = conn.execute(
        """SELECT amount_eur
           FROM private_transfers
           WHERE deleted_at IS NULL
             AND type = 'withdrawal'
             AND date BETWEEN ? AND ?
             AND py_norm_account(account) = ?""",
        (period_start, period_end, norm_account),
    ).fetchall()
    withdrawals_sum = -sum((_dec(r["amount_eur"]) for r in withdrawal_rows), Decimal("0.00"))

    movement = (
        income_sum
        + expense_sum
        + transfer_in_sum
        + transfer_out_sum
        + deposits_sum
        + withdrawals_sum
    )

    pending_rows = conn.execute(
        """SELECT id, uuid, source_account, target_account, amount_eur, source_date, target_date, reference
           FROM internal_transfers
           WHERE deleted_at IS NULL
             AND (source_date IS NULL OR target_date IS NULL)
             AND (source_account = ? OR target_account = ?)
           ORDER BY COALESCE(source_date, target_date) ASC, id ASC""",
        (norm_account, norm_account),
    ).fetchall()

    pending_transfers: list[dict] = []
    has_missing_side_on_account = False
    for row in pending_rows:
        missing_side = "target" if row["source_date"] is not None else "source"
        known_date = row["source_date"] or row["target_date"]
        known_account = row["source_account"] if row["source_date"] else row["target_account"]
        missing_account = (
            row["target_account"] if missing_side == "target" else row["source_account"]
        )

        include = False
        if norm_account == missing_account and known_date <= period_end:
            include = True
        elif norm_account == known_account and period_start <= known_date <= period_end:
            include = True

        if not include:
            continue

        if norm_account == missing_account:
            has_missing_side_on_account = True

        pending_transfers.append(
            {
                "id": int(row["id"]),
                "uuid": row["uuid"],
                "source_account": row["source_account"],
                "target_account": row["target_account"],
                "amount_eur": float(_dec(row["amount_eur"])),
                "source_date": row["source_date"],
                "target_date": row["target_date"],
                "reference": row["reference"],
                "missing_side": missing_side,
            }
        )

    unassigned: list[dict] = []
    for row in conn.execute(
        """SELECT id, uuid, payment_date AS item_date, amount_eur
           FROM income
           WHERE deleted_at IS NULL
             AND payment_date IS NOT NULL
             AND payment_date BETWEEN ? AND ?
             AND COALESCE(is_private_received, 0) = 0
             AND (account IS NULL OR TRIM(account) = '')
           ORDER BY payment_date ASC, id ASC""",
        (period_start, period_end),
    ).fetchall():
        unassigned.append(
            {
                "table": "income",
                "id": int(row["id"]),
                "uuid": row["uuid"],
                "date": row["item_date"],
                "amount_eur": float(_dec(row["amount_eur"])),
            }
        )

    for row in conn.execute(
        """SELECT id, uuid, payment_date AS item_date, amount_eur
           FROM expenses
           WHERE deleted_at IS NULL
             AND payment_date IS NOT NULL
             AND payment_date BETWEEN ? AND ?
             AND COALESCE(is_private_paid, 0) = 0
             AND (account IS NULL OR TRIM(account) = '')
           ORDER BY payment_date ASC, id ASC""",
        (period_start, period_end),
    ).fetchall():
        unassigned.append(
            {
                "table": "expenses",
                "id": int(row["id"]),
                "uuid": row["uuid"],
                "date": row["item_date"],
                "amount_eur": float(_dec(row["amount_eur"])),
            }
        )

    for row in conn.execute(
        """SELECT id, uuid, date AS item_date, type, amount_eur
           FROM private_transfers
           WHERE deleted_at IS NULL
             AND date BETWEEN ? AND ?
             AND (account IS NULL OR TRIM(account) = '')
           ORDER BY date ASC, id ASC""",
        (period_start, period_end),
    ).fetchall():
        unassigned.append(
            {
                "table": "private_transfers",
                "id": int(row["id"]),
                "uuid": row["uuid"],
                "date": row["item_date"],
                "type": row["type"],
                "amount_eur": float(_dec(row["amount_eur"])),
            }
        )

    expected_closing: float | None = None
    difference: float | None = None
    open_dec: float | None = None
    close_dec: float | None = None
    if opening_balance is not None and closing_balance is not None:
        open_d = _dec(opening_balance)
        close_d = _dec(closing_balance)
        expected_d = open_d + movement
        diff_d = close_d - expected_d
        open_dec = float(open_d)
        close_dec = float(close_d)
        expected_closing = float(expected_d)
        difference = float(diff_d)

        if unassigned or has_missing_side_on_account:
            status = "needs_review"
        elif diff_d != Decimal("0.00"):
            status = "mismatch"
        else:
            status = "matched"
    else:
        status = "movements_only"

    return {
        "account": norm_account,
        "year": year,
        "month": month,
        "period_start": period_start,
        "period_end": period_end,
        "status": status,
        "opening_balance": open_dec,
        "closing_balance": close_dec,
        "components": {
            "income": float(income_sum),
            "expenses": float(expense_sum),
            "transfer_in": float(transfer_in_sum),
            "transfer_out": float(transfer_out_sum),
            "deposits": float(deposits_sum),
            "withdrawals": float(withdrawals_sum),
        },
        "movement_eur": float(movement),
        "expected_closing_balance": expected_closing,
        "difference_eur": difference,
        "pending_transfers": pending_transfers,
        "unassigned": unassigned,
    }
