import sys
from pathlib import Path

from ..config import get_audit_user, get_private_accounts, load_config
from ..db import get_db_connection
from ..services.errors import ValidationError
from ..services.private_classification import reconcile_private_expenses


def cmd_reconcile_private(args):
    """Reklassifiziert persistierte Sacheinlagen auf Basis der aktuellen Config."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    config = load_config()
    audit_user = get_audit_user(config)

    try:
        private_accounts = get_private_accounts(config)
        checked, changed, skipped_manual, changes = reconcile_private_expenses(
            conn,
            private_accounts=private_accounts,
            audit_user=audit_user,
            year=args.year,
            dry_run=bool(args.dry_run),
        )
    except ValidationError as exc:
        print(f"Fehler: {exc.message}", file=sys.stderr)
        sys.exit(1)
    finally:
        conn.close()

    suffix = " (Dry-Run)" if args.dry_run else ""
    print(f"Reconcile private abgeschlossen{suffix}.")
    print(f"  Geprüft: {checked}")
    print(f"  Geändert: {changed}")
    print(f"  Übersprungen (manuell): {skipped_manual}")

    if not changes:
        return

    print("  Geplante Änderungen:" if args.dry_run else "  Änderungen:")
    for record_id, old_paid, old_cls, new_paid, new_cls in changes[:25]:
        old_label = f"{'1' if old_paid else '0'}/{old_cls}"
        new_label = f"{'1' if new_paid else '0'}/{new_cls}"
        print(f"    Ausgabe #{record_id}: {old_label} -> {new_label}")
    if len(changes) > 25:
        print(f"    ... {len(changes) - 25} weitere Änderung(en)")
