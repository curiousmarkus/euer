from __future__ import annotations

import datetime
import sqlite3
import uuid

from ..db import row_to_dict
from ..utils import compute_hash
from .categories import get_category_by_name, resolve_ledger_account
from .decisions import booking_write, record_booking, validate_decision
from .duplicates import DuplicateAction, find_all_exact_duplicates
from .errors import RecordNotFoundError, ValidationError
from .eur import category_key_for_name, is_small_business_subset
from .models import Income, LedgerAccount
from .private_classification import classify_income_private_received
from .utils import (
    get_optional,
    hash_date,
    normalize_account_name,
    resolve_dates,
)
from .validation import (
    DEFAULT_AMOUNT_THRESHOLD,
    check_fuzzy_duplicate,
    validate_amount_threshold,
    validate_date_plausibility,
    validate_vat_math,
)
from .vat import (
    INCOME_CODE_BY_RATE,
    INCOME_RATE_BY_CODE,
    INCOME_VAT_CODES,
    OUTPUT_TAX_FREE_NO_VORSTEUER,
    included_vat_from_gross,
    validate_vat_code,
    validate_vat_rate,
)


def row_to_income(row: sqlite3.Row) -> Income:
    return Income(
        id=row["id"],
        uuid=row["uuid"],
        payment_date=get_optional(row, "payment_date"),
        invoice_date=get_optional(row, "invoice_date"),
        source=row["source"],
        amount_eur=row["amount_eur"],
        category_id=get_optional(row, "category_id"),
        category_name=get_optional(row, "category_name"),
        category_eur_line=None,
        category_eur_key=get_optional(row, "category_eur_key"),
        account=get_optional(row, "account"),
        ledger_account=get_optional(row, "ledger_account"),
        receipt_name=get_optional(row, "receipt_name"),
        invoice_number=get_optional(row, "invoice_number"),
        foreign_amount=get_optional(row, "foreign_amount"),
        notes=get_optional(row, "notes"),
        vat_output=get_optional(row, "vat_output"),
        vat_rate=get_optional(row, "vat_rate"),
        vat_code=get_optional(row, "vat_code"),
        is_private_received=bool(get_optional(row, "is_private_received") or 0),
        private_classification=get_optional(row, "private_classification") or "none",
        hash=get_optional(row, "hash"),
        deleted_at=get_optional(row, "deleted_at"),
    )


_row_to_income = row_to_income


def check_forwarding_guard(
    conn: sqlite3.Connection,
    *,
    amount_eur: float,
    payment_date: str | None,
    account: str | None,
    is_private_received: bool,
    allow_duplicate: bool,
    force: bool,
    exclude_id: int | None = None,
    after_id: int | None = None,
    warnings_out: list[str] | None = None,
) -> None:
    """Warnt oder blockiert, wenn eine positive Betriebseinnahme einer Privateinnahme ähnelt."""
    if not account or is_private_received or not payment_date or amount_eur <= 0:
        return

    try:
        bank_date = datetime.date.fromisoformat(payment_date)
    except ValueError:
        return

    window_start = datetime.date.fromordinal(max(1, bank_date.toordinal() - 7)).isoformat()
    target_cents = round(float(amount_eur) * 100)

    query = """
        SELECT id, payment_date, amount_eur
        FROM income
        WHERE deleted_at IS NULL
          AND COALESCE(is_private_received, 0) = 1
          AND payment_date IS NOT NULL
          AND payment_date BETWEEN ? AND ?
    """
    params: list[object] = [window_start, payment_date]
    if exclude_id is not None:
        query += " AND id != ?"
        params.append(exclude_id)
    if after_id is not None:
        query += " AND id > ?"
        params.append(after_id)
    query += " ORDER BY id ASC"

    db_candidates = [
        int(row["id"])
        for row in conn.execute(query, params).fetchall()
        if round(float(row["amount_eur"]) * 100) == target_cents
    ]

    if not db_candidates:
        return
    candidate_label = "Einnahme " + ", ".join(f"#{cid}" for cid in db_candidates)

    msg = (
        f"Möglicher Weiterleitungsfall ({candidate_label}): derselbe Centbetrag ({amount_eur:.2f} EUR) "
        f"ging im 7-Tage-Fenster bereits auf einem Privatkonto ein. "
        f"Falls es sich um eine Weiterleitung handelt, bitte 'euer add private-deposit' statt einer neuen Einnahme nutzen; "
        f"für eine eigenständige Einnahme mit --allow-duplicate bestätigen."
    )
    if not (allow_duplicate or force):
        raise ValidationError(
            msg,
            code="possible_private_forwarding",
            details={"candidate_ids": db_candidates},
        )
    if warnings_out is not None:
        warnings_out.append(
            f"Hinweis (Weiterleitungsprüfung): {candidate_label} mit {amount_eur:.2f} EUR "
            "auf Privatkonto im 7-Tage-Fenster vorhanden (kein private-deposit angelegt; "
            "als eigenständige Einnahme gebucht)."
        )


def _validate_tax_mode(tax_mode: str) -> None:
    if tax_mode not in {"small_business", "standard"}:
        raise ValidationError(
            f"Unbekannter Steuermodus: {tax_mode}",
            code="invalid_tax_mode",
            details={"tax_mode": tax_mode},
        )


def _resolve_income_vat_classification(
    *,
    amount_eur: float,
    tax_mode: str,
    legacy_vat: float | None,
    vat_output: float | None,
    vat_rate: float | None,
    vat_code: str | None,
    tax_free: bool,
    skip_vat_auto: bool,
) -> tuple[float | None, float | None, str | None]:
    _validate_tax_mode(tax_mode)

    manual_vat_output = vat_output if vat_output is not None else legacy_vat
    if tax_free and (vat_rate is not None or legacy_vat is not None):
        raise ValidationError(
            "--tax-free darf nicht mit --vat-rate oder --vat kombiniert werden.",
            code="tax_free_conflict",
        )
    if tax_free and vat_code not in {None, OUTPUT_TAX_FREE_NO_VORSTEUER}:
        raise ValidationError(
            "--tax-free widerspricht der angegebenen Steuerklasse.",
            code="tax_free_vat_code_conflict",
            details={"vat_code": vat_code},
        )
    if tax_free and manual_vat_output not in {None, 0, 0.0}:
        raise ValidationError(
            "Steuerfreie Einnahmen dürfen keine Umsatzsteuer enthalten.",
            code="tax_free_vat_output_conflict",
        )

    resolved_rate = validate_vat_rate(vat_rate)
    resolved_code = validate_vat_code(vat_code, INCOME_VAT_CODES)

    if tax_free:
        return 0.0, 0.0, OUTPUT_TAX_FREE_NO_VORSTEUER

    if resolved_code is not None:
        code_rate = INCOME_RATE_BY_CODE[resolved_code]
        if resolved_rate is not None and resolved_rate != code_rate:
            raise ValidationError(
                "Steuersatz passt nicht zur Steuerklasse.",
                code="vat_rate_code_mismatch",
                details={"vat_rate": resolved_rate, "vat_code": resolved_code},
            )
        resolved_rate = code_rate
    elif resolved_rate is not None:
        resolved_code = INCOME_CODE_BY_RATE[resolved_rate]
    elif tax_mode == "small_business":
        if manual_vat_output not in {None, 0, 0.0}:
            return None, float(manual_vat_output), None
        resolved_rate = 0.0
        resolved_code = OUTPUT_TAX_FREE_NO_VORSTEUER
    else:
        resolved_rate = 19.0
        resolved_code = INCOME_CODE_BY_RATE[resolved_rate]

    if resolved_code == OUTPUT_TAX_FREE_NO_VORSTEUER:
        if manual_vat_output not in {None, 0, 0.0}:
            raise ValidationError(
                "Steuerfreie Einnahmen dürfen keine Umsatzsteuer enthalten.",
                code="tax_free_vat_output_conflict",
            )
        return resolved_rate, 0.0, resolved_code

    if resolved_rate == 0.0:
        resolved_vat_output = float(manual_vat_output or 0.0)
    elif manual_vat_output is not None:
        resolved_vat_output = float(manual_vat_output)
    elif skip_vat_auto:
        resolved_vat_output = None
    else:
        resolved_vat_output = included_vat_from_gross(amount_eur, resolved_rate)

    return resolved_rate, resolved_vat_output, resolved_code


def _resolve_income_category(
    conn: sqlite3.Connection,
    *,
    category_name: str | None,
    ledger_account_key: str | None,
    ledger_accounts: list[LedgerAccount] | None,
) -> tuple[int | None, str | None, str | None, str | None]:
    resolved_category_name = category_name
    resolved_ledger_account_key: str | None = None

    if ledger_account_key is not None:
        resolved_ledger_account = resolve_ledger_account(
            conn,
            ledger_account_key,
            ledger_accounts or [],
            "income",
        )
        if category_name and category_name.lower() != resolved_ledger_account.category.lower():
            raise ValidationError(
                f"Buchungskonto '{resolved_ledger_account.key}' gehört zur Kategorie "
                f"'{resolved_ledger_account.category}', nicht zu '{category_name}'.",
                code="ledger_account_category_mismatch",
                details={
                    "ledger_account": resolved_ledger_account.key,
                    "ledger_category": resolved_ledger_account.category,
                    "category": category_name,
                },
            )
        resolved_category_name = resolved_ledger_account.category
        resolved_ledger_account_key = resolved_ledger_account.key

    category_id: int | None = None
    resolved_category_key: str | None = None
    if resolved_category_name:
        category = get_category_by_name(conn, resolved_category_name, "income")
        if not category:
            raise ValidationError(
                f"Kategorie '{resolved_category_name}' nicht gefunden.",
                code="category_not_found",
                details={"category": resolved_category_name, "type": "income"},
            )
        category_id = category.id
        resolved_category_name = category.name
        resolved_category_key = category.eur_key or category_key_for_name(
            category.name,
            "income",
        )

    return category_id, resolved_category_name, resolved_ledger_account_key, resolved_category_key


@booking_write
def create_income(
    conn: sqlite3.Connection,
    *,
    source: str,
    amount_eur: float,
    payment_date: str | None = None,
    invoice_date: str | None = None,
    date: str | None = None,
    category_name: str | None = None,
    ledger_account_key: str | None = None,
    ledger_accounts: list[LedgerAccount] | None = None,
    account: str | None = None,
    default_account: str | None = None,
    private_accounts: list[str] | None = None,
    foreign_amount: str | None = None,
    receipt_name: str | None = None,
    invoice_number: str | None = None,
    notes: str | None = None,
    reasoning: str | None = None,
    assumptions: list[str] | None = None,
    vat: float | None = None,
    vat_output: float | None = None,
    vat_rate: float | None = None,
    vat_code: str | None = None,
    tax_free: bool = False,
    tax_mode: str = "small_business",
    audit_user: str = "default",
    skip_vat_auto: bool = False,
    on_duplicate: DuplicateAction = DuplicateAction.RAISE,
    force: bool = False,
    allow_duplicate: bool = False,
    allow_exact_duplicate: bool = False,
    max_id: int | None = None,
    consumed_ids: set[int] | None = None,
    duplicate_cache: dict[tuple, list[int]] | None = None,
    amount_threshold: float = DEFAULT_AMOUNT_THRESHOLD,
    expected_is_private_received: bool | None = None,
    expected_private_classification: str | None = None,
    warnings_out: list[str] | None = None,
    auto_commit: bool = True,
) -> Income | None:
    reasoning, assumptions = validate_decision(reasoning, assumptions)
    resolved_payment_date, resolved_invoice_date = resolve_dates(
        payment_date=payment_date,
        invoice_date=invoice_date,
        legacy_date=date,
    )

    resolved_account = normalize_account_name(account)
    if resolved_account is None and default_account:
        resolved_account = normalize_account_name(default_account)
    is_private_received, private_classification = classify_income_private_received(
        account=resolved_account,
        private_accounts=private_accounts or [],
    )

    validate_date_plausibility(
        payment_date=resolved_payment_date,
        invoice_date=resolved_invoice_date,
    )
    validate_amount_threshold(
        amount_eur=amount_eur,
        threshold=amount_threshold,
        force=force,
    )

    (
        category_id,
        resolved_category_name,
        resolved_ledger_account_key,
        resolved_category_key,
    ) = _resolve_income_category(
        conn,
        category_name=category_name,
        ledger_account_key=ledger_account_key,
        ledger_accounts=ledger_accounts,
    )

    resolved_vat_rate, resolved_vat_output, resolved_vat_code = _resolve_income_vat_classification(
        amount_eur=amount_eur,
        tax_mode=tax_mode,
        legacy_vat=vat,
        vat_output=vat_output,
        vat_rate=vat_rate,
        vat_code=vat_code,
        tax_free=tax_free,
        skip_vat_auto=skip_vat_auto,
    )

    if (
        vat_rate is not None
        and vat_rate in (7.0, 19.0)
        and (vat is not None or vat_output is not None)
        and not tax_free
    ):
        raw_vat = vat if vat is not None else vat_output
        validate_vat_math(
            amount_eur=amount_eur,
            vat_rate=vat_rate,
            vat_amount=raw_vat,
        )

    if is_small_business_subset(resolved_category_key):
        if tax_mode != "small_business":
            raise ValidationError(
                "Zeile 13 ist ein Unterfeld für nicht steuerbare Kleinunternehmerumsätze.",
                code="small_business_subset_requires_small_business_mode",
            )
        if resolved_vat_output not in {None, 0, 0.0}:
            raise ValidationError(
                "Das Zeile-13-Unterfeld darf keine Umsatzsteuer enthalten.",
                code="small_business_subset_vat_conflict",
            )

    invoice_number = invoice_number.strip() or None if invoice_number is not None else None
    tx_hash = compute_hash(
        hash_date(resolved_payment_date, resolved_invoice_date),
        source,
        amount_eur,
        receipt_name or "",
        invoice_number,
    )
    matching_ids = find_all_exact_duplicates(
        conn,
        table_name="income",
        payment_date=resolved_payment_date,
        invoice_date=resolved_invoice_date,
        party=source,
        amount_eur=amount_eur,
        receipt_name=receipt_name,
        invoice_number=invoice_number,
        account=resolved_account,
        cache=duplicate_cache,
        max_id=(
            max_id
            if on_duplicate == DuplicateAction.SKIP
            and not (allow_duplicate or allow_exact_duplicate)
            else None
        ),
    )
    if matching_ids:
        if on_duplicate == DuplicateAction.SKIP and not (allow_duplicate or allow_exact_duplicate):
            if max_id is not None:
                candidates = [
                    m
                    for m in matching_ids
                    if m <= max_id and (consumed_ids is None or m not in consumed_ids)
                ]
            else:
                candidates = [
                    m for m in matching_ids if (consumed_ids is None or m not in consumed_ids)
                ]
            if candidates:
                if (
                    expected_is_private_received is not None
                    or expected_private_classification is not None
                ):
                    existing_row = conn.execute(
                        "SELECT is_private_received, private_classification FROM income WHERE id = ?",
                        (candidates[0],),
                    ).fetchone()
                    if existing_row is None or (
                        bool(existing_row["is_private_received"]),
                        existing_row["private_classification"] or "none",
                    ) != (
                        bool(expected_is_private_received),
                        expected_private_classification,
                    ):
                        raise ValidationError(
                            f"Privatklassifikation stimmt nicht mit bestehender Einnahme #{candidates[0]} überein.",
                            code="private_classification_mismatch",
                            details={"existing_id": candidates[0]},
                        )
                if consumed_ids is not None:
                    consumed_ids.add(candidates[0])
                return None
        elif not (allow_duplicate or allow_exact_duplicate or force):
            raise ValidationError(
                f"Duplikat erkannt (ID {matching_ids[0]})",
                code="duplicate",
                details={"existing_id": matching_ids[0]},
            )

    if on_duplicate == DuplicateAction.SKIP:
        check_fuzzy_duplicate(
            conn,
            table_name="income",
            name=source,
            amount_eur=amount_eur,
            date_val=resolved_payment_date or resolved_invoice_date,
            invoice_number=invoice_number,
            invoice_date=resolved_invoice_date,
            receipt_name=receipt_name,
            allow_duplicate=allow_duplicate,
            force=force,
            invoice_only=True,
        )
    else:
        check_fuzzy_duplicate(
            conn,
            table_name="income",
            name=source,
            amount_eur=amount_eur,
            date_val=resolved_payment_date or resolved_invoice_date,
            invoice_number=invoice_number.strip() or None if invoice_number else None,
            invoice_date=resolved_invoice_date,
            receipt_name=receipt_name,
            allow_duplicate=allow_duplicate,
            force=force,
        )

    if (
        expected_is_private_received is not None or expected_private_classification is not None
    ) and (is_private_received, private_classification) != (
        bool(expected_is_private_received),
        expected_private_classification,
    ):
        raise ValidationError(
            "Gelieferte Privatklassifikation stimmt nicht mit der aktuellen Konfiguration überein "
            f"(geliefert: {int(bool(expected_is_private_received))}/{expected_private_classification}, "
            f"erwartet: {int(is_private_received)}/{private_classification}).",
            code="private_classification_mismatch",
        )

    check_forwarding_guard(
        conn,
        amount_eur=amount_eur,
        payment_date=resolved_payment_date,
        account=resolved_account,
        is_private_received=is_private_received,
        allow_duplicate=allow_duplicate,
        force=force,
        warnings_out=warnings_out,
    )

    record_uuid = str(uuid.uuid4())

    collision = conn.execute(
        "SELECT id FROM income WHERE hash = ? LIMIT 1",
        (tx_hash,),
    ).fetchone()
    if collision:
        if not (
            allow_duplicate
            or allow_exact_duplicate
            or force
            or (on_duplicate == DuplicateAction.SKIP and max_id is not None)
        ):
            raise ValidationError(
                f"Duplikat erkannt (ID {collision['id']})",
                code="duplicate",
                details={"existing_id": collision["id"]},
            )
        base_hash = tx_hash
        suffix_idx = 1
        while conn.execute("SELECT 1 FROM income WHERE hash = ? LIMIT 1", (tx_hash,)).fetchone():
            suffix_idx += 1
            tx_hash = f"{base_hash}#{suffix_idx}"

    cursor = conn.execute(
        """INSERT INTO income
           (uuid, receipt_name, payment_date, invoice_date, invoice_number, source, category_id, amount_eur,
            account, ledger_account, foreign_amount, notes, vat_output, vat_rate, vat_code,
            is_private_received, private_classification, hash)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            record_uuid,
            receipt_name,
            resolved_payment_date,
            resolved_invoice_date,
            invoice_number,
            source,
            category_id,
            amount_eur,
            resolved_account,
            resolved_ledger_account_key,
            foreign_amount,
            notes,
            resolved_vat_output,
            resolved_vat_rate,
            resolved_vat_code,
            1 if is_private_received else 0,
            private_classification,
            tx_hash,
        ),
    )
    record_id = cursor.lastrowid
    assert record_id is not None

    record_booking(
        conn,
        "income",
        record_id,
        "INSERT",
        record_uuid=record_uuid,
        reasoning=reasoning,
        assumptions=assumptions,
        tax_mode=tax_mode,
        user=audit_user,
    )

    return Income(
        id=record_id,
        uuid=record_uuid,
        payment_date=resolved_payment_date,
        invoice_date=resolved_invoice_date,
        source=source,
        amount_eur=amount_eur,
        category_id=category_id,
        category_name=resolved_category_name,
        category_eur_key=resolved_category_key,
        account=resolved_account,
        ledger_account=resolved_ledger_account_key,
        receipt_name=receipt_name,
        invoice_number=invoice_number,
        foreign_amount=foreign_amount,
        notes=notes,
        vat_output=resolved_vat_output,
        vat_rate=resolved_vat_rate,
        vat_code=resolved_vat_code,
        is_private_received=is_private_received,
        private_classification=private_classification,
        hash=tx_hash,
    )


def list_income(
    conn: sqlite3.Connection,
    *,
    year: int | None = None,
    month: int | None = None,
    category_name: str | None = None,
    account: str | None = None,
    include_deleted: bool = False,
    trash_only: bool = False,
) -> list[Income]:
    query = """
        SELECT i.id, i.uuid, i.payment_date, i.invoice_date, i.source, i.category_id,
               c.name as category_name,
               c.eur_key as category_eur_key,
               i.amount_eur, i.account, i.ledger_account, i.receipt_name, i.invoice_number,
               i.foreign_amount, i.notes, i.vat_output, i.vat_rate, i.vat_code,
               i.is_private_received, i.private_classification, i.hash,
               i.deleted_at
        FROM income i
        LEFT JOIN categories c ON i.category_id = c.id
        WHERE 1=1
    """
    params: list[object] = []

    if trash_only:
        query += " AND i.deleted_at IS NOT NULL"
    elif not include_deleted:
        query += " AND i.deleted_at IS NULL"

    if year:
        query += " AND strftime('%Y', COALESCE(i.payment_date, i.invoice_date)) = ?"
        params.append(str(year))
    if month:
        query += " AND strftime('%m', COALESCE(i.payment_date, i.invoice_date)) = ?"
        params.append(f"{month:02d}")
    if category_name:
        query += " AND LOWER(c.name) = LOWER(?)"
        params.append(category_name)
    if account:
        norm_account = normalize_account_name(account)
        if norm_account:
            from ..db import register_db_functions

            register_db_functions(conn)
            query += " AND py_norm_account(i.account) = ?"
            params.append(norm_account)

    query += " ORDER BY COALESCE(i.payment_date, i.invoice_date) DESC, i.id DESC"

    rows = conn.execute(query, params).fetchall()
    return [_row_to_income(row) for row in rows]


def get_income_detail(
    conn: sqlite3.Connection,
    record_id: int,
    include_deleted: bool = False,
) -> Income:
    query = """SELECT i.id, i.uuid, i.payment_date, i.invoice_date, i.source, i.category_id,
                  c.name as category_name,
                  c.eur_key as category_eur_key,
                  i.amount_eur, i.account, i.ledger_account, i.receipt_name, i.invoice_number,
                  i.foreign_amount, i.notes, i.vat_output, i.vat_rate, i.vat_code,
                  i.is_private_received, i.private_classification, i.hash,
                  i.deleted_at
           FROM income i
           LEFT JOIN categories c ON i.category_id = c.id
           WHERE i.id = ?"""
    if not include_deleted:
        query += " AND i.deleted_at IS NULL"

    row = conn.execute(query, (record_id,)).fetchone()
    if not row:
        raise RecordNotFoundError(
            f"Einnahme #{record_id} nicht gefunden.",
            code="income_not_found",
            details={"id": record_id},
        )
    return _row_to_income(row)


@booking_write
def update_income(
    conn: sqlite3.Connection,
    *,
    record_id: int,
    payment_date: str | None = None,
    invoice_date: str | None = None,
    date: str | None = None,
    source: str | None = None,
    category_name: str | None = None,
    ledger_account_key: str | None = None,
    ledger_accounts: list[LedgerAccount] | None = None,
    amount_eur: float | None = None,
    account: str | None = None,
    private_accounts: list[str] | None = None,
    foreign_amount: str | None = None,
    receipt_name: str | None = None,
    invoice_number: str | None = None,
    notes: str | None = None,
    reasoning: str | None = None,
    assumptions: list[str] | None = None,
    vat: float | None = None,
    vat_rate: float | None = None,
    vat_code: str | None = None,
    tax_free: bool = False,
    tax_mode: str,
    audit_user: str,
    force: bool = False,
    allow_duplicate: bool = False,
    clear_payment_date: bool = False,
    amount_threshold: float = DEFAULT_AMOUNT_THRESHOLD,
    warnings_out: list[str] | None = None,
    auto_commit: bool = True,
) -> Income:
    reasoning, assumptions = validate_decision(reasoning, assumptions)
    if clear_payment_date and (payment_date is not None or date is not None):
        raise ValidationError(
            "--clear-payment-date darf nicht mit --payment-date oder --date kombiniert werden.",
            code="conflicting_date_options",
        )
    row = conn.execute(
        "SELECT * FROM income WHERE id = ?",
        (record_id,),
    ).fetchone()
    if not row or (row["deleted_at"] is not None):
        raise RecordNotFoundError(
            f"Einnahme #{record_id} nicht gefunden.",
            code="income_not_found",
            details={"id": record_id},
        )

    old_data = row_to_dict(row)

    # Nachträge dürfen historische Buchungswerte auch bei zwischenzeitlichem Moduswechsel erhalten.
    if (
        (reasoning is not None or notes is not None)
        and not tax_free
        and not clear_payment_date
        and all(
            field is None
            for field in (
                payment_date,
                invoice_date,
                date,
                source,
                category_name,
                ledger_account_key,
                amount_eur,
                account,
                foreign_amount,
                receipt_name,
                invoice_number,
                vat,
                vat_rate,
                vat_code,
            )
        )
    ):
        if notes is not None:
            conn.execute("UPDATE income SET notes=? WHERE id=?", (notes, record_id))
        record_booking(
            conn,
            "income",
            record_id,
            "UPDATE",
            record_uuid=row["uuid"],
            user=audit_user,
            old_data=old_data,
            reasoning=reasoning,
            assumptions=assumptions,
            tax_mode=tax_mode,
        )
        return get_income_detail(conn, record_id)

    new_receipt = receipt_name if receipt_name is not None else row["receipt_name"]
    new_invoice_number = (
        invoice_number.strip() or None if invoice_number is not None else row["invoice_number"]
    )
    new_payment_date = (
        None
        if clear_payment_date
        else (
            payment_date
            if payment_date is not None
            else (date if date is not None else row["payment_date"])
        )
    )
    new_invoice_date = invoice_date if invoice_date is not None else row["invoice_date"]
    new_payment_date, new_invoice_date = resolve_dates(
        payment_date=new_payment_date,
        invoice_date=new_invoice_date,
    )

    validate_date_plausibility(
        payment_date=new_payment_date,
        invoice_date=new_invoice_date,
    )
    if amount_eur is not None:
        validate_amount_threshold(
            amount_eur=amount_eur,
            threshold=amount_threshold,
            force=force,
        )

    new_source = source if source else row["source"]
    new_amount = amount_eur if amount_eur is not None else row["amount_eur"]
    new_foreign = foreign_amount if foreign_amount is not None else row["foreign_amount"]
    new_notes = notes if notes is not None else row["notes"]
    if account is not None:
        new_account = normalize_account_name(account)
        new_is_private_received, new_private_classification = classify_income_private_received(
            account=new_account,
            private_accounts=private_accounts or [],
        )
    else:
        new_account = get_optional(row, "account")
        new_is_private_received = bool(get_optional(row, "is_private_received") or 0)
        new_private_classification = get_optional(row, "private_classification") or "none"
    new_vat_output = row["vat_output"]
    new_vat_rate = get_optional(row, "vat_rate")
    new_vat_code = get_optional(row, "vat_code")

    explicit_tax_change = (
        vat is not None or vat_rate is not None or vat_code is not None or tax_free
    )
    recalc_existing_tax = (
        amount_eur is not None
        and not explicit_tax_change
        and new_vat_code in INCOME_RATE_BY_CODE
        and new_vat_code != OUTPUT_TAX_FREE_NO_VORSTEUER
    )
    if explicit_tax_change or recalc_existing_tax:
        if explicit_tax_change:
            base_vat_rate = vat_rate
            base_vat_code = vat_code
            if vat is not None and vat_rate is None and vat_code is None and not tax_free:
                base_vat_rate = new_vat_rate
                base_vat_code = new_vat_code
        else:
            base_vat_rate = new_vat_rate
            base_vat_code = new_vat_code

        new_vat_rate, new_vat_output, new_vat_code = _resolve_income_vat_classification(
            amount_eur=new_amount,
            tax_mode=tax_mode,
            legacy_vat=vat,
            vat_output=None,
            vat_rate=base_vat_rate,
            vat_code=base_vat_code,
            tax_free=tax_free,
            skip_vat_auto=False,
        )

        if vat_rate is not None and vat_rate in (7.0, 19.0) and vat is not None and not tax_free:
            validate_vat_math(
                amount_eur=new_amount,
                vat_rate=vat_rate,
                vat_amount=vat,
            )

    existing_category_name: str | None = None
    existing_category_key: str | None = None
    if row["category_id"]:
        cat_row = conn.execute(
            "SELECT name, eur_key FROM categories WHERE id = ?",
            (row["category_id"],),
        ).fetchone()
        if cat_row:
            existing_category_name = cat_row["name"]
            existing_category_key = cat_row["eur_key"] or category_key_for_name(
                cat_row["name"],
                "income",
            )

    resolved_category_name = existing_category_name
    resolved_category_key = existing_category_key
    resolved_ledger_account_key = get_optional(row, "ledger_account")
    if ledger_account_key is not None:
        (
            category_id,
            resolved_category_name,
            resolved_ledger_account_key,
            resolved_category_key,
        ) = _resolve_income_category(
            conn,
            category_name=category_name,
            ledger_account_key=ledger_account_key,
            ledger_accounts=ledger_accounts,
        )
    else:
        category_id = row["category_id"]
        if category_name:
            if resolved_ledger_account_key and ledger_accounts:
                resolved_ledger_account = resolve_ledger_account(
                    conn,
                    resolved_ledger_account_key,
                    ledger_accounts,
                    "income",
                )
                if category_name.lower() != resolved_ledger_account.category.lower():
                    raise ValidationError(
                        f"Buchungskonto '{resolved_ledger_account.key}' gehört zur Kategorie "
                        f"'{resolved_ledger_account.category}', nicht zu '{category_name}'.",
                        code="ledger_account_category_mismatch",
                        details={
                            "ledger_account": resolved_ledger_account.key,
                            "ledger_category": resolved_ledger_account.category,
                            "category": category_name,
                        },
                    )
            category = get_category_by_name(conn, category_name, "income")
            if not category:
                raise ValidationError(
                    f"Kategorie '{category_name}' nicht gefunden.",
                    code="category_not_found",
                    details={"category": category_name, "type": "income"},
                )
            category_id = category.id
            resolved_category_name = category.name
            resolved_category_key = category.eur_key or category_key_for_name(
                category.name,
                "income",
            )

    if is_small_business_subset(resolved_category_key):
        if tax_mode != "small_business" and (
            resolved_category_key != existing_category_key or explicit_tax_change
        ):
            raise ValidationError(
                "Zeile 13 ist ein Unterfeld für nicht steuerbare Kleinunternehmerumsätze.",
                code="small_business_subset_requires_small_business_mode",
            )
        if new_vat_output not in {None, 0, 0.0}:
            raise ValidationError(
                "Das Zeile-13-Unterfeld darf keine Umsatzsteuer enthalten.",
                code="small_business_subset_vat_conflict",
            )

    identity_fields_changed = clear_payment_date or any(
        x is not None
        for x in (
            source,
            amount_eur,
            payment_date,
            invoice_date,
            invoice_number,
            receipt_name,
            account,
        )
    )
    if identity_fields_changed:
        exact_matches = find_all_exact_duplicates(
            conn,
            table_name="income",
            payment_date=new_payment_date,
            invoice_date=new_invoice_date,
            party=new_source,
            amount_eur=new_amount,
            receipt_name=new_receipt,
            invoice_number=new_invoice_number,
            account=new_account,
            exclude_id=record_id,
        )
        if exact_matches:
            if not (allow_duplicate or force):
                raise ValidationError(
                    f"Duplikat erkannt (ID {exact_matches[0]})",
                    code="duplicate",
                    details={"existing_id": exact_matches[0]},
                )

        check_fuzzy_duplicate(
            conn,
            table_name="income",
            name=new_source,
            amount_eur=new_amount,
            date_val=new_payment_date or new_invoice_date,
            invoice_number=new_invoice_number,
            invoice_date=new_invoice_date,
            receipt_name=new_receipt,
            allow_duplicate=allow_duplicate,
            force=force,
            exclude_id=record_id,
        )

        check_forwarding_guard(
            conn,
            amount_eur=new_amount,
            payment_date=new_payment_date,
            account=new_account,
            is_private_received=new_is_private_received,
            allow_duplicate=allow_duplicate,
            force=force,
            exclude_id=record_id,
            warnings_out=warnings_out,
        )

    old_base_hash = compute_hash(
        hash_date(row["payment_date"], row["invoice_date"]),
        row["source"],
        row["amount_eur"],
        row["receipt_name"] or "",
        row["invoice_number"],
    )
    new_base_hash = compute_hash(
        hash_date(new_payment_date, new_invoice_date),
        new_source,
        new_amount,
        new_receipt or "",
        new_invoice_number,
    )

    if new_base_hash == old_base_hash:
        new_hash = row["hash"]
    else:
        new_hash = new_base_hash
        collision = conn.execute(
            "SELECT id FROM income WHERE hash = ? AND id != ? LIMIT 1",
            (new_hash, record_id),
        ).fetchone()
        if collision:
            if not (allow_duplicate or force):
                raise ValidationError(
                    f"Duplikat erkannt (ID {collision['id']})",
                    code="duplicate",
                    details={"existing_id": collision["id"]},
                )
            base_hash = new_hash
            suffix_idx = 1
            while conn.execute(
                "SELECT 1 FROM income WHERE hash = ? AND id != ? LIMIT 1",
                (new_hash, record_id),
            ).fetchone():
                suffix_idx += 1
                new_hash = f"{base_hash}#{suffix_idx}"

    conn.execute(
        """UPDATE income SET
           receipt_name = ?, payment_date = ?, invoice_date = ?, invoice_number = ?, source = ?,
           category_id = ?, amount_eur = ?, account = ?,
           ledger_account = ?, foreign_amount = ?, notes = ?,
           vat_output = ?, vat_rate = ?, vat_code = ?,
           is_private_received = ?, private_classification = ?, hash = ?
           WHERE id = ?""",
        (
            new_receipt,
            new_payment_date,
            new_invoice_date,
            new_invoice_number,
            new_source,
            category_id,
            new_amount,
            new_account,
            resolved_ledger_account_key,
            new_foreign,
            new_notes,
            new_vat_output,
            new_vat_rate,
            new_vat_code,
            1 if new_is_private_received else 0,
            new_private_classification,
            new_hash,
            record_id,
        ),
    )

    record_uuid = row["uuid"]

    record_booking(
        conn,
        "income",
        record_id,
        "UPDATE",
        record_uuid=record_uuid,
        old_data=old_data,
        reasoning=reasoning,
        assumptions=assumptions,
        tax_mode=tax_mode,
        user=audit_user,
    )

    return Income(
        id=record_id,
        uuid=record_uuid,
        payment_date=new_payment_date,
        invoice_date=new_invoice_date,
        source=new_source,
        amount_eur=new_amount,
        category_id=category_id,
        category_name=resolved_category_name,
        category_eur_key=resolved_category_key,
        account=new_account,
        ledger_account=resolved_ledger_account_key,
        receipt_name=new_receipt,
        invoice_number=new_invoice_number,
        foreign_amount=new_foreign,
        notes=new_notes,
        vat_output=new_vat_output,
        vat_rate=new_vat_rate,
        vat_code=new_vat_code,
        is_private_received=new_is_private_received,
        private_classification=new_private_classification,
        hash=new_hash,
    )


@booking_write
def delete_income(
    conn: sqlite3.Connection,
    *,
    record_id: int,
    audit_user: str,
    purge: bool = False,
    auto_commit: bool = True,
) -> None:
    row = conn.execute(
        "SELECT * FROM income WHERE id = ?",
        (record_id,),
    ).fetchone()
    if not row:
        raise RecordNotFoundError(
            f"Einnahme #{record_id} nicht gefunden.",
            code="income_not_found",
            details={"id": record_id},
        )

    if not purge and row["deleted_at"] is not None:
        raise RecordNotFoundError(
            f"Einnahme #{record_id} ist bereits gelöscht.",
            code="income_already_deleted",
            details={"id": record_id},
        )

    old_data = row_to_dict(row)
    record_uuid = row["uuid"]

    if purge:
        conn.execute("DELETE FROM income WHERE id = ?", (record_id,))
        record_booking(
            conn,
            "income",
            record_id,
            "DELETE",
            record_uuid=record_uuid,
            old_data=old_data,
            user=audit_user,
        )
    else:
        conn.execute(
            "UPDATE income SET deleted_at = CURRENT_TIMESTAMP WHERE id = ?",
            (record_id,),
        )
        record_booking(
            conn,
            "income",
            record_id,
            "DELETE",
            record_uuid=record_uuid,
            old_data=old_data,
            user=audit_user,
        )


@booking_write
def restore_income(
    conn: sqlite3.Connection,
    *,
    record_id: int,
    audit_user: str,
    auto_commit: bool = True,
) -> Income:
    row = conn.execute(
        "SELECT * FROM income WHERE id = ?",
        (record_id,),
    ).fetchone()
    if not row:
        raise RecordNotFoundError(
            f"Einnahme #{record_id} nicht gefunden.",
            code="income_not_found",
            details={"id": record_id},
        )
    if row["deleted_at"] is None:
        raise ValidationError(
            f"Einnahme #{record_id} ist nicht gelöscht.",
            code="income_not_deleted",
            details={"id": record_id},
        )

    old_data = row_to_dict(row)
    record_uuid = row["uuid"]

    conn.execute(
        "UPDATE income SET deleted_at = NULL WHERE id = ?",
        (record_id,),
    )
    record_booking(
        conn,
        "income",
        record_id,
        "UPDATE",
        record_uuid=record_uuid,
        old_data=old_data,
        user=audit_user,
    )

    return get_income_detail(conn, record_id)
