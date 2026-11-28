import json
import sys
from pathlib import Path

from ..config import get_audit_user, get_private_accounts, load_config
from ..db import get_db_connection
from ..services.account_reconciliation import reconcile_account
from ..services.errors import ValidationError
from ..services.private_classification import (
    reconcile_private_expenses,
    reconcile_private_income,
)


def cmd_reconcile_private(args):
    """Reklassifiziert persistierte Sacheinlagen und Privateinnahmen auf Basis der aktuellen Config."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    config = load_config()
    audit_user = get_audit_user(config)

    try:
        private_accounts = get_private_accounts(config)
        exp_checked, exp_changed, skipped_manual, exp_changes = reconcile_private_expenses(
            conn,
            private_accounts=private_accounts,
            audit_user=audit_user,
            year=args.year,
            dry_run=bool(args.dry_run),
            auto_commit=False,
        )
        inc_checked, inc_changed, inc_changes = reconcile_private_income(
            conn,
            private_accounts=private_accounts,
            audit_user=audit_user,
            year=args.year,
            dry_run=bool(args.dry_run),
            auto_commit=False,
        )
        if args.dry_run:
            conn.rollback()
        else:
            conn.commit()
    except ValidationError as exc:
        if conn.in_transaction:
            conn.rollback()
        print(f"Fehler: {exc.message}", file=sys.stderr)
        sys.exit(1)
    finally:
        conn.close()

    checked = exp_checked + inc_checked
    changed = exp_changed + inc_changed
    suffix = " (Dry-Run)" if args.dry_run else ""
    print(f"Reconcile private abgeschlossen{suffix}.")
    print(f"  Geprüft: {checked} (Ausgaben: {exp_checked}, Einnahmen: {inc_checked})")
    print(f"  Geändert: {changed}")
    print(f"  Übersprungen (manuell): {skipped_manual}")

    all_changes = [("Ausgabe", *item) for item in exp_changes] + [
        ("Einnahme", *item) for item in inc_changes
    ]
    if not all_changes:
        return

    print("  Geplante Änderungen:" if args.dry_run else "  Änderungen:")
    for label_type, record_id, old_flag, old_cls, new_flag, new_cls in all_changes[:25]:
        old_label = f"{'1' if old_flag else '0'}/{old_cls}"
        new_label = f"{'1' if new_flag else '0'}/{new_cls}"
        print(f"    {label_type} #{record_id}: {old_label} -> {new_label}")
    if len(all_changes) > 25:
        print(f"    ... {len(all_changes) - 25} weitere Änderung(en)")


def cmd_reconcile_account(args):
    """Prüft Kontobewegungen, offene Transferseiten und Salden eines Betriebskontos."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path, read_only=True)
    config = load_config()
    try:
        private_accounts = get_private_accounts(config)
        report = reconcile_account(
            conn,
            account=args.account,
            year=args.year,
            month=args.month,
            opening_balance=args.opening_balance,
            closing_balance=args.closing_balance,
            private_accounts=private_accounts,
        )
    except ValidationError as exc:
        print(f"Fehler: {exc.message}", file=sys.stderr)
        sys.exit(1)
    finally:
        conn.close()

    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False))
        return

    period_label = (
        f"{report['year']}-{report['month']:02d}" if report["month"] else str(report["year"])
    )
    print(f"Kontenabgleich '{report['account']}' ({period_label})")
    print("=" * 55)
    print(f"  Status:              {report['status']}")
    comp = report["components"]
    print(f"  Einnahmen:           {comp['income']:>10.2f} EUR")
    print(f"  Ausgaben:            {comp['expenses']:>10.2f} EUR")
    print(f"  Transferzugänge:     {comp['transfer_in']:>10.2f} EUR")
    print(f"  Transferabgänge:     {comp['transfer_out']:>10.2f} EUR")
    print(f"  Direkte Einlagen:    {comp['deposits']:>10.2f} EUR")
    print(f"  Direkte Entnahmen:   {comp['withdrawals']:>10.2f} EUR")
    print(f"  Bewegung gesamt:     {report['movement_eur']:>10.2f} EUR")
    if report["opening_balance"] is not None:
        print(f"  Anfangssaldo:        {report['opening_balance']:>10.2f} EUR")
        print(f"  Erwarteter Endsaldo: {report['expected_closing_balance']:>10.2f} EUR")
        print(f"  Ist-Endsaldo:        {report['closing_balance']:>10.2f} EUR")
        print(f"  Abweichung:          {report['difference_eur']:>10.2f} EUR")
    if report["pending_transfers"]:
        print(f"  Offene Transfers ({len(report['pending_transfers'])}):")
        for item in report["pending_transfers"]:
            print(
                f"    #{item['id']} ({item['uuid']}): {item['source_account']} -> "
                f"{item['target_account']} {item['amount_eur']:.2f} EUR (fehlt: {item['missing_side']})"
            )
    if report["unassigned"]:
        print(f"  Zuordnungslücken ({len(report['unassigned'])}):")
        for gap in report["unassigned"]:
            print(f"    {gap['table']} #{gap['id']}: {gap['date']} {gap['amount_eur']:.2f} EUR")
