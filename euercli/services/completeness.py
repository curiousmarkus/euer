"""Gemeinsame Datenprüfungen für erfasste Buchungen."""

from .commute import has_complete_commute_record
from .eur import (
    is_commute_category,
    is_entertainment_category,
    is_paid_vat_category,
    is_vehicle_use_category,
)
from .vehicle_use import has_complete_vehicle_use_record


def collect_expense_missing(row: dict, tax_mode: str) -> list[str]:
    missing: list[str] = []

    if is_vehicle_use_category(row["eur_key"]):
        if not row["payment_date"]:
            missing.append("payment_date")
        if not has_complete_vehicle_use_record(
            distance_km=row["trip_distance_km"] if "trip_distance_km" in row.keys() else None,
            rate_per_km=row["trip_rate_per_km"] if "trip_rate_per_km" in row.keys() else None,
            route=row["trip_route"] if "trip_route" in row.keys() else None,
            purpose=row["trip_purpose"] if "trip_purpose" in row.keys() else None,
        ):
            if not (row["trip_distance_km"] if "trip_distance_km" in row.keys() else None):
                missing.append("trip_distance_km")
            if not (row["trip_rate_per_km"] if "trip_rate_per_km" in row.keys() else None):
                missing.append("trip_rate_per_km")
            if not (
                row["trip_route"].strip()
                if "trip_route" in row.keys() and row["trip_route"]
                else None
            ):
                missing.append("trip_route")
            if not (
                row["trip_purpose"].strip()
                if "trip_purpose" in row.keys() and row["trip_purpose"]
                else None
            ):
                missing.append("trip_purpose")
        if row["rc_type"] != "none":
            missing.append("rc_type")
        return missing

    if is_commute_category(row["eur_key"]):
        if not row["payment_date"]:
            missing.append("payment_date")
        if not has_complete_commute_record(
            payment_date=row["payment_date"],
            distance_km=(
                row["commute_distance_km"] if "commute_distance_km" in row.keys() else None
            ),
            days=row["commute_days"] if "commute_days" in row.keys() else None,
            rate_per_km=(
                row["commute_rate_per_km"] if "commute_rate_per_km" in row.keys() else None
            ),
            mode=row["commute_mode"] if "commute_mode" in row.keys() else None,
            route=row["commute_route"] if "commute_route" in row.keys() else None,
        ):
            if not (row["commute_distance_km"] if "commute_distance_km" in row.keys() else None):
                missing.append("commute_distance_km")
            if not (row["commute_days"] if "commute_days" in row.keys() else None):
                missing.append("commute_days")
            if not (row["commute_rate_per_km"] if "commute_rate_per_km" in row.keys() else None):
                missing.append("commute_rate_per_km")
            if not (row["commute_mode"] if "commute_mode" in row.keys() else None):
                missing.append("commute_mode")
            if not (
                row["commute_route"].strip()
                if "commute_route" in row.keys() and row["commute_route"]
                else None
            ):
                missing.append("commute_route")
        if row["rc_type"] != "none":
            missing.append("rc_type")
        return missing

    if not row["payment_date"]:
        missing.append("payment_date")
    if not row["invoice_date"]:
        missing.append("invoice_date")

    if row["category_id"] is None:
        missing.append("category")

    receipt_required = not is_paid_vat_category(row["eur_key"])
    if receipt_required and not row["receipt_name"]:
        missing.append("receipt")

    if not row["account"]:
        missing.append("account")

    if tax_mode == "standard":
        if row["rc_type"] != "none":
            if row["vat_input"] is None or row["vat_output"] is None:
                missing.append("vat")
        else:
            if row["vat_input"] is None:
                missing.append("vat")

    if row["rc_type"] == "unclassified":
        missing.append("rc_type")

    if is_entertainment_category(row["eur_key"]) and (
        row["entertainment_vat_status"] not in {"deductible", "no_deduction"}
        or row["amount_eur"] >= 0
        or row["rc_type"] != "none"
    ):
        missing.append("entertainment_vat_status")

    return missing


def collect_income_missing(row: dict, tax_mode: str) -> list[str]:
    missing: list[str] = []

    if not row["payment_date"]:
        missing.append("payment_date")
    if not row["invoice_date"]:
        missing.append("invoice_date")

    if row["category_id"] is None:
        missing.append("category")

    if not row["receipt_name"]:
        missing.append("receipt")

    if row["payment_date"] and not row["account"]:
        missing.append("account")

    if tax_mode == "standard" and row["vat_output"] is None:
        missing.append("vat")

    return missing
