"""Entscheidungsnachweise an Buchungen und ihre Zuordnung zur Audit-Historie."""

import json
import sqlite3
from dataclasses import dataclass
from functools import wraps

from .. import VERSION
from ..db import log_audit
from ..skill import expected_version
from .errors import RecordNotFoundError, ValidationError

BOOKING_TABLES = {"expense": "expenses", "income": "income", "transfer": "private_transfers"}
STATUS_LABELS = {
    "reasoning_missing": "Begründung fehlt",
    "fields_modified": "Begründung veraltet",
    "receipt_modified": "Belegreferenz geändert",
}
DECISION_FIELDS = {
    "date",
    "type",
    "description",
    "related_expense_id",
    "amount_eur",
    "category_id",
    "payment_date",
    "invoice_date",
    "vendor",
    "source",
    "invoice_number",
    "account",
    "ledger_account",
    "foreign_amount",
    "rc_type",
    "vat_input",
    "vat_output",
    "vat_code",
    "vat_rate",
    "is_private_paid",
    "is_private_received",
    "private_classification",
    "entertainment_tip_eur",
    "entertainment_vat_status",
    "trip_distance_km",
    "trip_rate_per_km",
    "trip_vehicle_type",
    "trip_route",
    "trip_purpose",
    "commute_distance_km",
    "commute_days",
    "commute_rate_per_km",
    "commute_mode",
    "commute_route",
}


def booking_write(operation):
    """Hält Lesen, Zustandsübergang und Audit auch bei parallelen Aufrufen zusammen."""

    @wraps(operation)
    def wrapped(conn, *args, **kwargs):
        started = not conn.in_transaction
        if started:
            conn.execute("BEGIN IMMEDIATE")
        conn.execute("SAVEPOINT booking_write")
        try:
            result = operation(conn, *args, **kwargs)
            conn.execute("RELEASE booking_write")
        except BaseException:
            conn.execute("ROLLBACK TO booking_write")
            conn.execute("RELEASE booking_write")
            if started:
                conn.rollback()
            raise
        if kwargs.get("auto_commit", True):
            conn.commit()
        return result

    return wrapped


def validate_decision(
    reasoning: str | None, assumptions: list[str] | None
) -> tuple[str | None, list[str] | None]:
    if reasoning is not None:
        if not isinstance(reasoning, str) or not reasoning.strip():
            raise ValidationError("Die Begründung muss ein nicht leerer Text sein.")
        reasoning = reasoning.strip()
    if assumptions is not None:
        if reasoning is None:
            raise ValidationError("Annahmen erfordern eine Begründung im selben Vorgang.")
        if not isinstance(assumptions, list) or any(
            not isinstance(item, str) or not item.strip() for item in assumptions
        ):
            raise ValidationError("Annahmen müssen eine Liste nicht leerer Texte sein.")
        assumptions = [item.strip() for item in assumptions]
    return reasoning, assumptions


def _apply_decision(
    conn: sqlite3.Connection,
    table: str,
    booking: dict,
    old: dict | None,
    reasoning: str | None,
    assumptions: list[str] | None,
) -> None:
    if reasoning is not None:
        booking["reasoning"] = reasoning
        if assumptions is not None:
            booking["assumptions"] = json.dumps(assumptions, ensure_ascii=False)
        booking["decision_status"] = "current"
        booking["decision_status_reasons"] = "[]"
    elif old and booking["reasoning"]:
        previous = set(json.loads(old["decision_status_reasons"]))
        reasons = set(previous)
        if any(old.get(key) != booking.get(key) for key in DECISION_FIELDS):
            reasons.add("fields_modified")
        if old.get("receipt_name") != booking.get("receipt_name"):
            reasons.add("receipt_modified")
        if reasons == previous:
            return
        booking["decision_status"] = "stale" if "fields_modified" in reasons else "source_changed"
        booking["decision_status_reasons"] = json.dumps(sorted(reasons))
    else:
        return

    conn.execute(
        f"UPDATE {table} SET reasoning=:reasoning, assumptions=:assumptions, "
        "decision_status=:decision_status, decision_status_reasons=:decision_status_reasons "
        "WHERE id=:id",
        booking,
    )


def record_booking(
    conn: sqlite3.Connection,
    table: str,
    record_id: int,
    action: str,
    *,
    record_uuid: str,
    user: str,
    old_data: dict | None = None,
    reasoning: str | None = None,
    assumptions: list[str] | None = None,
    tax_mode: str | None = None,
    undo_of: int | None = None,
) -> None:
    """Speichert Nachweis und vollständigen Audit-Stand innerhalb der Buchungstransaktion."""
    if table not in BOOKING_TABLES.values():
        raise ValueError("Unbekannte Buchungstabelle")
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
    new = dict(row) if row else None
    if new is not None and undo_of is None:
        _apply_decision(conn, table, new, old_data, reasoning, assumptions)

    if old_data is not None:
        old_data = dict(old_data)
        previous = conn.execute(
            "SELECT new_data FROM audit_log WHERE table_name=? AND record_id=? AND record_uuid=? "
            "ORDER BY id DESC LIMIT 1",
            (table, record_id, record_uuid),
        ).fetchone()
        previous_data = (
            json.loads(previous["new_data"]) if previous and previous["new_data"] else {}
        )
        # Für Altbuchungen ist der damalige Softwarestand oder Steuermodus unbekannt.
        old_data["_context"] = previous_data.get("_context") or {
            "software_version": None,
            "skill_version": None,
            "tax_mode": None,
            "category_name": None,
            "eur_key": None,
            "decision_updated": False,
        }
    if new is not None:
        category = conn.execute(
            "SELECT name, eur_key FROM categories WHERE id = ?", (new.get("category_id"),)
        ).fetchone()
        new["_context"] = {
            "software_version": VERSION,
            "skill_version": expected_version(),
            "tax_mode": tax_mode,
            "category_name": category["name"] if category else None,
            "eur_key": category["eur_key"] if category else None,
            "decision_updated": reasoning is not None,
        }
    else:
        new = {"purged": True}
    if undo_of is not None:
        new["undo_of_audit_id"] = undo_of
    log_audit(
        conn,
        table,
        record_id,
        action,
        record_uuid=record_uuid,
        old_data=old_data,
        new_data=new,
        user=user,
    )


def _decode_booking(data: dict) -> dict:
    for key in ("assumptions", "decision_status_reasons"):
        if isinstance(data.get(key), str):
            data[key] = json.loads(data[key])
    return data


@dataclass
class Explanation:
    booking: dict
    status: str
    status_reasons: list[str]
    latest_decision: dict | None
    history: list[dict]
    audit_history: list[dict]


def explain_booking(conn: sqlite3.Connection, kind: str, record_id: int) -> Explanation:
    table = BOOKING_TABLES[kind]
    row = conn.execute(f"SELECT * FROM {table} WHERE id=?", (record_id,)).fetchone()
    if not row:
        raise RecordNotFoundError(f"Buchung #{record_id} nicht gefunden.")
    booking = _decode_booking(dict(row))
    events = []
    decisions = []
    effective = None
    before = {}
    for row in conn.execute(
        "SELECT id AS audit_id, timestamp, user, action, old_data, new_data FROM audit_log "
        "WHERE table_name=? AND record_id=? AND (record_uuid=? OR record_uuid IS NULL) ORDER BY id",
        (table, record_id, booking["uuid"]),
    ):
        event = dict(row)
        for key in ("old_data", "new_data"):
            if event[key]:
                event[key] = _decode_booking(json.loads(event[key]))
        events.append(event)
        snapshot = event["new_data"] or {}
        audit_id = event["audit_id"]
        before[audit_id] = effective
        if "undo_of_audit_id" in snapshot:
            if event["action"] == "UPDATE" and snapshot.get("decision_status") is not None:
                effective = before.get(snapshot["undo_of_audit_id"])
        elif snapshot.get("_context", {}).get("decision_updated"):
            effective = {
                "audit_id": audit_id,
                "timestamp": event["timestamp"],
                "user": event["user"],
                "reasoning": snapshot["reasoning"],
                "assumptions": snapshot["assumptions"],
                "booking": snapshot,
            }
            decisions.append(effective)
    if booking["decision_status"] == "missing":
        effective = None
    return Explanation(
        booking,
        booking["decision_status"],
        booking["decision_status_reasons"],
        effective,
        [d for d in decisions if d is not effective],
        events,
    )
