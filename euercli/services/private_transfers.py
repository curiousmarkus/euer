from __future__ import annotations

import sqlite3
import uuid
from decimal import Decimal

from ..db import row_to_dict
from ..utils import compute_hash
from .decisions import booking_write, record_booking, validate_decision
from .errors import RecordNotFoundError, ValidationError
from .expenses import row_to_expense
from .income import row_to_income
from .models import Expense, Income, PrivateTransfer
from .utils import get_optional, validate_business_account

UNSET = object()
CENT = Decimal("0.01")


def _dec(value: object) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT)


def _row_to_private_transfer(row: sqlite3.Row) -> PrivateTransfer:
    return PrivateTransfer(
        id=row["id"],
        uuid=row["uuid"],
        date=row["date"],
        type=row["type"],
        amount_eur=row["amount_eur"],
        description=row["description"],
        account=get_optional(row, "account"),
        notes=get_optional(row, "notes"),
        related_expense_id=get_optional(row, "related_expense_id"),
        hash=get_optional(row, "hash"),
        deleted_at=get_optional(row, "deleted_at"),
    )


@booking_write
def create_private_transfer(
    conn: sqlite3.Connection,
    *,
    date: str,
    transfer_type: str,
    amount_eur: float,
    description: str,
    account: str | None = None,
    private_accounts: list[str] | None = None,
    notes: str | None = None,
    reasoning: str | None = None,
    assumptions: list[str] | None = None,
    related_expense_id: int | None = None,
    audit_user: str,
) -> PrivateTransfer:
    reasoning, assumptions = validate_decision(reasoning, assumptions)
    if transfer_type not in {"deposit", "withdrawal"}:
        raise ValidationError(
            "Typ muss 'deposit' oder 'withdrawal' sein.",
            code="invalid_type",
            details={"type": transfer_type},
        )
    if amount_eur <= 0:
        raise ValidationError(
            "Betrag muss positiv sein.",
            code="invalid_amount",
            details={"amount_eur": amount_eur},
        )
    if not description.strip():
        raise ValidationError(
            "Beschreibung darf nicht leer sein.",
            code="invalid_description",
        )

    resolved_account = validate_business_account(
        account,
        private_accounts,
        field_label="Konto",
        required=False,
    )

    if related_expense_id is not None:
        expense = conn.execute(
            "SELECT id FROM expenses WHERE id = ?",
            (related_expense_id,),
        ).fetchone()
        if not expense:
            raise ValidationError(
                f"Ausgabe #{related_expense_id} nicht gefunden.",
                code="expense_not_found",
                details={"related_expense_id": related_expense_id},
            )

    tx_hash = compute_hash(date, description, amount_eur)
    existing = conn.execute(
        "SELECT id FROM private_transfers WHERE hash = ?",
        (tx_hash,),
    ).fetchone()
    if existing:
        raise ValidationError(
            f"Duplikat erkannt (ID {existing['id']})",
            code="duplicate",
            details={"existing_id": existing["id"]},
        )

    record_uuid = str(uuid.uuid4())
    cursor = conn.execute(
        """INSERT INTO private_transfers
           (uuid, date, type, amount_eur, description, account, notes, related_expense_id, hash)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            record_uuid,
            date,
            transfer_type,
            amount_eur,
            description,
            resolved_account,
            notes,
            related_expense_id,
            tx_hash,
        ),
    )
    record_id = cursor.lastrowid
    assert record_id is not None

    record_booking(
        conn,
        "private_transfers",
        record_id,
        "INSERT",
        record_uuid=record_uuid,
        reasoning=reasoning,
        assumptions=assumptions,
        user=audit_user,
    )

    return PrivateTransfer(
        id=record_id,
        uuid=record_uuid,
        date=date,
        type=transfer_type,
        amount_eur=amount_eur,
        description=description,
        account=resolved_account,
        notes=notes,
        related_expense_id=related_expense_id,
        hash=tx_hash,
    )


def get_private_transfer_list(
    conn: sqlite3.Connection,
    *,
    transfer_type: str | None = None,
    year: int | None = None,
    include_deleted: bool = False,
    trash_only: bool = False,
) -> list[PrivateTransfer]:
    query = """
        SELECT id, uuid, date, type, amount_eur, description, account, notes, related_expense_id, hash, deleted_at
        FROM private_transfers
        WHERE 1=1
    """
    params: list[object] = []

    if trash_only:
        query += " AND deleted_at IS NOT NULL"
    elif not include_deleted:
        query += " AND deleted_at IS NULL"

    if transfer_type:
        query += " AND type = ?"
        params.append(transfer_type)
    if year:
        query += " AND strftime('%Y', date) = ?"
        params.append(str(year))

    query += " ORDER BY date DESC, id DESC"

    rows = conn.execute(query, params).fetchall()
    return [_row_to_private_transfer(row) for row in rows]


def get_private_transfer_by_id(
    conn: sqlite3.Connection,
    transfer_id: int,
    include_deleted: bool = False,
) -> PrivateTransfer:
    query = """SELECT id, uuid, date, type, amount_eur, description, account, notes, related_expense_id, hash, deleted_at
           FROM private_transfers WHERE id = ?"""
    if not include_deleted:
        query += " AND deleted_at IS NULL"

    row = conn.execute(query, (transfer_id,)).fetchone()
    if not row:
        raise RecordNotFoundError(
            f"Privatvorgang #{transfer_id} nicht gefunden.",
            code="private_transfer_not_found",
            details={"id": transfer_id},
        )
    return _row_to_private_transfer(row)


@booking_write
def update_private_transfer(
    conn: sqlite3.Connection,
    transfer_id: int,
    *,
    date: str | None = None,
    amount_eur: float | None = None,
    description: str | None = None,
    account: str | None | object = UNSET,
    private_accounts: list[str] | None = None,
    notes: str | None = None,
    reasoning: str | None = None,
    assumptions: list[str] | None = None,
    related_expense_id: int | None | object = UNSET,
    audit_user: str,
) -> PrivateTransfer:
    reasoning, assumptions = validate_decision(reasoning, assumptions)
    row = conn.execute(
        "SELECT * FROM private_transfers WHERE id = ?",
        (transfer_id,),
    ).fetchone()
    if not row or (row["deleted_at"] is not None):
        raise RecordNotFoundError(
            f"Privatvorgang #{transfer_id} nicht gefunden.",
            code="private_transfer_not_found",
            details={"id": transfer_id},
        )

    old_data = row_to_dict(row)

    new_date = date if date else row["date"]
    new_amount = amount_eur if amount_eur is not None else row["amount_eur"]
    new_description = description if description is not None else row["description"]
    if account is UNSET:
        new_account = get_optional(row, "account")
    else:
        new_account = validate_business_account(
            account,  # type: ignore[arg-type]
            private_accounts,
            field_label="Konto",
            required=False,
        )
    new_notes = notes if notes is not None else row["notes"]
    if related_expense_id is UNSET:
        new_related_expense_id = row["related_expense_id"]
    else:
        new_related_expense_id = related_expense_id

    if new_amount <= 0:
        raise ValidationError(
            "Betrag muss positiv sein.",
            code="invalid_amount",
            details={"amount_eur": new_amount},
        )
    if not str(new_description).strip():
        raise ValidationError(
            "Beschreibung darf nicht leer sein.",
            code="invalid_description",
        )

    if new_related_expense_id is not None:
        expense = conn.execute(
            "SELECT id FROM expenses WHERE id = ?",
            (new_related_expense_id,),
        ).fetchone()
        if not expense:
            raise ValidationError(
                f"Ausgabe #{new_related_expense_id} nicht gefunden.",
                code="expense_not_found",
                details={"related_expense_id": new_related_expense_id},
            )

    new_hash = compute_hash(new_date, str(new_description), float(new_amount))

    existing = conn.execute(
        "SELECT id FROM private_transfers WHERE hash = ? AND id != ?",
        (new_hash, transfer_id),
    ).fetchone()
    if existing:
        raise ValidationError(
            f"Duplikat erkannt (ID {existing['id']})",
            code="duplicate",
            details={"existing_id": existing["id"]},
        )

    conn.execute(
        """UPDATE private_transfers SET
           date = ?, amount_eur = ?, description = ?, account = ?, notes = ?, related_expense_id = ?, hash = ?
           WHERE id = ?""",
        (
            new_date,
            new_amount,
            new_description,
            new_account,
            new_notes,
            new_related_expense_id,
            new_hash,
            transfer_id,
        ),
    )

    record_uuid = row["uuid"]
    record_booking(
        conn,
        "private_transfers",
        transfer_id,
        "UPDATE",
        record_uuid=record_uuid,
        old_data=old_data,
        reasoning=reasoning,
        assumptions=assumptions,
        user=audit_user,
    )

    return PrivateTransfer(
        id=transfer_id,
        uuid=record_uuid,
        date=new_date,
        type=row["type"],
        amount_eur=new_amount,
        description=str(new_description),
        account=new_account,
        notes=new_notes,
        related_expense_id=new_related_expense_id,
        hash=new_hash,
    )


@booking_write
def delete_private_transfer(
    conn: sqlite3.Connection,
    transfer_id: int,
    *,
    audit_user: str,
    purge: bool = False,
    auto_commit: bool = True,
) -> None:
    row = conn.execute(
        "SELECT * FROM private_transfers WHERE id = ?",
        (transfer_id,),
    ).fetchone()
    if not row:
        raise RecordNotFoundError(
            f"Privatvorgang #{transfer_id} nicht gefunden.",
            code="private_transfer_not_found",
            details={"id": transfer_id},
        )

    if not purge and row["deleted_at"] is not None:
        raise RecordNotFoundError(
            f"Privatvorgang #{transfer_id} ist bereits gelöscht.",
            code="private_transfer_already_deleted",
            details={"id": transfer_id},
        )

    old_data = row_to_dict(row)
    record_uuid = row["uuid"]

    if purge:
        conn.execute("DELETE FROM private_transfers WHERE id = ?", (transfer_id,))
        record_booking(
            conn,
            "private_transfers",
            transfer_id,
            "DELETE",
            record_uuid=record_uuid,
            old_data=old_data,
            user=audit_user,
        )
    else:
        conn.execute(
            "UPDATE private_transfers SET deleted_at = CURRENT_TIMESTAMP WHERE id = ?",
            (transfer_id,),
        )
        record_booking(
            conn,
            "private_transfers",
            transfer_id,
            "DELETE",
            record_uuid=record_uuid,
            old_data=old_data,
            user=audit_user,
        )


@booking_write
def restore_private_transfer(
    conn: sqlite3.Connection,
    transfer_id: int,
    *,
    audit_user: str,
    auto_commit: bool = True,
) -> PrivateTransfer:
    row = conn.execute(
        "SELECT * FROM private_transfers WHERE id = ?",
        (transfer_id,),
    ).fetchone()
    if not row:
        raise RecordNotFoundError(
            f"Privatvorgang #{transfer_id} nicht gefunden.",
            code="private_transfer_not_found",
            details={"id": transfer_id},
        )
    if row["deleted_at"] is None:
        raise ValidationError(
            f"Privatvorgang #{transfer_id} ist nicht gelöscht.",
            code="private_transfer_not_deleted",
            details={"id": transfer_id},
        )

    old_data = row_to_dict(row)
    record_uuid = row["uuid"]

    conn.execute(
        "UPDATE private_transfers SET deleted_at = NULL WHERE id = ?",
        (transfer_id,),
    )
    record_booking(
        conn,
        "private_transfers",
        transfer_id,
        "UPDATE",
        record_uuid=record_uuid,
        old_data=old_data,
        user=audit_user,
    )

    return get_private_transfer_by_id(conn, transfer_id)


def get_private_paid_expenses(
    conn: sqlite3.Connection,
    *,
    year: int | None = None,
) -> list[Expense]:
    query = """
        SELECT e.id, e.uuid, e.payment_date, e.invoice_date, e.vendor, e.category_id,
               c.name as category_name,
               c.eur_key as category_eur_key,
               e.amount_eur, e.account, e.receipt_name,
               e.foreign_amount, e.notes, e.rc_type, e.vat_input, e.vat_output,
               e.entertainment_tip_eur, e.entertainment_vat_status,
               e.is_private_paid, e.private_classification, e.hash,
               e.deleted_at
        FROM expenses e
        LEFT JOIN categories c ON e.category_id = c.id
        WHERE e.is_private_paid = 1
          AND e.payment_date IS NOT NULL
          AND e.deleted_at IS NULL
    """
    params: list[object] = []

    if year:
        query += " AND strftime('%Y', e.payment_date) = ?"
        params.append(str(year))

    query += " ORDER BY e.payment_date DESC, e.id DESC"

    rows = conn.execute(query, params).fetchall()
    return [row_to_expense(row) for row in rows]


def get_private_received_income(
    conn: sqlite3.Connection,
    *,
    year: int | None = None,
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
        WHERE i.is_private_received = 1
          AND i.payment_date IS NOT NULL
          AND i.deleted_at IS NULL
    """
    params: list[object] = []

    if year:
        query += " AND strftime('%Y', i.payment_date) = ?"
        params.append(str(year))

    query += " ORDER BY i.payment_date DESC, i.id DESC"

    rows = conn.execute(query, params).fetchall()
    return [row_to_income(row) for row in rows]


def get_private_summary(
    conn: sqlite3.Connection,
    *,
    year: int,
) -> dict:
    direct_dep_rows = conn.execute(
        """SELECT amount_eur
           FROM private_transfers
           WHERE type = 'deposit'
             AND strftime('%Y', date) = ?
             AND deleted_at IS NULL""",
        (str(year),),
    ).fetchall()
    direct_wdr_rows = conn.execute(
        """SELECT amount_eur
           FROM private_transfers
           WHERE type = 'withdrawal'
             AND strftime('%Y', date) = ?
             AND deleted_at IS NULL""",
        (str(year),),
    ).fetchall()
    exp_rows = conn.execute(
        """SELECT amount_eur
           FROM expenses
           WHERE is_private_paid = 1
             AND payment_date IS NOT NULL
             AND strftime('%Y', payment_date) = ?
             AND deleted_at IS NULL""",
        (str(year),),
    ).fetchall()
    inc_rows = conn.execute(
        """SELECT amount_eur
           FROM income
           WHERE is_private_received = 1
             AND payment_date IS NOT NULL
             AND strftime('%Y', payment_date) = ?
             AND deleted_at IS NULL""",
        (str(year),),
    ).fetchall()

    deposits_direct = sum((_dec(r["amount_eur"]) for r in direct_dep_rows), Decimal("0.00"))
    deposits_sacheinlagen = sum((-_dec(r["amount_eur"]) for r in exp_rows), Decimal("0.00"))
    withdrawals_direct = sum((_dec(r["amount_eur"]) for r in direct_wdr_rows), Decimal("0.00"))
    withdrawals_private_received = sum((_dec(r["amount_eur"]) for r in inc_rows), Decimal("0.00"))

    deposits_total = deposits_direct + deposits_sacheinlagen
    withdrawals_total = withdrawals_direct + withdrawals_private_received
    balance = deposits_total - withdrawals_total

    return {
        "deposits_direct": float(deposits_direct),
        "deposits_direct_count": len(direct_dep_rows),
        "deposits_private_paid": float(deposits_sacheinlagen),
        "deposits_private_paid_count": len(exp_rows),
        "deposits_total": float(deposits_total),
        "withdrawals_direct": float(withdrawals_direct),
        "withdrawals_direct_count": len(direct_wdr_rows),
        "withdrawals_private_received": float(withdrawals_private_received),
        "withdrawals_private_received_count": len(inc_rows),
        "withdrawals_total": float(withdrawals_total),
        "balance": float(balance),
    }
