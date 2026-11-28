"""Undo-Service basierend auf audit_log (Spec 016 §1.3)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from ..constants import DEFAULT_USER
from ..db import log_audit, row_to_dict
from .decisions import BOOKING_TABLES, booking_write, record_booking
from .errors import RecordNotFoundError, ValidationError
from .internal_transfers import (
    ensure_expense_not_linked_to_active_transfer,
    validate_linked_expense_update,
    validate_transfer_snapshot,
)


@dataclass
class UndoResult:
    audit_id: int
    table_name: str
    record_id: int
    action_undone: str
    summary: str


UNDOABLE_TABLES = ("expenses", "income", "private_transfers", "internal_transfers")


def get_last_undoable_audit_entry(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        """SELECT * FROM audit_log
           WHERE action IN ('INSERT', 'UPDATE', 'DELETE', 'MIGRATE')
             AND table_name IN ('expenses', 'income', 'private_transfers', 'internal_transfers')
           ORDER BY id DESC LIMIT 1"""
    ).fetchone()


def get_audit_entry_by_id(conn: sqlite3.Connection, audit_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM audit_log WHERE id = ?",
        (audit_id,),
    ).fetchone()


@booking_write
def undo_mutation(
    conn: sqlite3.Connection,
    *,
    audit_id: int | None = None,
    private_accounts: list[str] | None = None,
    audit_user: str = DEFAULT_USER,
    auto_commit: bool = True,
) -> UndoResult:
    """Macht eine Mutation anhand des Audit-Logs rückgängig."""
    if audit_id is not None:
        row = get_audit_entry_by_id(conn, audit_id)
        if not row:
            raise RecordNotFoundError(
                f"Audit-Log-Eintrag #{audit_id} nicht gefunden.",
                code="audit_entry_not_found",
                details={"audit_id": audit_id},
            )
    else:
        row = get_last_undoable_audit_entry(conn)
        if not row:
            raise ValidationError(
                "Keine rückgängig zu machenden Aktionen im Audit-Log gefunden.",
                code="no_undoable_mutations",
            )

    audit_entry_id = int(row["id"])
    table_name = str(row["table_name"])
    record_id = int(row["record_id"])
    record_uuid = row["record_uuid"]
    action = str(row["action"])
    old_data = json.loads(row["old_data"]) if row["old_data"] else None

    if table_name not in UNDOABLE_TABLES:
        raise ValidationError(
            f"Tabelle '{table_name}' unterstützt kein Undo.",
            code="table_not_undoable",
            details={"table_name": table_name},
        )

    # An older audit entry must not overwrite changes made to the same record later.
    later_entry = conn.execute(
        """SELECT id FROM audit_log
           WHERE id > ? AND table_name = ? AND record_id = ?
             AND action IN ('INSERT', 'UPDATE', 'DELETE', 'MIGRATE')
           ORDER BY id LIMIT 1""",
        (audit_entry_id, table_name, record_id),
    ).fetchone()
    if later_entry:
        raise ValidationError(
            f"Audit-Eintrag #{audit_entry_id} ist nicht mehr der letzte Stand von "
            f"{table_name} #{record_id} (späterer Eintrag #{later_entry['id']}).",
            code="stale_undo",
            details={"audit_id": audit_entry_id, "later_audit_id": later_entry["id"]},
        )

    current_row = conn.execute(
        f"SELECT * FROM {table_name} WHERE id = ?",
        (record_id,),
    ).fetchone()
    if current_row and record_uuid and current_row["uuid"] != record_uuid:
        raise ValidationError(
            f"Datensatz #{record_id} in {table_name} hat eine andere UUID als der Audit-Eintrag.",
            code="stale_undo",
            details={"audit_id": audit_entry_id, "record_id": record_id},
        )

    if old_data and table_name in BOOKING_TABLES.values():
        old_data = {
            "reasoning": None,
            "assumptions": "[]",
            "decision_status": "missing",
            "decision_status_reasons": '["reasoning_missing"]',
            **old_data,
        }

    def _audit_undo(action_name: str, prev_data: dict | None) -> None:
        if table_name in BOOKING_TABLES.values():
            record_booking(
                conn,
                table_name,
                record_id,
                action_name,
                record_uuid=record_uuid,
                old_data=prev_data,
                undo_of=audit_entry_id,
                user=audit_user,
            )
            return
        new_row = conn.execute(
            f"SELECT * FROM {table_name} WHERE id = ?",
            (record_id,),
        ).fetchone()
        new_payload = dict(new_row) if new_row else {"purged": True}
        new_payload["undo_of_audit_id"] = audit_entry_id
        log_audit(
            conn,
            table_name,
            record_id,
            action_name,
            record_uuid=record_uuid,
            old_data=prev_data,
            new_data=new_payload,
            user=audit_user,
        )

    summary = ""

    if action == "INSERT":
        # INSERT rückgängig machen -> Soft-Delete
        if not current_row:
            raise RecordNotFoundError(
                f"Datensatz #{record_id} in {table_name} existiert nicht mehr.",
                code="record_not_found",
                details={"table": table_name, "id": record_id},
            )
        if current_row["deleted_at"] is not None:
            raise ValidationError(
                f"Datensatz #{record_id} in {table_name} ist bereits im Papierkorb.",
                code="already_deleted",
                details={"table": table_name, "id": record_id},
            )
        if table_name == "expenses":
            ensure_expense_not_linked_to_active_transfer(
                conn, expense_id=record_id, action_label="per Undo gelöscht werden"
            )

        current_data = row_to_dict(current_row)
        conn.execute(
            f"UPDATE {table_name} SET deleted_at = CURRENT_TIMESTAMP WHERE id = ?",
            (record_id,),
        )
        _audit_undo("DELETE", current_data)
        summary = f"{table_name} #{record_id} (erstellt bei #{audit_entry_id}) in den Papierkorb verschoben."

    elif action == "DELETE":
        # DELETE rückgängig machen -> Soft-Delete aufheben oder Datensatz re-inserten
        if current_row:
            if current_row["deleted_at"] is None:
                raise ValidationError(
                    f"Datensatz #{record_id} in {table_name} ist nicht gelöscht.",
                    code="record_not_deleted",
                    details={"table": table_name, "id": record_id},
                )
            if table_name == "internal_transfers":
                validate_transfer_snapshot(conn, current_row, private_accounts=private_accounts)
            current_data = row_to_dict(current_row)
            conn.execute(
                f"UPDATE {table_name} SET deleted_at = NULL WHERE id = ?",
                (record_id,),
            )
            _audit_undo("UPDATE", current_data)
            summary = f"{table_name} #{record_id} aus dem Papierkorb wiederhergestellt."
        else:
            # Datensatz war physisch gelöscht (Purge / Altbestand): aus old_data wiederherstellen
            if not old_data:
                raise ValidationError(
                    f"Audit-Eintrag #{audit_entry_id} enthält keine Daten zur Wiederherstellung (old_data fehlt).",
                    code="missing_old_data",
                )
            if table_name == "internal_transfers":
                validate_transfer_snapshot(conn, old_data, private_accounts=private_accounts)
            cols_info = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
            valid_cols = {r["name"] for r in cols_info}
            insert_keys = [k for k in old_data.keys() if k in valid_cols and k != "deleted_at"]
            insert_keys.append("deleted_at")
            insert_vals = [old_data[k] for k in insert_keys if k != "deleted_at"]
            insert_vals.append(None)

            placeholders = ", ".join(["?"] * len(insert_keys))
            col_names = ", ".join(insert_keys)
            conn.execute(
                f"INSERT INTO {table_name} ({col_names}) VALUES ({placeholders})",
                insert_vals,
            )
            _audit_undo("INSERT", None)
            summary = (
                f"{table_name} #{record_id} aus Audit-Historie neu angelegt (wiederhergestellt)."
            )

    elif action in ("UPDATE", "MIGRATE"):
        # UPDATE/MIGRATE rückgängig machen -> old_data wieder einspielen
        if not current_row:
            raise RecordNotFoundError(
                f"Datensatz #{record_id} in {table_name} existiert nicht mehr.",
                code="record_not_found",
                details={"table": table_name, "id": record_id},
            )
        if not old_data:
            raise ValidationError(
                f"Audit-Eintrag #{audit_entry_id} enthält keine Vorher-Daten (old_data fehlt).",
                code="missing_old_data",
            )
        if table_name == "expenses":
            if old_data.get("deleted_at"):
                ensure_expense_not_linked_to_active_transfer(conn, expense_id=record_id)
            validate_linked_expense_update(
                conn,
                expense_id=record_id,
                new_account=old_data.get("account"),
                new_amount_eur=float(old_data["amount_eur"]),
                new_payment_date=old_data.get("payment_date"),
                new_is_private_paid=bool(old_data.get("is_private_paid")),
            )
        elif table_name == "internal_transfers":
            if old_data.get("deleted_at") is None:
                validate_transfer_snapshot(conn, old_data, private_accounts=private_accounts)
            elif (
                old_data.get("fee_expense_id") is not None
                and not conn.execute(
                    "SELECT 1 FROM expenses WHERE id = ?", (old_data["fee_expense_id"],)
                ).fetchone()
            ):
                raise ValidationError("Gebührenausgabe zuerst wiederherstellen.")

        current_data = row_to_dict(current_row)
        cols_info = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        valid_cols = {r["name"] for r in cols_info} - {"id", "created_at"}

        update_keys = [k for k in old_data.keys() if k in valid_cols]
        update_vals = [old_data[k] for k in update_keys]
        update_vals.append(record_id)

        set_clause = ", ".join([f"{k} = ?" for k in update_keys])
        conn.execute(
            f"UPDATE {table_name} SET {set_clause} WHERE id = ?",
            update_vals,
        )
        _audit_undo("UPDATE", current_data)
        summary = (
            f"{table_name} #{record_id} auf den Stand vor Audit #{audit_entry_id} zurückgesetzt."
        )

    else:
        raise ValidationError(
            f"Aktion '{action}' kann nicht rückgängig gemacht werden.",
            code="action_not_undoable",
        )

    return UndoResult(
        audit_id=audit_entry_id,
        table_name=table_name,
        record_id=record_id,
        action_undone=action,
        summary=summary,
    )
