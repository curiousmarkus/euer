from __future__ import annotations

import sqlite3
import uuid

from ..constants import DEFAULT_USER
from ..db import log_audit, row_to_dict
from .decisions import booking_write
from .errors import RecordNotFoundError, ValidationError
from .models import InternalTransfer
from .utils import (
    get_optional,
    normalize_account_name,
    validate_business_account,
    validate_cent_amount,
    validate_iso_date,
)

UNSET = object()


def _row_to_internal_transfer(row: sqlite3.Row) -> InternalTransfer:
    return InternalTransfer(
        id=row["id"],
        uuid=row["uuid"],
        source_account=row["source_account"],
        target_account=row["target_account"],
        amount_eur=float(row["amount_eur"]),
        source_date=get_optional(row, "source_date"),
        target_date=get_optional(row, "target_date"),
        reference=get_optional(row, "reference"),
        fee_expense_id=get_optional(row, "fee_expense_id"),
        notes=get_optional(row, "notes"),
        created_at=get_optional(row, "created_at"),
        deleted_at=get_optional(row, "deleted_at"),
    )


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def validate_fee_expense_link(
    conn: sqlite3.Connection,
    *,
    fee_expense_id: int,
    source_account: str,
    exclude_transfer_id: int | None = None,
) -> sqlite3.Row:
    """Prüft, ob eine Ausgabe als Gebühr auf dem Quellkonto verknüpft werden darf."""
    expense = conn.execute(
        "SELECT * FROM expenses WHERE id = ?",
        (fee_expense_id,),
    ).fetchone()
    if not expense or expense["deleted_at"] is not None:
        raise ValidationError(
            f"Gebührenausgabe #{fee_expense_id} nicht gefunden oder gelöscht.",
            code="fee_expense_not_found",
            details={"fee_expense_id": fee_expense_id},
        )
    if float(expense["amount_eur"]) >= 0:
        raise ValidationError(
            f"Gebührenausgabe #{fee_expense_id} muss negativ sein (ist {expense['amount_eur']:.2f} EUR).",
            code="invalid_fee_expense_amount",
            details={"fee_expense_id": fee_expense_id, "amount_eur": expense["amount_eur"]},
        )
    if not expense["payment_date"]:
        raise ValidationError(
            f"Gebührenausgabe #{fee_expense_id} ist noch unbezahlt (Wertstellungsdatum fehlt).",
            code="unpaid_fee_expense",
            details={"fee_expense_id": fee_expense_id},
        )
    if bool(get_optional(expense, "is_private_paid")):
        raise ValidationError(
            f"Gebührenausgabe #{fee_expense_id} ist als privat bezahlt markiert und kann keinem Transfer zugeordnet werden.",
            code="private_fee_expense",
            details={"fee_expense_id": fee_expense_id},
        )
    exp_account = normalize_account_name(get_optional(expense, "account"))
    if exp_account != source_account:
        raise ValidationError(
            f"Gebührenausgabe #{fee_expense_id} gehört zu Konto '{exp_account or '-'}', "
            f"nicht zum Quellkonto '{source_account}'.",
            code="fee_expense_account_mismatch",
            details={
                "fee_expense_id": fee_expense_id,
                "expense_account": exp_account,
                "source_account": source_account,
            },
        )
    query = "SELECT id FROM internal_transfers WHERE fee_expense_id = ? AND deleted_at IS NULL"
    params: list[object] = [fee_expense_id]
    if exclude_transfer_id is not None:
        query += " AND id != ?"
        params.append(exclude_transfer_id)
    existing = conn.execute(query, params).fetchone()
    if existing:
        raise ValidationError(
            f"Gebührenausgabe #{fee_expense_id} ist bereits mit Transfer #{existing['id']} verknüpft.",
            code="fee_expense_already_linked",
            details={"fee_expense_id": fee_expense_id, "transfer_id": existing["id"]},
        )
    return expense


def _validate_transfer_fields(
    conn: sqlite3.Connection,
    *,
    source_account: str | None,
    target_account: str | None,
    amount_eur: object,
    source_date: str | None,
    target_date: str | None,
    reference: str | None,
    fee_expense_id: int | None,
    notes: str | None,
    private_accounts: list[str] | None,
    exclude_transfer_id: int | None = None,
) -> tuple[str, str, float, str | None, str | None, str | None, int | None, str | None]:
    norm_source = validate_business_account(
        source_account,
        private_accounts,
        field_label="Quellkonto",
        required=True,
    )
    norm_target = validate_business_account(
        target_account,
        private_accounts,
        field_label="Zielkonto",
        required=True,
    )
    assert norm_source is not None and norm_target is not None
    if norm_source == norm_target:
        raise ValidationError(
            f"Quellkonto und Zielkonto dürfen nicht identisch sein ('{norm_source}').",
            code="same_transfer_accounts",
            details={"account": norm_source},
        )

    valid_amount = validate_cent_amount(amount_eur, positive_only=True, field_label="Betrag")
    norm_source_date = validate_iso_date(source_date, field_label="Quell-Wertstellung")
    norm_target_date = validate_iso_date(target_date, field_label="Ziel-Wertstellung")
    if not norm_source_date and not norm_target_date:
        raise ValidationError(
            "Mindestens eines von Quell- oder Ziel-Wertstellung muss gesetzt sein.",
            code="missing_transfer_dates",
        )

    norm_ref = _normalize_optional_text(reference)
    norm_notes = _normalize_optional_text(notes)

    if norm_ref is not None:
        ref_query = """
            SELECT id FROM internal_transfers
            WHERE source_account = ? AND target_account = ? AND reference = ?
              AND deleted_at IS NULL
        """
        ref_params: list[object] = [norm_source, norm_target, norm_ref]
        if exclude_transfer_id is not None:
            ref_query += " AND id != ?"
            ref_params.append(exclude_transfer_id)
        existing_ref = conn.execute(ref_query, ref_params).fetchone()
        if existing_ref:
            raise ValidationError(
                f"Referenz '{norm_ref}' für {norm_source} -> {norm_target} gehört bereits zu Transfer #{existing_ref['id']}.",
                code="duplicate_transfer_reference",
                details={
                    "existing_id": existing_ref["id"],
                    "source_account": norm_source,
                    "target_account": norm_target,
                    "reference": norm_ref,
                },
            )

    if fee_expense_id is not None:
        validate_fee_expense_link(
            conn,
            fee_expense_id=fee_expense_id,
            source_account=norm_source,
            exclude_transfer_id=exclude_transfer_id,
        )

    return (
        norm_source,
        norm_target,
        valid_amount,
        norm_source_date,
        norm_target_date,
        norm_ref,
        fee_expense_id,
        norm_notes,
    )


@booking_write
def create_internal_transfer(
    conn: sqlite3.Connection,
    *,
    source_account: str,
    target_account: str,
    amount_eur: float,
    source_date: str | None = None,
    target_date: str | None = None,
    reference: str | None = None,
    fee_expense_id: int | None = None,
    notes: str | None = None,
    record_uuid: str | None = None,
    private_accounts: list[str] | None = None,
    audit_user: str = DEFAULT_USER,
    auto_commit: bool = True,
) -> InternalTransfer:
    (
        norm_source,
        norm_target,
        valid_amount,
        norm_source_date,
        norm_target_date,
        norm_ref,
        valid_fee_id,
        norm_notes,
    ) = _validate_transfer_fields(
        conn,
        source_account=source_account,
        target_account=target_account,
        amount_eur=amount_eur,
        source_date=source_date,
        target_date=target_date,
        reference=reference,
        fee_expense_id=fee_expense_id,
        notes=notes,
        private_accounts=private_accounts,
    )

    if record_uuid is not None:
        try:
            resolved_uuid = str(uuid.UUID(str(record_uuid).strip()))
        except ValueError as exc:
            raise ValidationError(
                f"Ungültige Transfer-UUID: {record_uuid}",
                code="invalid_uuid",
                details={"uuid": record_uuid},
            ) from exc
        existing_uuid = conn.execute(
            "SELECT id, deleted_at FROM internal_transfers WHERE uuid = ?",
            (resolved_uuid,),
        ).fetchone()
        if existing_uuid:
            raise ValidationError(
                f"UUID '{resolved_uuid}' ist bereits vergeben (Transfer #{existing_uuid['id']}).",
                code="uuid_conflict",
                details={"existing_id": existing_uuid["id"], "uuid": resolved_uuid},
            )
    else:
        resolved_uuid = str(uuid.uuid4())

    cursor = conn.execute(
        """INSERT INTO internal_transfers
           (uuid, source_account, target_account, amount_eur, source_date, target_date,
            reference, fee_expense_id, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            resolved_uuid,
            norm_source,
            norm_target,
            valid_amount,
            norm_source_date,
            norm_target_date,
            norm_ref,
            valid_fee_id,
            norm_notes,
        ),
    )
    record_id = cursor.lastrowid
    assert record_id is not None

    row = conn.execute("SELECT * FROM internal_transfers WHERE id = ?", (record_id,)).fetchone()
    assert row is not None
    log_audit(
        conn,
        "internal_transfers",
        record_id,
        "INSERT",
        record_uuid=resolved_uuid,
        new_data=row_to_dict(row),
        user=audit_user,
    )
    return _row_to_internal_transfer(row)


def get_internal_transfer_by_id(
    conn: sqlite3.Connection,
    transfer_id: int,
    *,
    include_deleted: bool = False,
) -> InternalTransfer:
    query = "SELECT * FROM internal_transfers WHERE id = ?"
    if not include_deleted:
        query += " AND deleted_at IS NULL"
    row = conn.execute(query, (transfer_id,)).fetchone()
    if not row:
        raise RecordNotFoundError(
            f"Transfer #{transfer_id} nicht gefunden.",
            code="internal_transfer_not_found",
            details={"id": transfer_id},
        )
    return _row_to_internal_transfer(row)


def list_internal_transfers(
    conn: sqlite3.Connection,
    *,
    year: int | None = None,
    month: int | None = None,
    account: str | None = None,
    include_deleted: bool = False,
    trash_only: bool = False,
    ascending: bool = False,
) -> list[InternalTransfer]:
    query = "SELECT * FROM internal_transfers WHERE 1=1"
    params: list[object] = []

    if trash_only:
        query += " AND deleted_at IS NOT NULL"
    elif not include_deleted:
        query += " AND deleted_at IS NULL"

    if year is not None and month is not None:
        ym = f"{year:04d}-{month:02d}"
        query += (
            " AND ((source_date IS NOT NULL AND SUBSTR(source_date, 1, 7) = ?) "
            "OR (target_date IS NOT NULL AND SUBSTR(target_date, 1, 7) = ?))"
        )
        params.extend([ym, ym])
    elif year is not None:
        yr = f"{year:04d}"
        query += (
            " AND ((source_date IS NOT NULL AND SUBSTR(source_date, 1, 4) = ?) "
            "OR (target_date IS NOT NULL AND SUBSTR(target_date, 1, 4) = ?))"
        )
        params.extend([yr, yr])
    elif month is not None:
        mm = f"{month:02d}"
        query += (
            " AND ((source_date IS NOT NULL AND SUBSTR(source_date, 6, 2) = ?) "
            "OR (target_date IS NOT NULL AND SUBSTR(target_date, 6, 2) = ?))"
        )
        params.extend([mm, mm])

    if account:
        norm_acc = normalize_account_name(account)
        if norm_acc:
            query += " AND (source_account = ? OR target_account = ?)"
            params.extend([norm_acc, norm_acc])

    direction = "ASC" if ascending else "DESC"
    query += f" ORDER BY COALESCE(source_date, target_date) {direction}, id {direction}"

    rows = conn.execute(query, params).fetchall()
    return [_row_to_internal_transfer(row) for row in rows]


@booking_write
def update_internal_transfer(
    conn: sqlite3.Connection,
    transfer_id: int,
    *,
    source_account: str | None = None,
    target_account: str | None = None,
    amount_eur: float | None = None,
    source_date: str | None | object = UNSET,
    target_date: str | None | object = UNSET,
    reference: str | None | object = UNSET,
    fee_expense_id: int | None | object = UNSET,
    notes: str | None | object = UNSET,
    private_accounts: list[str] | None = None,
    audit_user: str = DEFAULT_USER,
    auto_commit: bool = True,
) -> InternalTransfer:
    row = conn.execute(
        "SELECT * FROM internal_transfers WHERE id = ?",
        (transfer_id,),
    ).fetchone()
    if not row or row["deleted_at"] is not None:
        raise RecordNotFoundError(
            f"Transfer #{transfer_id} nicht gefunden.",
            code="internal_transfer_not_found",
            details={"id": transfer_id},
        )

    old_data = row_to_dict(row)
    raw_source = source_account if source_account is not None else row["source_account"]
    raw_target = target_account if target_account is not None else row["target_account"]
    raw_amount = amount_eur if amount_eur is not None else row["amount_eur"]
    raw_source_date = row["source_date"] if source_date is UNSET else source_date
    raw_target_date = row["target_date"] if target_date is UNSET else target_date
    raw_ref = row["reference"] if reference is UNSET else reference
    raw_fee = row["fee_expense_id"] if fee_expense_id is UNSET else fee_expense_id
    raw_notes = row["notes"] if notes is UNSET else notes

    (
        norm_source,
        norm_target,
        valid_amount,
        norm_source_date,
        norm_target_date,
        norm_ref,
        valid_fee_id,
        norm_notes,
    ) = _validate_transfer_fields(
        conn,
        source_account=raw_source,
        target_account=raw_target,
        amount_eur=raw_amount,
        source_date=raw_source_date,  # type: ignore[arg-type]
        target_date=raw_target_date,  # type: ignore[arg-type]
        reference=raw_ref,  # type: ignore[arg-type]
        fee_expense_id=raw_fee,  # type: ignore[arg-type]
        notes=raw_notes,  # type: ignore[arg-type]
        private_accounts=private_accounts,
        exclude_transfer_id=transfer_id,
    )

    conn.execute(
        """UPDATE internal_transfers SET
           source_account = ?, target_account = ?, amount_eur = ?,
           source_date = ?, target_date = ?, reference = ?,
           fee_expense_id = ?, notes = ?
           WHERE id = ?""",
        (
            norm_source,
            norm_target,
            valid_amount,
            norm_source_date,
            norm_target_date,
            norm_ref,
            valid_fee_id,
            norm_notes,
            transfer_id,
        ),
    )

    updated = conn.execute(
        "SELECT * FROM internal_transfers WHERE id = ?", (transfer_id,)
    ).fetchone()
    assert updated is not None
    log_audit(
        conn,
        "internal_transfers",
        transfer_id,
        "UPDATE",
        record_uuid=row["uuid"],
        old_data=old_data,
        new_data=row_to_dict(updated),
        user=audit_user,
    )
    return _row_to_internal_transfer(updated)


@booking_write
def delete_internal_transfer(
    conn: sqlite3.Connection,
    transfer_id: int,
    *,
    audit_user: str = DEFAULT_USER,
    purge: bool = False,
    auto_commit: bool = True,
) -> None:
    row = conn.execute(
        "SELECT * FROM internal_transfers WHERE id = ?",
        (transfer_id,),
    ).fetchone()
    if not row:
        raise RecordNotFoundError(
            f"Transfer #{transfer_id} nicht gefunden.",
            code="internal_transfer_not_found",
            details={"id": transfer_id},
        )
    if not purge and row["deleted_at"] is not None:
        raise RecordNotFoundError(
            f"Transfer #{transfer_id} ist bereits gelöscht.",
            code="internal_transfer_already_deleted",
            details={"id": transfer_id},
        )

    old_data = row_to_dict(row)
    record_uuid = row["uuid"]

    if purge:
        conn.execute("DELETE FROM internal_transfers WHERE id = ?", (transfer_id,))
        log_audit(
            conn,
            "internal_transfers",
            transfer_id,
            "DELETE",
            record_uuid=record_uuid,
            old_data=old_data,
            new_data={"purged": True},
            user=audit_user,
        )
    else:
        conn.execute(
            "UPDATE internal_transfers SET deleted_at = CURRENT_TIMESTAMP WHERE id = ?",
            (transfer_id,),
        )
        updated = conn.execute(
            "SELECT * FROM internal_transfers WHERE id = ?", (transfer_id,)
        ).fetchone()
        log_audit(
            conn,
            "internal_transfers",
            transfer_id,
            "DELETE",
            record_uuid=record_uuid,
            old_data=old_data,
            new_data=row_to_dict(updated) if updated else None,
            user=audit_user,
        )


def validate_transfer_snapshot(
    conn: sqlite3.Connection, row: sqlite3.Row | dict, *, private_accounts: list[str] | None
) -> None:
    """Prüft historische Transferdaten vor der erneuten Aktivierung."""
    _validate_transfer_fields(
        conn,
        source_account=row["source_account"],
        target_account=row["target_account"],
        amount_eur=row["amount_eur"],
        source_date=row["source_date"],
        target_date=row["target_date"],
        reference=row["reference"],
        fee_expense_id=row["fee_expense_id"],
        notes=row["notes"],
        private_accounts=private_accounts,
        exclude_transfer_id=row["id"],
    )


@booking_write
def restore_internal_transfer(
    conn: sqlite3.Connection,
    transfer_id: int,
    *,
    private_accounts: list[str] | None = None,
    audit_user: str = DEFAULT_USER,
    auto_commit: bool = True,
) -> InternalTransfer:
    row = conn.execute(
        "SELECT * FROM internal_transfers WHERE id = ?",
        (transfer_id,),
    ).fetchone()
    if not row:
        raise RecordNotFoundError(
            f"Transfer #{transfer_id} nicht gefunden.",
            code="internal_transfer_not_found",
            details={"id": transfer_id},
        )
    if row["deleted_at"] is None:
        raise ValidationError(
            f"Transfer #{transfer_id} ist nicht gelöscht.",
            code="internal_transfer_not_deleted",
            details={"id": transfer_id},
        )

    old_data = row_to_dict(row)
    validate_transfer_snapshot(conn, row, private_accounts=private_accounts)

    conn.execute(
        "UPDATE internal_transfers SET deleted_at = NULL WHERE id = ?",
        (transfer_id,),
    )
    updated = conn.execute(
        "SELECT * FROM internal_transfers WHERE id = ?", (transfer_id,)
    ).fetchone()
    assert updated is not None
    log_audit(
        conn,
        "internal_transfers",
        transfer_id,
        "UPDATE",
        record_uuid=row["uuid"],
        old_data=old_data,
        new_data=row_to_dict(updated),
        user=audit_user,
    )
    return _row_to_internal_transfer(updated)


def ensure_expense_not_linked_to_active_transfer(
    conn: sqlite3.Connection,
    *,
    expense_id: int,
    action_label: str = "ändern oder löschen",
) -> None:
    """Weist Löschen/Purgen einer aktiv verknüpften Gebührenausgabe ab."""
    transfer = conn.execute(
        "SELECT id FROM internal_transfers WHERE fee_expense_id = ? AND deleted_at IS NULL",
        (expense_id,),
    ).fetchone()
    if transfer:
        raise ValidationError(
            f"Ausgabe #{expense_id} ist als Gebühr mit Transfer #{transfer['id']} verknüpft "
            f"und kann nicht {action_label}, bevor die Verknüpfung gelöst wurde.",
            code="expense_linked_to_transfer",
            details={"expense_id": expense_id, "transfer_id": transfer["id"]},
        )


def validate_linked_expense_update(
    conn: sqlite3.Connection,
    *,
    expense_id: int,
    new_account: str | None,
    new_amount_eur: float,
    new_payment_date: str | None,
    new_is_private_paid: bool,
) -> None:
    """Stellt sicher, dass das Update einer verknüpften Ausgabe keine ungültige Verknüpfung erzeugt."""
    transfer = conn.execute(
        "SELECT id, source_account FROM internal_transfers WHERE fee_expense_id = ? AND deleted_at IS NULL",
        (expense_id,),
    ).fetchone()
    if not transfer:
        return
    reasons: list[str] = []
    if normalize_account_name(new_account) != transfer["source_account"]:
        reasons.append(f"Konto muss '{transfer['source_account']}' bleiben")
    if float(new_amount_eur) >= 0:
        reasons.append("Betrag muss negativ bleiben")
    if not new_payment_date:
        reasons.append("Wertstellungsdatum darf nicht entfernt werden")
    if new_is_private_paid:
        reasons.append("Ausgabe darf nicht privat bezahlt sein")
    if reasons:
        raise ValidationError(
            f"Ausgabe #{expense_id} ist als Gebühr mit Transfer #{transfer['id']} verknüpft "
            f"({'; '.join(reasons)}). Verknüpfung zuerst über 'euer update transfer {transfer['id']} --clear-fee-expense' lösen.",
            code="expense_linked_to_transfer",
            details={"expense_id": expense_id, "transfer_id": transfer["id"]},
        )


def unlink_deleted_transfer_fees(
    conn: sqlite3.Connection, *, expense_id: int, audit_user: str
) -> None:
    """Dokumentiert das Lösen der Gebührenverweise beim Purge einer Ausgabe."""
    rows = conn.execute(
        "SELECT * FROM internal_transfers WHERE fee_expense_id = ? AND deleted_at IS NOT NULL",
        (expense_id,),
    ).fetchall()
    for row in rows:
        conn.execute(
            "UPDATE internal_transfers SET fee_expense_id = NULL WHERE id = ?", (row["id"],)
        )
        log_audit(
            conn,
            "internal_transfers",
            row["id"],
            "UPDATE",
            record_uuid=row["uuid"],
            old_data=dict(row),
            new_data={**dict(row), "fee_expense_id": None},
            user=audit_user,
        )
