import csv
import json
import sys
from pathlib import Path

from ..config import load_config
from ..db import get_db_connection
from ..importers import get_tax_config
from ..services.commute import has_complete_commute_record
from ..services.decisions import STATUS_LABELS
from ..services.eur import (
    is_commute_category,
    is_entertainment_category,
    is_paid_vat_category,
    is_vehicle_use_category,
)
from ..services.vehicle_use import has_complete_vehicle_use_record
from ..utils import format_missing_fields


def is_gezahlte_ust(category_key: str | None) -> bool:
    return is_paid_vat_category(category_key)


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

    receipt_required = not is_gezahlte_ust(row["eur_key"])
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


def cmd_incomplete_list(args):
    """Listet unvollständige Buchungen."""
    db_path = Path(args.db)
    conn = get_db_connection(db_path)
    config = load_config()
    tax_mode = get_tax_config(config)

    rows: list[dict] = []

    def append_row(row, kind, missing):
        has_data_gaps = bool(missing)
        has_reasoning_gap = row["decision_status"] != "current"
        if not {
            "all": has_data_gaps or has_reasoning_gap,
            "data": has_data_gaps,
            "reasoning": has_reasoning_gap,
            "reasoning-only": has_reasoning_gap and not has_data_gaps,
        }[args.missing]:
            return
        if has_reasoning_gap:
            reasons = json.loads(row["decision_status_reasons"])
            missing.append("reasoning (" + ", ".join(STATUS_LABELS[r] for r in reasons) + ")")
        rows.append({**dict(row), "type": kind, "missing_fields": missing})

    for kind, table, party, collect in (
        ("expense", "expenses", "vendor", collect_expense_missing),
        ("income", "income", "source", collect_income_missing),
    ):
        if args.type not in (None, kind):
            continue
        query = f"""
            SELECT b.*, b.{party} AS party, c.name AS category_name, c.eur_key
            FROM {table} b LEFT JOIN categories c ON b.category_id = c.id
            WHERE b.deleted_at IS NULL
        """
        params = []
        if args.year:
            query += " AND strftime('%Y', COALESCE(b.payment_date, b.invoice_date)) = ?"
            params.append(str(args.year))
        for row in conn.execute(query, params):
            append_row(row, kind, collect(row, tax_mode))

    if args.type in (None, "transfer") and args.missing != "data":
        query = """SELECT id, date AS payment_date, NULL AS invoice_date, description AS party,
                          NULL AS category_name, amount_eur, NULL AS account, NULL AS receipt_name,
                          notes, decision_status, decision_status_reasons FROM private_transfers
                   WHERE deleted_at IS NULL AND decision_status != 'current'"""
        params = []
        if args.year:
            query += " AND strftime('%Y', date) = ?"
            params.append(str(args.year))
        for row in conn.execute(query, params):
            append_row(row, "transfer", [])

    rows.sort(
        key=lambda r: (
            r["payment_date"] or r["invoice_date"] or "",
            r["id"],
        ),
        reverse=True,
    )

    if args.format == "csv":
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(
            [
                "ID",
                "Typ",
                "Wertstellung",
                "Rechnung",
                "Partei",
                "Kategorie",
                "EUR",
                "Konto",
                "Beleg",
                "Fehlende Felder",
                "Notizen",
            ]
        )
        for r in rows:
            missing = format_missing_fields(r["missing_fields"])
            writer.writerow(
                [
                    r["id"],
                    r["type"],
                    r["payment_date"] or "",
                    r["invoice_date"] or "",
                    r["party"] or "",
                    r["category_name"] or "",
                    f"{r['amount_eur']:.2f}" if r["amount_eur"] is not None else "",
                    r["account"] or "",
                    r["receipt_name"] or "",
                    missing,
                    r["notes"] or "",
                ]
            )
        conn.close()
        return

    if not rows:
        print("Keine unvollständigen Einträge gefunden.")
        conn.close()
        return

    print(
        f"{'ID':<5} {'Typ':<9} {'Payment':<12} {'Invoice':<12} {'Partei':<18} {'Kategorie':<22} {'EUR':>10} {'Fehlt':<25}"
    )
    print("-" * 125)
    for r in rows:
        missing = format_missing_fields(r["missing_fields"])
        amount_str = f"{r['amount_eur']:.2f}" if r["amount_eur"] is not None else ""
        print(
            f"{r['id']:<5} {r['type']:<9} {(r['payment_date'] or ''):<12} {(r['invoice_date'] or ''):<12} {(r['party'] or '')[:18]:<18} {(r['category_name'] or '')[:22]:<22} {amount_str:>10} {missing}"
        )
    print()
    print(
        "Hinweis: Unvollständige Buchungen bitte per `euer update expense|income|private-transfer <ID>` vervollständigen."
    )
    print(
        "Fehlende Felder: payment_date, invoice_date, category, receipt, vat, "
        "entertainment_vat_status, account, rc_type, reasoning."
    )
    conn.close()
