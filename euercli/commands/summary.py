from contextlib import closing
from datetime import datetime
from pathlib import Path

from ..config import load_config
from ..db import get_db_connection
from ..importers import get_tax_config
from ..services.eur import get_eur_field
from ..services.private_transfers import get_private_summary
from ..services.summary import AnnualSummary, build_annual_summary


def _field_label(year: int, key: str, fallback: str) -> str:
    field = get_eur_field(year, key)
    return f"{field.label} (Zeile {field.line})" if field else fallback


def _print_vat(data: AnnualSummary, tax_mode: str) -> None:
    is_partial = data.entertainment and data.entertainment.open_ids
    if tax_mode == "small_business":
        if data.vat_output:
            title = "Umsatzsteuer (Kleinunternehmer)"
            if is_partial:
                title += " – Teilwerte, Bewirtungsprüfung offen"
            print(f"{title}:")
            print(f"  {'USt aus Reverse-Charge (Schuld)':<40} {data.vat_output:>12.2f} EUR")
            print()
        return

    title = (
        "Umsatzsteuer-Voranmeldung (Teilwerte, Bewirtungsprüfung offen)"
        if is_partial
        else "Umsatzsteuer-Voranmeldung (Berechnung)"
    )
    print(f"{title}:")
    print(f"  {'Umsatzsteuer (aus Einnahmen + RC)':<40} {data.vat_output:>12.2f} EUR")
    print(f"  {'Abziehbare Vorsteuer (aus Ausgaben)':<40} {-data.vat_input:>12.2f} EUR")
    print("  " + "-" * 54)
    payment = data.vat_output - data.vat_input
    label = "ZAHLLAST" if payment >= 0 else "ERSTATTUNG"
    print(f"  {label:<40} {payment:>12.2f} EUR")
    print()


def cmd_summary(args):
    """Zeigt Kategorie-Zusammenfassung und die EÜR-Felder des Berichtsjahrs."""
    year = args.year or datetime.now().year
    tax_mode = get_tax_config(load_config())
    with closing(get_db_connection(Path(args.db), read_only=True)) as conn:
        conn.execute("BEGIN")
        data = build_annual_summary(conn, year=year)
        private = get_private_summary(conn, year=year) if args.include_private else None

    print(f"EÜR-Zusammenfassung {year}")
    print("=" * 50)
    print()
    if get_eur_field(year, "input_vat") is None:
        print(
            f"Hinweis: Für {year} ist keine geprüfte Formularzuordnung mitgeliefert. "
            "Beträge erscheinen ohne ELSTER-Zeilennummern."
        )
        print()

    skipped = data.skipped_expenses + data.skipped_income
    if skipped:
        print(
            f"Hinweis: {skipped} Buchung(en) ohne Wertstellungsdatum ausgelassen "
            f"({data.skipped_expenses} Ausgaben, {data.skipped_income} Einnahmen)."
        )
        print(
            "  → Wertstellungsdatum per `euer update expense|income <ID> --payment-date` ergänzen."
        )
        print()

    if data.legacy_rc_count:
        print(f"Hinweis: {data.legacy_rc_count} Reverse-Charge-Buchung(en) ohne EU-/Drittland-Typ.")
        print(
            "  → Für die spätere USt-Voranmeldung bitte per `euer update expense <ID> --rc eu|third-country` nachpflegen."
        )
        print()

    print("Ausgaben nach Kategorie:")
    for line in data.expenses:
        print(f"  {line.display_label:<56} {line.amount:>12.2f} EUR")
    print("  " + "-" * 70)
    print(f"  {'GESAMT Ausgaben (bekannte, geprüfte Werte)':<56} {data.expense_total:>12.2f} EUR")
    print()

    entertainment = data.entertainment
    if entertainment:
        print("Bewirtungsaufwendungen:")
        print(f"  {'Geprüfte Zahlungsvorgänge (100%)':<56} {entertainment.payment:>12.2f} EUR")
        print(
            f"  {_field_label(year, 'entertainment_deductible', 'Abziehbar (70%)'):<56} "
            f"{-entertainment.deductible:>12.2f} EUR"
        )
        print(
            f"  {_field_label(year, 'entertainment_non_deductible', 'Nicht abziehbar (30%)'):<56} "
            f"{entertainment.non_deductible:>12.2f} EUR"
        )
        if entertainment.open_ids:
            ids = ", ".join(f"#{entry_id}" for entry_id in entertainment.open_ids)
            print(
                f"  Prüfung offen: {len(entertainment.open_ids)} Buchung(en) {ids}. "
                "Vorläufige Teilbeträge stehen oben; EÜR und Gewinn sind unvollständig."
            )
        print()

    _print_vat(data, tax_mode)

    print("Einnahmen nach Kategorie:")
    for line in data.income:
        print(f"  {line.display_label:<56} {line.amount:>12.2f} EUR")
    print("  " + "-" * 70)
    print(f"  {'GESAMT Einnahmen':<56} {data.income_total:>12.2f} EUR")
    print()

    if entertainment and entertainment.open_ids:
        print(
            f"Vorläufiger Zwischensaldo ohne ungeprüfte Bewirtungen: {data.result:.2f} EUR "
            "(unvollständig)"
        )
    else:
        print("  " + "=" * 70)
        label = "GEWINN" if data.result >= 0 else "VERLUST"
        print(f"  {label:<56} {data.result:>12.2f} EUR")

    if private is not None:
        deposit_label = _field_label(year, "private_deposits", "Privateinlagen (Zeile ungeprüft)")
        withdrawal_label = _field_label(
            year, "private_withdrawals", "Privatentnahmen (Zeile ungeprüft)"
        )
        print()
        print("Privatvorgänge:")
        print(f"  {deposit_label:<56} {private['deposits_total']:>12.2f} EUR")
        print(f"  {withdrawal_label:<56} {private['withdrawals_total']:>12.2f} EUR")
