import sys
from pathlib import Path

from ..config import (
    get_amount_threshold,
    get_audit_user,
    get_default_account,
    get_ledger_accounts,
    get_private_accounts,
    load_config,
    warn_missing_receipt,
)
from ..db import get_db_connection
from ..importers import get_tax_config
from ..services.categories import get_category_list, get_ledger_accounts_for_category
from ..services.errors import ValidationError
from ..services.expenses import create_expense
from ..services.income import create_income
from ..services.internal_transfers import create_internal_transfer
from ..services.private_transfers import create_private_transfer
from ..services.validation import validate_date_plausibility
from ..utils import format_amount, normalize_cli_rc_type
from .helpers import print_expense_details, warn_unusual_date_order


def _print_category_error_with_ledger_hint(conn, booking_type: str, ledger_accounts) -> None:
    print("Fehler: Kategorie erforderlich.", file=sys.stderr)
    print("Verfügbare Kategorien:", file=sys.stderr)
    for category in get_category_list(conn, booking_type):
        accounts = get_ledger_accounts_for_category(category.name, ledger_accounts)
        if not accounts:
            continue
        account_keys = ", ".join(account.key for account in accounts)
        print(f"  - {category.name} (Konten: {account_keys})", file=sys.stderr)
    print(
        "Tipp: Verwende --ledger-account <Schlüssel>, um die Kategorie automatisch zu setzen.",
        file=sys.stderr,
    )


def cmd_add_expense(args):
    """Fügt eine Ausgabe hinzu."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    config = load_config()
    audit_user = get_audit_user(config)
    tax_mode = get_tax_config(config)
    try:
        private_accounts = get_private_accounts(config)
        default_account = get_default_account(config)
        ledger_accounts = get_ledger_accounts(config)
    except ValidationError as exc:
        print(f"Fehler: {exc.message}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    rc_type = normalize_cli_rc_type(args.rc)
    is_rc = rc_type != "none"

    if (
        tax_mode == "small_business"
        and not is_rc
        and args.vat is not None
        and (args.category or "").casefold() != "bewirtungsaufwendungen"
    ):
        print(
            "Warnung: --vat wird im Kleinunternehmermodus bei normalen Ausgaben ignoriert.",
            file=sys.stderr,
        )

    has_trip_flags = any(
        getattr(args, attr, None) is not None
        for attr in (
            "trip_distance_km",
            "trip_rate_per_km",
            "trip_vehicle_type",
            "trip_route",
            "trip_purpose",
        )
    )
    if not args.category and not args.ledger_account and ledger_accounts and not has_trip_flags:
        _print_category_error_with_ledger_hint(conn, "expense", ledger_accounts)
        conn.close()
        sys.exit(1)

    warnings: list[str] = []
    try:
        expense = create_expense(
            conn,
            payment_date=args.payment_date,
            invoice_date=args.invoice_date,
            vendor=args.vendor,
            amount_eur=args.amount,
            category_name=args.category,
            ledger_account_key=args.ledger_account,
            ledger_accounts=ledger_accounts,
            account=args.account,
            default_account=default_account,
            foreign_amount=args.foreign,
            receipt_name=args.receipt,
            invoice_number=args.invoice_number,
            notes=args.notes,
            reasoning=args.reasoning,
            assumptions=args.assumptions,
            rc_type=rc_type,
            vat=args.vat,
            vat_rate=getattr(args, "vat_rate", None),
            entertainment_tip_eur=args.entertainment_tip_eur,
            entertainment_vat_status=args.entertainment_vat_status,
            trip_distance_km=getattr(args, "trip_distance_km", None),
            trip_rate_per_km=getattr(args, "trip_rate_per_km", None),
            trip_vehicle_type=getattr(args, "trip_vehicle_type", None),
            trip_route=getattr(args, "trip_route", None),
            trip_purpose=getattr(args, "trip_purpose", None),
            private_paid=bool(args.private_paid),
            private_accounts=private_accounts,
            tax_mode=tax_mode,
            audit_user=audit_user,
            force=getattr(args, "force", False),
            allow_duplicate=getattr(args, "allow_duplicate", False),
            amount_threshold=get_amount_threshold(config),
            warnings_out=warnings,
        )
    except ValidationError as exc:
        if exc.code == "category_not_found" and args.category:
            print(f"Fehler: Kategorie '{args.category}' nicht gefunden.", file=sys.stderr)
            print("Verfügbare Kategorien:", file=sys.stderr)
            for category in get_category_list(conn, "expense"):
                print(f"  - {category.name}", file=sys.stderr)
            conn.close()
            sys.exit(1)
        if exc.code == "duplicate":
            existing_id = exc.details.get("existing_id")
            print(
                f"Warnung: Duplikat erkannt (ID {existing_id}), überspringe.",
                file=sys.stderr,
            )
            conn.close()
            return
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

    vat_info = ""
    vat_output_val = expense.vat_output or 0.0
    vat_input_val = expense.vat_input or 0.0
    if vat_output_val > 0 or vat_input_val > 0:
        if tax_mode == "small_business":
            vat_info = f" (USt-VA: {vat_output_val:.2f})"
        else:
            diff = vat_output_val - vat_input_val
            vat_info = (
                f" (Vorst: {vat_input_val:.2f}, USt: {vat_output_val:.2f}, Saldo: {diff:.2f})"
            )

    print(
        f"Ausgabe #{expense.id} hinzugefügt: {expense.vendor} {format_amount(expense.amount_eur)} EUR{vat_info}"
    )

    print_expense_details(expense)

    warn_missing_receipt(
        expense.receipt_name,
        expense.payment_date,
        "expenses",
        config,
    )


def cmd_add_income(args):
    """Fügt eine Einnahme hinzu."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    config = load_config()
    audit_user = get_audit_user(config)
    tax_mode = get_tax_config(config)
    try:
        private_accounts = get_private_accounts(config)
        default_account = get_default_account(config)
        ledger_accounts = get_ledger_accounts(config)
    except ValidationError as exc:
        print(f"Fehler: {exc.message}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    if not args.category and not args.ledger_account and ledger_accounts:
        _print_category_error_with_ledger_hint(conn, "income", ledger_accounts)
        conn.close()
        sys.exit(1)

    warnings: list[str] = []
    try:
        income = create_income(
            conn,
            payment_date=args.payment_date,
            invoice_date=args.invoice_date,
            source=args.source,
            amount_eur=args.amount,
            category_name=args.category,
            ledger_account_key=args.ledger_account,
            ledger_accounts=ledger_accounts,
            account=getattr(args, "account", None),
            default_account=default_account,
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
            amount_threshold=get_amount_threshold(config),
            warnings_out=warnings,
        )
    except ValidationError as exc:
        if exc.code == "category_not_found" and args.category:
            print(f"Fehler: Kategorie '{args.category}' nicht gefunden.", file=sys.stderr)
            print("Verfügbare Kategorien:", file=sys.stderr)
            for category in get_category_list(conn, "income"):
                print(f"  - {category.name}", file=sys.stderr)
            conn.close()
            sys.exit(1)
        if exc.code == "duplicate":
            existing_id = exc.details.get("existing_id")
            print(
                f"Warnung: Duplikat erkannt (ID {existing_id}), überspringe.",
                file=sys.stderr,
            )
            conn.close()
            return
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

    vat_info = f" (USt: {income.vat_output:.2f})" if income.vat_output else ""

    print(
        f"Einnahme #{income.id} hinzugefügt: {income.source} {format_amount(income.amount_eur)} EUR{vat_info}"
    )
    if income.is_private_received and income.payment_date:
        print(
            f"  Hinweis: Privat vereinnahmt ({income.account}); abgeleitete Privatentnahme "
            f"{format_amount(income.amount_eur)} EUR am {income.payment_date}."
        )

    warn_missing_receipt(
        income.receipt_name,
        income.payment_date,
        "income",
        config,
    )


def _cmd_add_private_transfer(args, *, transfer_type: str) -> None:
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    config = load_config()
    audit_user = get_audit_user(config)
    try:
        private_accounts = get_private_accounts(config)
        transfer = create_private_transfer(
            conn,
            date=args.date,
            transfer_type=transfer_type,
            amount_eur=args.amount,
            description=args.description,
            account=getattr(args, "account", None),
            private_accounts=private_accounts,
            notes=args.notes,
            reasoning=args.reasoning,
            assumptions=args.assumptions,
            related_expense_id=args.related_expense_id,
            audit_user=audit_user,
        )
    except ValidationError as exc:
        if exc.code == "duplicate":
            existing_id = exc.details.get("existing_id")
            print(
                f"Warnung: Duplikat erkannt (ID {existing_id}), überspringe.",
                file=sys.stderr,
            )
            conn.close()
            return
        print(f"Fehler: {exc.message}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    conn.close()

    label = "Privateinlage" if transfer_type == "deposit" else "Privatentnahme"
    print(
        f"{label} #{transfer.id} hinzugefügt: {transfer.description} "
        f"{format_amount(transfer.amount_eur)} EUR"
    )


def cmd_add_private_deposit(args):
    """Fügt eine direkte Privateinlage hinzu."""
    _cmd_add_private_transfer(args, transfer_type="deposit")


def cmd_add_private_withdrawal(args):
    """Fügt eine direkte Privatentnahme hinzu."""
    _cmd_add_private_transfer(args, transfer_type="withdrawal")


def cmd_add_transfer(args):
    """Fügt einen internen Transfer zwischen zwei Betriebskonten hinzu."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    config = load_config()
    audit_user = get_audit_user(config)
    try:
        private_accounts = get_private_accounts(config)
        transfer = create_internal_transfer(
            conn,
            source_account=args.source_account,
            target_account=args.target_account,
            amount_eur=args.amount,
            source_date=args.source_date,
            target_date=args.target_date,
            reference=args.reference,
            fee_expense_id=args.fee_expense_id,
            notes=args.notes,
            private_accounts=private_accounts,
            audit_user=audit_user,
        )
    except ValidationError as exc:
        print(f"Fehler: {exc.message}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    conn.close()
    print(
        f"Transfer #{transfer.id} hinzugefügt ({transfer.status}): "
        f"{transfer.source_account} -> {transfer.target_account} {format_amount(transfer.amount_eur)} EUR"
    )


def cmd_add_commute(args):
    """Fügt eine Entfernungspauschale (Wohnung – erste Betriebsstätte) hinzu."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    config = load_config()
    audit_user = get_audit_user(config)
    tax_mode = get_tax_config(config)
    try:
        private_accounts = get_private_accounts(config)
    except ValidationError as exc:
        print(f"Fehler: {exc.message}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    warnings: list[str] = []
    try:
        expense = create_expense(
            conn,
            payment_date=args.payment_date,
            vendor=args.vendor,
            category_name="Entfernungspauschale (Wohnung–Betriebsstätte)",
            commute_distance_km=args.commute_distance_km,
            commute_days=args.commute_days,
            commute_mode=args.commute_mode,
            commute_route=args.commute_route,
            receipt_name=args.receipt,
            notes=args.notes,
            reasoning=args.reasoning,
            assumptions=args.assumptions,
            private_accounts=private_accounts,
            tax_mode=tax_mode,
            audit_user=audit_user,
            force=getattr(args, "force", False),
            allow_duplicate=getattr(args, "allow_duplicate", False),
            amount_threshold=get_amount_threshold(config),
            warnings_out=warnings,
        )
    except ValidationError as exc:
        if exc.code == "duplicate":
            existing_id = exc.details.get("existing_id")
            print(
                f"Warnung: Duplikat erkannt (ID {existing_id}), überspringe.",
                file=sys.stderr,
            )
            conn.close()
            return
        print(f"Fehler: {exc.message}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    conn.close()
    for warning in warnings:
        print(f"Warnung: {warning}", file=sys.stderr)
    for w in validate_date_plausibility(
        payment_date=expense.payment_date,
        invoice_date=expense.invoice_date,
    ):
        print(f"Warnung: {w}", file=sys.stderr)

    print(
        f"Ausgabe #{expense.id} hinzugefügt: {expense.vendor} {format_amount(expense.amount_eur)} EUR"
    )
    print_expense_details(expense)
    warn_missing_receipt(
        expense.receipt_name,
        expense.payment_date,
        "expenses",
        config,
    )
