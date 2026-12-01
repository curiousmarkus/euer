import sys
from pathlib import Path

from ..config import (
    get_amount_threshold,
    get_audit_user,
    get_ledger_accounts,
    get_private_accounts,
    load_config,
    warn_missing_receipt,
)
from ..db import get_db_connection
from ..importers import get_tax_config
from ..services.errors import RecordNotFoundError, ValidationError
from ..services.expenses import update_expense
from ..services.income import update_income
from ..services.internal_transfers import UNSET as TRANSFER_UNSET
from ..services.internal_transfers import update_internal_transfer
from ..services.private_transfers import UNSET, update_private_transfer
from ..services.validation import validate_date_plausibility
from ..utils import normalize_cli_rc_type
from .helpers import print_expense_details, warn_unusual_date_order


def cmd_update_expense(args):
    """Aktualisiert eine Ausgabe."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    config = load_config()
    audit_user = get_audit_user(config)
    tax_mode = get_tax_config(config)
    try:
        private_accounts = get_private_accounts(config)
        ledger_accounts = get_ledger_accounts(config)
    except ValidationError as exc:
        print(f"Fehler: {exc.message}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    if args.no_rc:
        rc_type: str | None = "none"
    elif args.rc is not None:
        rc_type = normalize_cli_rc_type(args.rc)
    else:
        rc_type = None

    warnings: list[str] = []
    try:
        expense = update_expense(
            conn,
            record_id=args.id,
            payment_date=args.payment_date,
            invoice_date=getattr(args, "invoice_date", None),
            vendor=args.vendor,
            category_name=getattr(args, "category", None),
            ledger_account_key=getattr(args, "ledger_account", None),
            ledger_accounts=ledger_accounts,
            amount_eur=getattr(args, "amount", None),
            account=getattr(args, "account", None),
            foreign_amount=getattr(args, "foreign", None),
            receipt_name=args.receipt,
            invoice_number=getattr(args, "invoice_number", None),
            notes=args.notes,
            reasoning=args.reasoning,
            assumptions=args.assumptions,
            vat=getattr(args, "vat", None),
            vat_rate=getattr(args, "vat_rate", None),
            entertainment_tip_eur=getattr(args, "entertainment_tip_eur", None),
            entertainment_vat_status=getattr(args, "entertainment_vat_status", None),
            trip_rate_per_km=getattr(args, "trip_rate_per_km", None),
            trip_vehicle_type=getattr(args, "trip_vehicle_type", None),
            trip_purpose=getattr(args, "trip_purpose", None),
            commute_distance_km=getattr(args, "commute_distance_km", None),
            commute_days=getattr(args, "commute_days", None),
            commute_mode=getattr(args, "commute_mode", None),
            commute_route=getattr(args, "commute_route", None),
            distance_km=getattr(args, "km", None),
            route=getattr(args, "route", None),
            rc_type=rc_type,
            private_paid=getattr(args, "private_paid", None),
            private_accounts=private_accounts,
            tax_mode=tax_mode,
            audit_user=audit_user,
            force=getattr(args, "force", False),
            allow_duplicate=getattr(args, "allow_duplicate", False),
            amount_threshold=get_amount_threshold(config),
            warnings_out=warnings,
        )
    except RecordNotFoundError:
        print(f"Fehler: Ausgabe #{args.id} nicht gefunden.", file=sys.stderr)
        conn.close()
        sys.exit(1)
    except ValidationError as exc:
        if exc.code == "category_not_found" and getattr(args, "category", None):
            print(f"Fehler: Kategorie '{args.category}' nicht gefunden.", file=sys.stderr)
            conn.close()
            sys.exit(1)
        print(f"Fehler: {exc.message}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    conn.close()
    for warning in warnings:
        print(f"Warnung: {warning}", file=sys.stderr)
    warn_unusual_date_order(expense.payment_date, expense.invoice_date)
    for w in validate_date_plausibility(
        payment_date=expense.payment_date,
        invoice_date=expense.invoice_date,
    ):
        print(f"Warnung: {w}", file=sys.stderr)

    print(f"Ausgabe #{args.id} aktualisiert.")
    print_expense_details(expense)

    warn_missing_receipt(
        expense.receipt_name,
        expense.payment_date,
        "expenses",
        config,
    )


def cmd_update_commute(args):
    """Aktualisiert eine Entfernungspauschale (Alias auf Ausgabe-Update)."""
    args.no_rc = False
    args.rc = None
    cmd_update_expense(args)


def cmd_update_income(args):
    """Aktualisiert eine Einnahme."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    config = load_config()
    audit_user = get_audit_user(config)
    tax_mode = get_tax_config(config)
    try:
        private_accounts = get_private_accounts(config)
        ledger_accounts = get_ledger_accounts(config)
    except ValidationError as exc:
        print(f"Fehler: {exc.message}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    warnings: list[str] = []
    try:
        income = update_income(
            conn,
            record_id=args.id,
            payment_date=args.payment_date,
            invoice_date=args.invoice_date,
            source=args.source,
            category_name=args.category,
            ledger_account_key=args.ledger_account,
            ledger_accounts=ledger_accounts,
            amount_eur=args.amount,
            account=getattr(args, "account", None),
            private_accounts=private_accounts,
            foreign_amount=args.foreign,
            receipt_name=args.receipt,
            invoice_number=args.invoice_number,
            notes=args.notes,
            reasoning=args.reasoning,
            assumptions=args.assumptions,
            vat=args.vat,
            vat_rate=args.vat_rate,
            tax_free=bool(args.tax_free),
            tax_mode=tax_mode,
            audit_user=audit_user,
            force=getattr(args, "force", False),
            allow_duplicate=getattr(args, "allow_duplicate", False),
            clear_payment_date=bool(getattr(args, "clear_payment_date", False)),
            amount_threshold=get_amount_threshold(config),
            warnings_out=warnings,
        )
    except RecordNotFoundError:
        print(f"Fehler: Einnahme #{args.id} nicht gefunden.", file=sys.stderr)
        conn.close()
        sys.exit(1)
    except ValidationError as exc:
        if exc.code == "category_not_found" and args.category:
            print(f"Fehler: Kategorie '{args.category}' nicht gefunden.", file=sys.stderr)
            conn.close()
            sys.exit(1)
        print(f"Fehler: {exc.message}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    conn.close()
    for warning in warnings:
        print(f"Warnung: {warning}", file=sys.stderr)
    warn_unusual_date_order(income.payment_date, income.invoice_date)
    for w in validate_date_plausibility(
        payment_date=income.payment_date,
        invoice_date=income.invoice_date,
    ):
        print(f"Warnung: {w}", file=sys.stderr)

    print(f"Einnahme #{args.id} aktualisiert.")
    if income.is_private_received and income.payment_date:
        print(
            f"  Hinweis: Privat vereinnahmt ({income.account}); abgeleitete Privatentnahme "
            f"{income.amount_eur:.2f} EUR am {income.payment_date}."
        )

    warn_missing_receipt(
        income.receipt_name,
        income.payment_date,
        "income",
        config,
    )


def cmd_update_private_transfer(args):
    """Aktualisiert einen Privatvorgang."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    config = load_config()
    audit_user = get_audit_user(config)
    related_expense_id: int | None | object = UNSET
    if args.clear_related_expense:
        related_expense_id = None
    elif args.related_expense_id is not None:
        related_expense_id = args.related_expense_id

    account_val: str | None | object = UNSET
    if getattr(args, "clear_account", False):
        account_val = None
    elif getattr(args, "account", None) is not None:
        account_val = args.account

    try:
        private_accounts = get_private_accounts(config)
        transfer = update_private_transfer(
            conn,
            args.id,
            date=args.date,
            amount_eur=args.amount,
            description=args.description,
            account=account_val,
            private_accounts=private_accounts,
            notes=args.notes,
            reasoning=args.reasoning,
            assumptions=args.assumptions,
            related_expense_id=related_expense_id,
            audit_user=audit_user,
        )
    except RecordNotFoundError:
        print(f"Fehler: Privatvorgang #{args.id} nicht gefunden.", file=sys.stderr)
        conn.close()
        sys.exit(1)
    except ValidationError as exc:
        print(f"Fehler: {exc.message}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    conn.close()
    print(f"Privatvorgang #{transfer.id} aktualisiert.")


def cmd_update_transfer(args):
    """Aktualisiert einen internen Transfer."""
    conflicts = [
        (
            "--date/--source-date",
            "--clear-source-date",
            args.source_date is not None and args.clear_source_date,
        ),
        (
            "--target-date",
            "--clear-target-date",
            args.target_date is not None and args.clear_target_date,
        ),
        ("--reference", "--clear-reference", args.reference is not None and args.clear_reference),
        ("--notes", "--clear-notes", args.notes is not None and args.clear_notes),
        (
            "--fee-expense-id",
            "--clear-fee-expense",
            args.fee_expense_id is not None and args.clear_fee_expense,
        ),
    ]
    for set_flag, clear_flag, is_conflict in conflicts:
        if is_conflict:
            print(
                f"Fehler: {set_flag} und {clear_flag} dürfen nicht gleichzeitig verwendet werden.",
                file=sys.stderr,
            )
            sys.exit(1)

    source_date_val = (
        None
        if args.clear_source_date
        else (args.source_date if args.source_date is not None else TRANSFER_UNSET)
    )
    target_date_val = (
        None
        if args.clear_target_date
        else (args.target_date if args.target_date is not None else TRANSFER_UNSET)
    )
    ref_val = (
        None
        if args.clear_reference
        else (args.reference if args.reference is not None else TRANSFER_UNSET)
    )
    notes_val = (
        None if args.clear_notes else (args.notes if args.notes is not None else TRANSFER_UNSET)
    )
    fee_val = (
        None
        if args.clear_fee_expense
        else (args.fee_expense_id if args.fee_expense_id is not None else TRANSFER_UNSET)
    )

    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    config = load_config()
    audit_user = get_audit_user(config)
    try:
        private_accounts = get_private_accounts(config)
        transfer = update_internal_transfer(
            conn,
            args.id,
            source_account=args.source_account,
            target_account=args.target_account,
            amount_eur=args.amount,
            source_date=source_date_val,
            target_date=target_date_val,
            reference=ref_val,
            fee_expense_id=fee_val,
            notes=notes_val,
            private_accounts=private_accounts,
            audit_user=audit_user,
        )
    except RecordNotFoundError:
        print(f"Fehler: Transfer #{args.id} nicht gefunden.", file=sys.stderr)
        conn.close()
        sys.exit(1)
    except ValidationError as exc:
        print(f"Fehler: {exc.message}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    conn.close()
    print(f"Transfer #{transfer.id} aktualisiert ({transfer.status}).")
