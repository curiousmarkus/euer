import sys

from ..services.entertainment import calculate_entertainment_breakdown
from ..services.eur import (
    is_commute_category,
    is_entertainment_category,
    is_vehicle_use_category,
)
from ..services.models import Expense


def warn_unusual_date_order(
    payment_date: str | None,
    invoice_date: str | None,
) -> None:
    """Warnt wenn Wertstellungsdatum vor Rechnungsdatum liegt."""
    if payment_date and invoice_date and payment_date < invoice_date:
        print(
            "Warnung: Wertstellungsdatum liegt vor Rechnungsdatum. Bitte prüfen.",
            file=sys.stderr,
        )


def print_expense_details(expense: Expense) -> None:
    """Gibt kategorieabhängige Detailzeilen für Bewirtung, Fahrtkosten oder Entfernungspauschale aus."""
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
    elif is_vehicle_use_category(expense.category_eur_key) and expense.trip_distance_km is not None:
        rate = expense.trip_rate_per_km or 0.0
        vtype = expense.trip_vehicle_type or "car"
        route = expense.trip_route or "-"
        purpose = expense.trip_purpose or "-"
        print(
            f"  Fahrtkosten: {expense.trip_distance_km:g} km × {rate:.2f} EUR/km ({vtype}) | "
            f"Strecke: {route} | Anlass: {purpose}"
        )
    elif is_commute_category(expense.category_eur_key) and expense.commute_distance_km is not None:
        rate = expense.commute_rate_per_km or 0.0
        mode_cli = (expense.commute_mode or "other").replace("_", "-")
        route = expense.commute_route or "-"
        print(
            f"  Entfernungspauschale: {expense.commute_distance_km} km (einfach) × "
            f"{expense.commute_days} Tage × {rate:.2f} EUR/km = "
            f"{expense.amount_eur:.2f} EUR ({mode_cli}) | Strecke: {route}"
        )
