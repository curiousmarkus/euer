import json
import sys
from dataclasses import asdict
from pathlib import Path

from ..db import get_db_connection
from ..services.decisions import STATUS_LABELS, explain_booking
from ..services.errors import RecordNotFoundError


def cmd_audit(args):
    """Zeigt Audit-Log für einen Datensatz."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)

    table = args.table

    rows = conn.execute(
        """SELECT timestamp, action, old_data, new_data, user
           FROM audit_log
           WHERE table_name = ? AND record_id = ?
           ORDER BY id""",
        (table, args.id),
    ).fetchall()

    conn.close()

    if not rows:
        print(f"Keine Audit-Einträge für {table} #{args.id} gefunden.")
        return

    print(f"Audit-Log für {table} #{args.id}")
    print("=" * 60)
    print()

    for r in rows:
        print(f"{r['timestamp']}  {r['action']} by {r['user']}")
        if r["old_data"]:
            print(f"  <- {r['old_data']}")
        if r["new_data"]:
            print(f"  -> {r['new_data']}")
        print()


def cmd_explain(args):
    """Zeigt den aktuellen Nachweis und seine früheren Fassungen."""
    conn = get_db_connection(Path(args.db), read_only=True)
    try:
        conn.execute("BEGIN")
        report = explain_booking(conn, args.kind, args.id)
    except RecordNotFoundError as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        conn.close()

    if args.json:
        print(json.dumps(asdict(report), ensure_ascii=False))
        return
    print(f"Buchung #{args.id} ({args.kind})")
    for field, value in report.booking.items():
        if field not in ("reasoning", "assumptions", "decision_status", "decision_status_reasons"):
            print(f"  {field}: {value if value is not None else '–'}")
    print(f"Nachweisstatus: {report.status}")
    for reason in report.status_reasons:
        print(STATUS_LABELS[reason])
    print(f"Begründung: {report.booking['reasoning'] or '–'}")
    for assumption in report.booking["assumptions"]:
        print(f"  Annahme: {assumption}")
    if report.latest_decision:
        decision = report.latest_decision
        print(
            f"Zugehöriger Audit-Eintrag: #{decision['audit_id']} ({decision['timestamp']}, {decision['user']})"
        )
        if report.status != "current":
            print("Buchungsstand bei der Begründung:")
            for field, value in decision["booking"].items():
                if field in report.booking and value != report.booking[field]:
                    print(f"  {field}: {value}")
    for decision in report.history:
        print(
            f"Früherer Nachweis #{decision['audit_id']} ({decision['timestamp']}, {decision['user']}): {decision['reasoning']}"
        )
        for assumption in decision["assumptions"]:
            print(f"  Annahme: {assumption}")
    for event in report.audit_history:
        print(
            f"Audit #{event['audit_id']}  {event['timestamp']}  {event['action']}  {event['user']}"
        )
