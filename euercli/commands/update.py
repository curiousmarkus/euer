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
from ..services.entertainment import calculate_entertainment_breakdown
from ..services.errors import RecordNotFoundError, ValidationError
from ..services.eur import is_entertainment_category
from ..services.expenses import update_expense
from ..services.income import update_income
from ..services.private_transfers import UNSET, update_private_transfer
from ..services.validation import validate_date_plausibility
from ..utils import normalize_cli_rc_type
from .helpers import warn_unusual_date_order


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

    try:
        expense = update_expense(
            conn,
            record_id=args.id,
            payment_date=args.payment_date,
            invoice_date=args.invoice_date,
            vendor=args.vendor,
            category_name=args.category,
            ledger_account_key=args.ledger_account,
            ledger_accounts=ledger_accounts,
            amount_eur=args.amount,
            account=args.account,
            foreign_amount=args.foreign,
            receipt_name=args.receipt,
            invoice_number=args.invoice_number,
            notes=args.notes,
            reasoning=args.reasoning,
            assumptions=args.assumptions,
            vat=args.vat,
            vat_rate=getattr(args, "vat_rate", None),
            entertainment_tip_eur=args.entertainment_tip_eur,
            entertainment_vat_status=args.entertainment_vat_status,
            rc_type=rc_type,
            private_paid=args.private_paid,
            private_accounts=private_accounts,
            tax_mode=tax_mode,
            audit_user=audit_user,
            force=getattr(args, "force", False),
            allow_duplicate=getattr(args, "allow_duplicate", False),
            amount_threshold=get_amount_threshold(config),
        )
    except RecordNotFoundError:
        print(f"Fehler: Ausgabe #{args.id} nicht gefunden.", file=sys.stderr)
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
    warn_unusual_date_order(expense.payment_date, expense.invoice_date)
    for w in validate_date_plausibility(
        payment_date=expense.payment_date,
        invoice_date=expense.invoice_date,
    ):
        print(f"Warnung: {w}", file=sys.stderr)

    print(f"Ausgabe #{args.id} aktualisiert.")

    if is_entertainment_category(expense.category_eur_key):
        breakdown = calculate_entertainment_breakdown(
            amount_eur=expense.amount_eur,
            vat_input=expense.vat_input,
            vat_status=expense.entertainment_vat_status,
        )
        if breakdown.deductible_eur is None:
            print(
                "  Bewirtung: Vorsteuerbehandlung prüfen; ohne belegten Betrag "
                "wird keine 70/30-Aufteilung berechnet."
            )
        else:
            state = " (vorläufig, Belegprüfung offen)" if breakdown.provisional else ""
            print(
                f"  Bewirtung: Zahlbetrag {breakdown.paid_eur:.2f} EUR, "
                f"Vorsteuer {breakdown.vat_input_eur:.2f} EUR, "
                f"Kostenbasis {breakdown.cost_basis_eur:.2f} EUR, "
                f"abziehbar {breakdown.deductible_eur:.2f} EUR, "
                f"nicht abziehbar {breakdown.non_deductible_eur:.2f} EUR{state}"
            )

    warn_missing_receipt(
        expense.receipt_name,
        expense.payment_date,
        "expenses",
        config,
    )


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
            amount_threshold=get_amount_threshold(config),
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
    warn_unusual_date_order(income.payment_date, income.invoice_date)
    for w in validate_date_plausibility(
        payment_date=income.payment_date,
        invoice_date=income.invoice_date,
    ):
        print(f"Warnung: {w}", file=sys.stderr)

    print(f"Einnahme #{args.id} aktualisiert.")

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

    try:
        transfer = update_private_transfer(
            conn,
            args.id,
            date=args.date,
            amount_eur=args.amount,
            description=args.description,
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
