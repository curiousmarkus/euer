import csv
import sys
from datetime import datetime
from pathlib import Path

from ..config import get_ledger_accounts, load_config
from ..db import get_db_connection
from ..services.categories import get_category_list
from ..services.commute import has_complete_commute_record
from ..services.entertainment import calculate_entertainment_breakdown
from ..services.errors import ValidationError
from ..services.eur import (
    get_category_display_name,
    get_category_eur_line,
    is_commute_category,
    is_entertainment_category,
    is_vehicle_use_category,
)
from ..services.expenses import list_expenses
from ..services.income import list_income
from ..services.internal_transfers import list_internal_transfers
from ..services.private_transfers import (
    get_private_paid_expenses,
    get_private_received_income,
    get_private_transfer_list,
)
from ..services.vehicle_use import has_complete_vehicle_use_record
from ..utils import format_rc_type


def infer_booking_status(
    payment_date: str | None,
    invoice_date: str | None,
    receipt_name: str | None,
) -> str:
    has_payment = bool(payment_date)
    has_invoice = bool(invoice_date)
    has_receipt = bool(receipt_name)

    if has_payment and has_invoice and has_receipt:
        return "Vollständig"
    if has_payment and not has_receipt:
        return "Zahlung erfolgt, Beleg fehlt"
    if has_invoice and not has_payment and has_receipt:
        return "Rechnung liegt vor, Zahlung ausstehend"
    if has_invoice and not has_payment and not has_receipt:
        return "Rechnung liegt vor, kein Beleg, Zahlung ausstehend"
    if has_payment and has_receipt and not has_invoice:
        return "Zahlung erfolgt, Rechnungsdatum fehlt"
    if has_payment and has_invoice and not has_receipt:
        return "Zahlung erfolgt, Beleg fehlt"
    return "Unvollständig"


def format_category_label(
    category_name: str | None,
    category_eur_key: str | None,
    year: int | None,
) -> str:
    if not category_name:
        return "Ohne Kategorie"
    category_name = get_category_display_name(category_name, category_eur_key) or category_name
    line = get_category_eur_line(year, category_eur_key) if year is not None else None
    if line is not None:
        return f"({line}) {category_name}"
    return category_name


def cmd_list_expenses(args):
    """Listet Ausgaben."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)

    trash = getattr(args, "trash", False)
    year = args.year if (trash and args.year is None) else (args.year or datetime.now().year)

    rows = list_expenses(
        conn,
        year=year,
        month=args.month,
        category_name=args.category,
        account=getattr(args, "account", None),
        trash_only=trash,
    )
    conn.close()

    if args.format == "csv":
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(
            [
                "ID",
                "Wertstellung",
                "Rechnung",
                "Lieferant",
                "Kategorie",
                "EUR",
                "Konto",
                "Beleg",
                "Status",
                "Fremdwährung",
                "Bemerkung",
                "RC",
                "Vorsteuer",
                "Umsatzsteuer",
                "Trinkgeld",
                "Bewirtung Vorsteuerstatus",
                "Bewirtung Kostenbasis",
                "Bewirtung abziehbar",
                "Bewirtung nicht abziehbar",
                "Kilometer",
                "Kilometersatz",
                "Fahrzeugtyp",
                "Strecke",
                "Anlass",
                "Entfernung (km)",
                "Arbeitstage",
                "Entfernungspauschale Satz",
                "Fortbewegungsart",
                "Pendelstrecke",
                "Rechnungsnummer",
            ]
        )
        for r in rows:
            cat_str = format_category_label(r.category_name, r.category_eur_key, year)
            entertainment = (
                calculate_entertainment_breakdown(
                    amount_eur=r.amount_eur,
                    vat_input=r.vat_input,
                    vat_status=r.entertainment_vat_status,
                    rc_type=r.rc_type,
                )
                if is_entertainment_category(r.category_eur_key)
                else None
            )
            status_str = infer_booking_status(r.payment_date, r.invoice_date, r.receipt_name)
            if (
                not r.receipt_name
                and is_vehicle_use_category(r.category_eur_key)
                and has_complete_vehicle_use_record(
                    distance_km=r.trip_distance_km,
                    rate_per_km=r.trip_rate_per_km,
                    route=r.trip_route,
                    purpose=r.trip_purpose,
                )
            ):
                status_str = "Eigenbeleg (Fahrtdaten)"
            elif (
                not r.receipt_name
                and is_commute_category(r.category_eur_key)
                and has_complete_commute_record(
                    payment_date=r.payment_date,
                    distance_km=r.commute_distance_km,
                    days=r.commute_days,
                    rate_per_km=r.commute_rate_per_km,
                    mode=r.commute_mode,
                    route=r.commute_route,
                )
            ):
                status_str = "Eigenbeleg (Entfernungspauschale)"
            writer.writerow(
                [
                    r.id,
                    r.payment_date or "",
                    r.invoice_date or "",
                    r.vendor,
                    cat_str,
                    f"{r.amount_eur:.2f}",
                    r.account or "",
                    r.receipt_name or "",
                    status_str,
                    r.foreign_amount or "",
                    r.notes or "",
                    format_rc_type(r.rc_type),
                    f"{r.vat_input:.2f}" if r.vat_input else "",
                    f"{r.vat_output:.2f}" if r.vat_output else "",
                    f"{r.entertainment_tip_eur:.2f}" if r.entertainment_tip_eur is not None else "",
                    r.entertainment_vat_status or "",
                    (
                        f"{entertainment.cost_basis_eur:.2f}"
                        if entertainment and entertainment.cost_basis_eur is not None
                        else ""
                    ),
                    (
                        f"{entertainment.deductible_eur:.2f}"
                        if entertainment and entertainment.deductible_eur is not None
                        else ""
                    ),
                    (
                        f"{entertainment.non_deductible_eur:.2f}"
                        if entertainment and entertainment.non_deductible_eur is not None
                        else ""
                    ),
                    f"{r.trip_distance_km:g}" if r.trip_distance_km is not None else "",
                    f"{r.trip_rate_per_km:.2f}" if r.trip_rate_per_km is not None else "",
                    r.trip_vehicle_type or "",
                    r.trip_route or "",
                    r.trip_purpose or "",
                    str(r.commute_distance_km) if r.commute_distance_km is not None else "",
                    str(r.commute_days) if r.commute_days is not None else "",
                    f"{r.commute_rate_per_km:.2f}" if r.commute_rate_per_km is not None else "",
                    r.commute_mode or "",
                    r.commute_route or "",
                    r.invoice_number or "",
                ]
            )
    else:
        if not rows:
            print("Keine Ausgaben gefunden.")
            return

        full_view = bool(getattr(args, "full", False))
        has_vat = any(
            (r.vat_input and r.vat_input != 0) or (r.vat_output and r.vat_output != 0) or r.is_rc
            for r in rows
        )

        if full_view and has_vat:
            row_fmt = (
                "{id:<5} {payment:<12} {invoice:<12} {vendor:<18} {category:<20} {amount:>10} "
                "{account:<12} {receipt:<20} {foreign:<14} {notes:<24} {status:<35} "
                "{rc:<13} {vout:>8} {vin:>8}"
            )
            header = row_fmt.format(
                id="ID",
                payment="Wertstellung",
                invoice="Rechnung",
                vendor="Lieferant",
                category="Kategorie",
                amount="EUR",
                account="Konto",
                receipt="Beleg",
                foreign="Fremdw.",
                notes="Notiz",
                status="Status",
                rc="RC",
                vout="USt",
                vin="VorSt",
            )
            print(header)
            print("-" * len(header))
        elif full_view:
            row_fmt = (
                "{id:<5} {payment:<12} {invoice:<12} {vendor:<20} {category:<24} {amount:>10} "
                "{account:<12} {receipt:<20} {foreign:<14} {notes:<24} {status:<35}"
            )
            header = row_fmt.format(
                id="ID",
                payment="Wertstellung",
                invoice="Rechnung",
                vendor="Lieferant",
                category="Kategorie",
                amount="EUR",
                account="Konto",
                receipt="Beleg",
                foreign="Fremdw.",
                notes="Notiz",
                status="Status",
            )
            print(header)
            print("-" * len(header))
        elif has_vat:
            row_fmt = (
                "{id:<5} {payment:<12} {invoice:<12} {vendor:<18} "
                "{category:<20} {amount:>10} {status:<35} {rc:<13} "
                "{vout:>8} {vin:>8}"
            )
            header = row_fmt.format(
                id="ID",
                payment="Wertstellung",
                invoice="Rechnung",
                vendor="Lieferant",
                category="Kategorie",
                amount="EUR",
                status="Status",
                rc="RC",
                vout="USt",
                vin="VorSt",
            )
            print(header)
            print("-" * len(header))
        else:
            row_fmt = (
                "{id:<5} {payment:<12} {invoice:<12} {vendor:<20} "
                "{category:<24} {amount:>10} {status:<35} {account:<12}"
            )
            header = row_fmt.format(
                id="ID",
                payment="Wertstellung",
                invoice="Rechnung",
                vendor="Lieferant",
                category="Kategorie",
                amount="EUR",
                status="Status",
                account="Konto",
            )
            print(header)
            print("-" * len(header))

        total = 0.0
        vat_out_total = 0.0
        vat_in_total = 0.0
        for r in rows:
            cat_str = format_category_label(r.category_name, r.category_eur_key, year)
            status = infer_booking_status(r.payment_date, r.invoice_date, r.receipt_name)
            if (
                not r.receipt_name
                and is_vehicle_use_category(r.category_eur_key)
                and has_complete_vehicle_use_record(
                    distance_km=r.trip_distance_km,
                    rate_per_km=r.trip_rate_per_km,
                    route=r.trip_route,
                    purpose=r.trip_purpose,
                )
            ):
                status = "Eigenbeleg (Fahrtdaten)"
            elif (
                not r.receipt_name
                and is_commute_category(r.category_eur_key)
                and has_complete_commute_record(
                    payment_date=r.payment_date,
                    distance_km=r.commute_distance_km,
                    days=r.commute_days,
                    rate_per_km=r.commute_rate_per_km,
                    mode=r.commute_mode,
                    route=r.commute_route,
                )
            ):
                status = "Eigenbeleg (Entfernungspauschale)"
            if full_view and has_vat:
                vout_str = f"{r.vat_output:.2f}" if r.vat_output else ""
                vin_str = f"{r.vat_input:.2f}" if r.vat_input else ""
                rc_str = format_rc_type(r.rc_type)
                print(
                    row_fmt.format(
                        id=r.id,
                        payment=r.payment_date or "",
                        invoice=r.invoice_date or "",
                        vendor=r.vendor[:18],
                        category=cat_str[:20],
                        amount=f"{r.amount_eur:.2f}",
                        account=(r.account or "")[:12],
                        receipt=(r.receipt_name or "")[:20],
                        foreign=(r.foreign_amount or "")[:14],
                        notes=(r.notes or "")[:24],
                        status=status[:35],
                        rc=rc_str[:13],
                        vout=vout_str,
                        vin=vin_str,
                    )
                )
                if r.vat_output:
                    vat_out_total += r.vat_output
                if r.vat_input:
                    vat_in_total += r.vat_input
            elif full_view:
                print(
                    row_fmt.format(
                        id=r.id,
                        payment=r.payment_date or "",
                        invoice=r.invoice_date or "",
                        vendor=r.vendor[:20],
                        category=cat_str[:24],
                        amount=f"{r.amount_eur:.2f}",
                        account=(r.account or "")[:12],
                        receipt=(r.receipt_name or "")[:20],
                        foreign=(r.foreign_amount or "")[:14],
                        notes=(r.notes or "")[:24],
                        status=status[:35],
                    )
                )
            elif has_vat:
                vout_str = f"{r.vat_output:.2f}" if r.vat_output else ""
                vin_str = f"{r.vat_input:.2f}" if r.vat_input else ""
                rc_str = format_rc_type(r.rc_type)
                print(
                    row_fmt.format(
                        id=r.id,
                        payment=r.payment_date or "",
                        invoice=r.invoice_date or "",
                        vendor=r.vendor[:18],
                        category=cat_str[:20],
                        amount=f"{r.amount_eur:.2f}",
                        status=status[:35],
                        rc=rc_str[:13],
                        vout=vout_str,
                        vin=vin_str,
                    )
                )
                if r.vat_output:
                    vat_out_total += r.vat_output
                if r.vat_input:
                    vat_in_total += r.vat_input
            else:
                print(
                    row_fmt.format(
                        id=r.id,
                        payment=r.payment_date or "",
                        invoice=r.invoice_date or "",
                        vendor=r.vendor[:20],
                        category=cat_str[:24],
                        amount=f"{r.amount_eur:.2f}",
                        status=status[:35],
                        account=r.account or "",
                    )
                )
            if is_entertainment_category(r.category_eur_key):
                breakdown = calculate_entertainment_breakdown(
                    amount_eur=r.amount_eur,
                    vat_input=r.vat_input,
                    vat_status=r.entertainment_vat_status,
                    rc_type=r.rc_type,
                )
                status_label = {
                    "deductible": "geprüft, abziehbar",
                    "no_deduction": "geprüft, kein Vorsteuerabzug",
                    "needs_review": "Belegprüfung offen",
                }.get(
                    breakdown.status,
                    "unbekannter Status",
                )
                vat_text = f"{r.vat_input:.2f} EUR" if r.vat_input is not None else "nicht erfasst"
                tip_text = (
                    f"{r.entertainment_tip_eur:.2f} EUR"
                    if r.entertainment_tip_eur is not None
                    else "nicht erfasst"
                )
                detail = f"Status {status_label}, Vorsteuer {vat_text}, Trinkgeld {tip_text}"
                if breakdown.cost_basis_eur is None:
                    detail += "; keine 70/30-Aufteilung berechnet"
                else:
                    detail = (
                        f"{detail}, "
                        f"Kostenbasis {breakdown.cost_basis_eur:.2f} EUR, "
                        f"abziehbar {breakdown.deductible_eur:.2f} EUR, "
                        f"nicht abziehbar {breakdown.non_deductible_eur:.2f} EUR"
                    )
                    if breakdown.provisional:
                        detail += " (vorläufig, Belegprüfung offen)"
                print(f"      Bewirtung #{r.id}: {detail}")
            elif is_vehicle_use_category(r.category_eur_key) and r.trip_distance_km is not None:
                print(
                    f"      Fahrtkosten #{r.id}: {r.trip_distance_km:g} km × "
                    f"{(r.trip_rate_per_km or 0):.2f} EUR/km ({r.trip_vehicle_type or 'car'}), "
                    f"Strecke: {r.trip_route or '-'}, Anlass: {r.trip_purpose or '-'}"
                )
            elif is_commute_category(r.category_eur_key) and r.commute_distance_km is not None:
                mode_cli = (r.commute_mode or "other").replace("_", "-")
                print(
                    f"      Entfernungspauschale #{r.id}: {r.commute_distance_km} km × "
                    f"{r.commute_days} Tage × {(r.commute_rate_per_km or 0):.2f} EUR/km "
                    f"({mode_cli}), Strecke: {r.commute_route or '-'}"
                )
            total += r.amount_eur
        print("-" * len(header))
        if full_view and has_vat:
            print(
                row_fmt.format(
                    id="GESAMT",
                    payment="",
                    invoice="",
                    vendor="",
                    category="",
                    amount=f"{total:.2f}",
                    account="",
                    receipt="",
                    foreign="",
                    notes="",
                    status="",
                    rc="",
                    vout=f"{vat_out_total:.2f}",
                    vin=f"{vat_in_total:.2f}",
                )
            )
        elif full_view:
            print(
                row_fmt.format(
                    id="GESAMT",
                    payment="",
                    invoice="",
                    vendor="",
                    category="",
                    amount=f"{total:.2f}",
                    account="",
                    receipt="",
                    foreign="",
                    notes="",
                    status="",
                )
            )
        elif has_vat:
            print(
                row_fmt.format(
                    id="GESAMT",
                    payment="",
                    invoice="",
                    vendor="",
                    category="",
                    amount=f"{total:.2f}",
                    status="",
                    rc="",
                    vout=f"{vat_out_total:.2f}",
                    vin=f"{vat_in_total:.2f}",
                )
            )
        else:
            print(
                row_fmt.format(
                    id="GESAMT",
                    payment="",
                    invoice="",
                    vendor="",
                    category="",
                    amount=f"{total:.2f}",
                    status="",
                    account="",
                )
            )


def cmd_list_income(args):
    """Listet Einnahmen."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)

    trash = getattr(args, "trash", False)
    year = args.year if (trash and args.year is None) else (args.year or datetime.now().year)

    rows = list_income(
        conn,
        year=year,
        month=args.month,
        category_name=args.category,
        account=getattr(args, "account", None),
        trash_only=trash,
    )
    conn.close()

    if args.format == "csv":
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(
            [
                "ID",
                "Wertstellung",
                "Rechnung",
                "Quelle",
                "Kategorie",
                "EUR",
                "Konto",
                "Beleg",
                "Status",
                "Fremdwährung",
                "Bemerkung",
                "Umsatzsteuer",
                "Rechnungsnummer",
                "is_private_received",
                "private_classification",
            ]
        )
        for r in rows:
            cat_str = format_category_label(r.category_name, r.category_eur_key, year)
            writer.writerow(
                [
                    r.id,
                    r.payment_date or "",
                    r.invoice_date or "",
                    r.source,
                    cat_str,
                    f"{r.amount_eur:.2f}",
                    r.account or "",
                    r.receipt_name or "",
                    infer_booking_status(r.payment_date, r.invoice_date, r.receipt_name),
                    r.foreign_amount or "",
                    r.notes or "",
                    f"{r.vat_output:.2f}" if r.vat_output else "",
                    r.invoice_number or "",
                    "1" if r.is_private_received else "0",
                    r.private_classification,
                ]
            )
    else:
        if not rows:
            print("Keine Einnahmen gefunden.")
            return

        full_view = bool(getattr(args, "full", False))
        if full_view:
            row_fmt = (
                "{id:<5} {payment:<12} {invoice:<12} {source:<20} {category:<26} "
                "{amount:>12} {account:<12} {status:<30} {vat:>8} {notes:<24}"
            )
            header = row_fmt.format(
                id="ID",
                payment="Wertstellung",
                invoice="Rechnung",
                source="Quelle",
                category="Kategorie",
                amount="EUR",
                account="Konto",
                status="Status",
                vat="USt",
                notes="Notiz",
            )
        else:
            row_fmt = (
                "{id:<5} {payment:<12} {invoice:<12} {source:<20} {category:<26} "
                "{amount:>12} {account:<12} {status:<30} {vat:>8}"
            )
            header = row_fmt.format(
                id="ID",
                payment="Wertstellung",
                invoice="Rechnung",
                source="Quelle",
                category="Kategorie",
                amount="EUR",
                account="Konto",
                status="Status",
                vat="USt",
            )
        print(header)
        print("-" * len(header))

        total = 0.0
        vat_out_total = 0.0

        for r in rows:
            cat_str = format_category_label(r.category_name, r.category_eur_key, year)
            status = infer_booking_status(r.payment_date, r.invoice_date, r.receipt_name)
            if (
                not r.receipt_name
                and is_vehicle_use_category(r.category_eur_key)
                and has_complete_vehicle_use_record(
                    distance_km=r.trip_distance_km,
                    rate_per_km=r.trip_rate_per_km,
                    route=r.trip_route,
                    purpose=r.trip_purpose,
                )
            ):
                status = "Eigenbeleg (Fahrtdaten)"
            elif (
                not r.receipt_name
                and is_commute_category(r.category_eur_key)
                and has_complete_commute_record(
                    payment_date=r.payment_date,
                    distance_km=r.commute_distance_km,
                    days=r.commute_days,
                    rate_per_km=r.commute_rate_per_km,
                    mode=r.commute_mode,
                    route=r.commute_route,
                )
            ):
                status = "Eigenbeleg (Entfernungspauschale)"
            amount_str = f"{r.amount_eur:.2f}"
            vat_str = f"{r.vat_output:.2f}" if r.vat_output else ""
            if full_view:
                print(
                    row_fmt.format(
                        id=r.id,
                        payment=r.payment_date or "",
                        invoice=r.invoice_date or "",
                        source=r.source[:20],
                        category=cat_str[:26],
                        amount=amount_str,
                        account=(r.account or "")[:12],
                        status=status[:30],
                        vat=vat_str,
                        notes=(r.notes or "")[:24],
                    )
                )
            else:
                print(
                    row_fmt.format(
                        id=r.id,
                        payment=r.payment_date or "",
                        invoice=r.invoice_date or "",
                        source=r.source[:20],
                        category=cat_str[:26],
                        amount=amount_str,
                        account=(r.account or "")[:12],
                        status=status[:30],
                        vat=vat_str,
                    )
                )
            if r.vat_output:
                vat_out_total += r.vat_output
            total += r.amount_eur
        print("-" * len(header))
        if full_view:
            print(
                row_fmt.format(
                    id="GESAMT",
                    payment="",
                    invoice="",
                    source="",
                    category="",
                    amount=f"{total:.2f}",
                    account="",
                    status="",
                    vat=f"{vat_out_total:.2f}",
                    notes="",
                )
            )
        else:
            print(
                row_fmt.format(
                    id="GESAMT",
                    payment="",
                    invoice="",
                    source="",
                    category="",
                    amount=f"{total:.2f}",
                    account="",
                    status="",
                    vat=f"{vat_out_total:.2f}",
                )
            )


def cmd_list_categories(args):
    """Listet alle Kategorien."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)

    rows = get_category_list(conn, args.type)
    conn.close()

    print(f"{'ID':<4} {'Typ':<8} {'EÜR':<14} {'Name':<40}")
    print("-" * 69)
    for r in rows:
        eur = (
            str(get_category_eur_line(args.year, r.eur_key))
            if args.year and get_category_eur_line(args.year, r.eur_key) is not None
            else ("nicht geprüft" if args.year else "jahresabh.")
        )
        display_name = get_category_display_name(r.name, r.eur_key) or r.name
        print(f"{r.id:<4} {r.type:<8} {eur:<14} {display_name:<40}")


def cmd_list_ledger_accounts(args):
    """Listet konfigurierte Buchungskonten."""
    config = load_config()
    try:
        ledger_accounts = get_ledger_accounts(config)
    except ValidationError as exc:
        print(f"Fehler: {exc.message}", file=sys.stderr)
        sys.exit(1)

    if not ledger_accounts:
        print("Kein Kontenrahmen konfiguriert.")
        return

    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    categories = get_category_list(conn)
    conn.close()

    category_map = {category.name.lower(): category for category in categories}
    missing_categories = {
        account.category
        for account in ledger_accounts
        if account.category.lower() not in category_map
    }
    if missing_categories:
        first_missing = sorted(missing_categories)[0]
        print(
            f"Fehler: Kategorie '{first_missing}' aus dem Kontenrahmen existiert nicht in der DB.",
            file=sys.stderr,
        )
        sys.exit(1)

    filtered_accounts = ledger_accounts
    if args.category:
        filtered_accounts = [
            account
            for account in ledger_accounts
            if account.category.lower() == args.category.lower()
        ]

    if not filtered_accounts:
        print("Keine Buchungskonten gefunden.")
        return

    print(f"Kontenrahmen ({len(filtered_accounts)} Konten konfiguriert):")
    print()

    for category in categories:
        accounts_for_category = [
            account
            for account in filtered_accounts
            if account.category.lower() == category.name.lower()
        ]
        if not accounts_for_category:
            continue

        category_info = category_map.get(category.name.lower())
        if category_info is None:
            print(f"Fehler: Kategorie '{category.name}' nicht gefunden.", file=sys.stderr)
            sys.exit(1)

        type_label = "Ausgabe" if category.type == "expense" else "Einnahme"
        display_name = get_category_display_name(category.name, category.eur_key)
        print(f"{display_name} (EÜR-Zeile je Formularjahr, {type_label}):")

        key_width = max(len(account.key) for account in accounts_for_category) + 2
        name_width = max(len(account.name) for account in accounts_for_category) + 2
        for account in accounts_for_category:
            line = f"  {account.key:<{key_width}} {account.name:<{name_width}}"
            if account.account_number:
                line += f" [{account.account_number}]"
            print(line.rstrip())
        print()


def cmd_list_private_deposits(args):
    """Listet Privateinlagen (direkt + Sacheinlagen)."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    year = args.year or datetime.now().year

    transfers = get_private_transfer_list(conn, transfer_type="deposit", year=year)
    # Sacheinlagen kommen aus persistierten Flags in expenses, nicht aus aktueller Config.
    private_paid_expenses = get_private_paid_expenses(conn, year=year)
    conn.close()

    if args.format == "csv":
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(["ID", "Datum", "Beschreibung", "EUR", "Quelle", "Klassifikation"])
        for row in transfers:
            writer.writerow(
                [
                    row.id,
                    row.date,
                    row.description,
                    f"{row.amount_eur:.2f}",
                    "Direktbuchung",
                    "direct",
                ]
            )
        for row in private_paid_expenses:
            writer.writerow(
                [
                    "",
                    row.payment_date or "",
                    row.vendor,
                    f"{-row.amount_eur:.2f}",
                    f"Ausgabe #{row.id} (Sacheinlage)",
                    row.private_classification,
                ]
            )
        return

    if not transfers and not private_paid_expenses:
        print("Keine Privateinlagen gefunden.")
        return

    print(f"Privateinlagen {year}")
    print("=" * 60)
    print(f"{'ID':<5} {'Datum':<12} {'Beschreibung':<30} {'EUR':>10} {'Quelle':<20} {'Klass.':<12}")
    print("-" * 98)

    total = 0.0
    for row in transfers:
        print(
            f"{row.id:<5} {row.date:<12} {row.description[:30]:<30} {row.amount_eur:>10.2f} "
            f"{'Direktbuchung':<20} {'direct':<12}"
        )
        total += row.amount_eur

    for row in private_paid_expenses:
        amount = -row.amount_eur
        source = f"Ausgabe #{row.id}"
        print(
            f"{'--':<5} {(row.payment_date or ''):<12} {row.vendor[:30]:<30} {amount:>10.2f} "
            f"{source:<20} {row.private_classification:<12}"
        )
        total += amount

    print("-" * 98)
    print(f"{'GESAMT':<62} {total:>10.2f}")


def cmd_list_private_withdrawals(args):
    """Listet Privatentnahmen (direkt + privat vereinnahmte Einnahmen)."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    year = args.year or datetime.now().year
    transfers = get_private_transfer_list(conn, transfer_type="withdrawal", year=year)
    private_received_income = get_private_received_income(conn, year=year)
    conn.close()

    if args.format == "csv":
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(["ID", "Datum", "Beschreibung", "EUR", "Quelle"])
        for row in transfers:
            writer.writerow(
                [row.id, row.date, row.description, f"{row.amount_eur:.2f}", "Direktbuchung"]
            )
        for row in private_received_income:
            writer.writerow(
                [
                    "",
                    row.payment_date or "",
                    row.source,
                    f"{row.amount_eur:.2f}",
                    f"Einnahme #{row.id} (Privatkonto)",
                ]
            )
        return

    if not transfers and not private_received_income:
        print("Keine Privatentnahmen gefunden.")
        return

    print(f"Privatentnahmen {year}")
    print("=" * 60)
    print(f"{'ID':<5} {'Datum':<12} {'Beschreibung':<30} {'EUR':>10} {'Quelle':<20}")
    print("-" * 82)
    total = 0.0
    for row in transfers:
        print(
            f"{row.id:<5} {row.date:<12} {row.description[:30]:<30} {row.amount_eur:>10.2f} {'Direktbuchung':<20}"
        )
        total += row.amount_eur
    for row in private_received_income:
        print(
            f"{'--':<5} {(row.payment_date or ''):<12} {row.source[:30]:<30} {row.amount_eur:>10.2f} {f'Einnahme #{row.id}':<20}"
        )
        total += row.amount_eur
    print("-" * 82)
    print(f"{'GESAMT':<49} {total:>10.2f}")


def cmd_list_private_transfers(args):
    """Listet Privateinlagen und Privatentnahmen."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    year = args.year or datetime.now().year
    deposits = get_private_transfer_list(conn, transfer_type="deposit", year=year)
    withdrawals = get_private_transfer_list(conn, transfer_type="withdrawal", year=year)
    private_paid_expenses = get_private_paid_expenses(conn, year=year)
    private_received_income = get_private_received_income(conn, year=year)
    conn.close()

    if args.format == "csv":
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(["type", "id", "date", "description", "amount_eur", "source"])
        for row in deposits:
            writer.writerow(
                ["deposit", row.id, row.date, row.description, f"{row.amount_eur:.2f}", "direct"]
            )
        for row in private_paid_expenses:
            writer.writerow(
                [
                    "deposit",
                    "",
                    row.payment_date or "",
                    row.vendor,
                    f"{-row.amount_eur:.2f}",
                    f"expense:{row.id}",
                ]
            )
        for row in withdrawals:
            writer.writerow(
                [
                    "withdrawal",
                    row.id,
                    row.date,
                    row.description,
                    f"{row.amount_eur:.2f}",
                    "direct",
                ]
            )
        for row in private_received_income:
            writer.writerow(
                [
                    "withdrawal",
                    "",
                    row.payment_date or "",
                    row.source,
                    f"{row.amount_eur:.2f}",
                    f"income:{row.id}",
                ]
            )
        return

    deposits_total = sum(row.amount_eur for row in deposits) + sum(
        -row.amount_eur for row in private_paid_expenses
    )
    withdrawals_total = sum(row.amount_eur for row in withdrawals) + sum(
        row.amount_eur for row in private_received_income
    )

    print(f"Privateinlagen & Privatentnahmen {year}")
    print("=" * 50)
    print()

    print("Privateinlagen (Geld/Werte -> Geschäft):")
    print(f"{'ID':<5} {'Datum':<12} {'Beschreibung':<30} {'EUR':>10} {'Quelle':<20}")
    print("-" * 85)
    for row in deposits:
        print(
            f"{row.id:<5} {row.date:<12} {row.description[:30]:<30} {row.amount_eur:>10.2f} {'Direktbuchung':<20}"
        )
    for row in private_paid_expenses:
        print(
            f"{'--':<5} {(row.payment_date or ''):<12} {row.vendor[:30]:<30} {-row.amount_eur:>10.2f} {f'Ausgabe #{row.id}':<20}"
        )
    print("-" * 85)
    print(f"{'SUMME':<49} {deposits_total:>10.2f} EUR")
    print()

    print("Privatentnahmen (Geld/Werte <- Geschäft):")
    print(f"{'ID':<5} {'Datum':<12} {'Beschreibung':<30} {'EUR':>10} {'Quelle':<20}")
    print("-" * 85)
    for row in withdrawals:
        print(
            f"{row.id:<5} {row.date:<12} {row.description[:30]:<30} {row.amount_eur:>10.2f} {'Direktbuchung':<20}"
        )
    for row in private_received_income:
        print(
            f"{'--':<5} {(row.payment_date or ''):<12} {row.source[:30]:<30} {row.amount_eur:>10.2f} {f'Einnahme #{row.id}':<20}"
        )
    print("-" * 85)
    print(f"{'SUMME':<49} {withdrawals_total:>10.2f} EUR")


def cmd_list_transfers(args):
    """Listet interne Transfers zwischen Betriebskonten."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)

    trash = getattr(args, "trash", False)
    year = args.year if (trash and args.year is None) else (args.year or datetime.now().year)

    rows = list_internal_transfers(
        conn,
        year=year,
        month=args.month,
        account=getattr(args, "account", None),
        trash_only=trash,
    )
    conn.close()

    if args.format == "csv":
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(
            [
                "id",
                "uuid",
                "source_account",
                "target_account",
                "source_date",
                "target_date",
                "amount_eur",
                "reference",
                "fee_expense_id",
                "status",
                "notes",
            ]
        )
        for r in rows:
            writer.writerow(
                [
                    r.id,
                    r.uuid,
                    r.source_account,
                    r.target_account,
                    r.source_date or "",
                    r.target_date or "",
                    f"{r.amount_eur:.2f}",
                    r.reference or "",
                    r.fee_expense_id if r.fee_expense_id is not None else "",
                    r.status,
                    r.notes or "",
                ]
            )
        return

    if not rows:
        print("Keine internen Transfers gefunden.")
        return

    complete_rows = [r for r in rows if r.status == "complete"]
    pending_rows = [r for r in rows if r.status == "pending"]

    def _print_group(title: str, items: list) -> None:
        print(title)
        row_fmt = "{id:<5} {src:<12} {dst:<12} {sdate:<12} {tdate:<12} {amt:>10} {ref:<16} {fee:<6} {status:<10}"
        header = row_fmt.format(
            id="ID",
            src="Quelle",
            dst="Ziel",
            sdate="Quell-Datum",
            tdate="Ziel-Datum",
            amt="EUR",
            ref="Referenz",
            fee="Gebühr",
            status="Status",
        )
        print(header)
        print("-" * len(header))
        for r in items:
            print(
                row_fmt.format(
                    id=r.id,
                    src=r.source_account[:12],
                    dst=r.target_account[:12],
                    sdate=r.source_date or "offen",
                    tdate=r.target_date or "offen",
                    amt=f"{r.amount_eur:.2f}",
                    ref=(r.reference or "")[:16],
                    fee=str(r.fee_expense_id) if r.fee_expense_id is not None else "",
                    status=r.status,
                )
            )

    if complete_rows:
        _print_group(f"Interne Transfers {year}:", complete_rows)
    if pending_rows:
        if complete_rows:
            print()
        _print_group(f"Offene Transfers (Pending) {year}:", pending_rows)
