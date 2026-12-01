import csv
import json
import math
import sys

from .services.decisions import validate_decision
from .services.errors import ValidationError
from .utils import parse_amount, parse_bool


def get_row_value(row: dict, *keys: str) -> object | None:
    """Liest den ersten nicht-leeren Wert aus einem Dict."""
    for key in keys:
        if key in row:
            value = row[key]
        else:
            bom_key = f"\ufeff{key}"
            if bom_key not in row:
                continue
            value = row[bom_key]
        if value is None:
            continue
        if isinstance(value, str):
            value = value.strip()
            if value == "":
                continue
        return value
    return None


def normalize_category_name(value: object) -> str | None:
    """Normalisiert Kategorienamen (entfernt optionale EÜR-Zeilennummern)."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith(")") and " (" in text:
        base, _, tail = text.rpartition(" (")
        suffix = tail[:-1].strip()
        if suffix.isdigit() or (
            suffix.casefold().startswith("zeile ") and suffix[6:].strip().isdigit()
        ):
            return base
    return text


def parse_import_type(value: object) -> str | None:
    """Normalisiert Typ-Angaben auf 'expense', 'income' oder 'transfer'."""
    if value is None:
        return None
    text = str(value).strip().lower()
    mapping = {
        "expense": "expense",
        "expenses": "expense",
        "ausgabe": "expense",
        "ausgaben": "expense",
        "debit": "expense",
        "outflow": "expense",
        "outgoing": "expense",
        "income": "income",
        "einnahme": "income",
        "einnahmen": "income",
        "credit": "income",
        "inflow": "income",
        "incoming": "income",
        "transfer": "transfer",
        "umbuchung": "transfer",
        "umbuchungen": "transfer",
        "internal_transfer": "transfer",
        "internal-transfer": "transfer",
    }
    return mapping.get(text)


def get_tax_config(config: dict) -> str:
    """Gibt den Steuermodus ('small_business' oder 'standard') zurück."""
    return config.get("tax", {}).get("mode", "small_business")


def normalize_import_rc_type(value: object | None) -> str | None:
    """Normalisiert Importwerte für RC-Typen auf DB-Werte."""
    if value is None:
        return "none"
    text = str(value).strip().lower().replace(" ", "_")
    if not text:
        return "none"
    mapping = {
        "0": "none",
        "false": "none",
        "no": "none",
        "nein": "none",
        "n": "none",
        "eu": "eu",
        "third-country": "third_country",
        "third_country": "third_country",
        "unclassified": "unclassified",
    }
    return mapping.get(text)


def parse_vat_rate(value: object | None) -> float | None:
    """Parst USt-Sätze aus Importwerten wie 19, 19% oder 19,0 %."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("%"):
        text = text[:-1].strip()
    return parse_amount(text)


def _has_row_key(row: dict, key: str) -> bool:
    return key in row or f"\ufeff{key}" in row


def _collect_alias_conflicts(row: dict, groups: list[tuple[str, tuple[str, ...]]]) -> list[str]:
    conflicts: list[str] = []
    for label, keys in groups:
        seen_values: list[str] = []
        for key in keys:
            val = get_row_value(row, key)
            if val is None:
                continue
            if label == "amount_eur":
                parsed = parse_amount(val)
                text = f"{parsed:.6f}" if parsed is not None else str(val).strip()
            elif label in ("source_account", "target_account", "type"):
                text = str(val).strip().lower()
            else:
                text = str(val).strip()
            if text and text not in seen_values:
                seen_values.append(text)
        if len(seen_values) > 1:
            conflicts.append(f"conflicting_{label}")
    return conflicts


def normalize_import_row(row: dict) -> dict:
    """Normalisiert Importzeile auf kanonische Keys."""
    raw_type = get_row_value(row, "type", "kind", "direction", "Typ")
    amount_value = get_row_value(row, "amount_eur", "amount", "EUR", "Betrag", "Betrag in EUR")
    amount = parse_amount(amount_value)

    has_explicit_type = raw_type is not None and str(raw_type).strip() != ""
    row_type = parse_import_type(raw_type) if has_explicit_type else None
    invalid_type = has_explicit_type and row_type is None

    has_quelle_header = _has_row_key(row, "Quelle") and not _has_row_key(row, "Lieferant")
    has_private_income_cols = _has_row_key(row, "is_private_received") or _has_row_key(
        row, "private_classification"
    )
    if not has_explicit_type:
        if has_quelle_header and (
            get_row_value(row, "Quelle") is not None or has_private_income_cols
        ):
            row_type = "income"
        elif amount is not None:
            if amount < 0:
                row_type = "expense"
            elif amount > 0:
                row_type = "income"

    category_value = get_row_value(row, "category", "category_name", "Kategorie")

    payment_date = get_row_value(
        row,
        "payment_date",
        "value_date",
        "date",
        "Datum",
        "Wertstellung",
        "Wertstellungsdatum",
    )
    invoice_date = get_row_value(
        row,
        "invoice_date",
        "Rechnungsdatum",
        "Rechnung",
        "invoice",
    )
    source_date = get_row_value(
        row,
        "source_date",
        "payment_date",
        "value_date",
        "date",
        "Datum",
        "Wertstellung",
        "Wertstellungsdatum",
    )
    target_date = get_row_value(
        row,
        "target_date",
        "Ziel-Datum",
        "Zielwertstellung",
    )
    rc_jurisdiction_value = get_row_value(
        row,
        "rc_jurisdiction",
        "rc-jurisdiction",
        "RC-Jurisdiktion",
    )
    rc_value = get_row_value(row, "rc_type", "rc", "is_rc", "RC")
    rc_type = normalize_import_rc_type(rc_value)
    if parse_bool(rc_value):
        rc_type = normalize_import_rc_type(rc_jurisdiction_value)
    elif rc_value is None and rc_jurisdiction_value is not None:
        rc_type = normalize_import_rc_type(rc_jurisdiction_value)

    vat_rate_raw = get_row_value(row, "vat_rate", "vat-rate", "Steuersatz")
    vat_code = get_row_value(row, "vat_code", "vat-code", "Steuerklasse")
    entertainment_tip_raw = get_row_value(
        row,
        "entertainment_tip_eur",
        "tip",
        "Trinkgeld",
    )
    entertainment_vat_status_raw = get_row_value(
        row,
        "entertainment_vat_status",
        "Bewirtung Vorsteuerstatus",
    )
    trip_distance_raw = get_row_value(row, "trip_distance_km", "Kilometer")
    trip_rate_raw = get_row_value(row, "trip_rate_per_km", "trip_rate", "Kilometersatz")
    trip_vehicle_type_raw = get_row_value(row, "trip_vehicle_type", "vehicle_type", "Fahrzeugtyp")
    trip_route_raw = get_row_value(row, "trip_route", "Strecke")
    trip_purpose_raw = get_row_value(row, "trip_purpose", "purpose", "Anlass")

    commute_distance_raw = get_row_value(
        row, "commute_distance_km", "Entfernung (km)", "Entfernung"
    )
    commute_days_raw = get_row_value(row, "commute_days", "days", "Arbeitstage")
    commute_rate_raw = get_row_value(
        row, "commute_rate_per_km", "commute_rate", "Entfernungspauschale Satz"
    )
    commute_mode_raw = get_row_value(row, "commute_mode", "mode", "Fortbewegungsart")
    commute_route_raw = get_row_value(row, "commute_route", "Pendelstrecke")

    # Generisches Alias `km` / `route`: je nach vorhandenen Spalten zuordnen
    generic_km_raw = get_row_value(row, "km")
    generic_route_raw = get_row_value(row, "route")
    is_commute_hint = (
        commute_days_raw is not None
        or commute_mode_raw is not None
        or commute_distance_raw is not None
        or (isinstance(category_value, str) and "entfernungspauschale" in category_value.lower())
    )
    if generic_km_raw is not None:
        if is_commute_hint and commute_distance_raw is None:
            commute_distance_raw = generic_km_raw
        elif not is_commute_hint and trip_distance_raw is None:
            trip_distance_raw = generic_km_raw
    if generic_route_raw is not None:
        if is_commute_hint and commute_route_raw is None:
            commute_route_raw = generic_route_raw
        elif not is_commute_hint and trip_route_raw is None:
            trip_route_raw = generic_route_raw

    alias_conflicts = _collect_alias_conflicts(
        row,
        [
            ("type", ("type", "kind", "direction", "Typ")),
            ("amount_eur", ("amount_eur", "amount", "EUR", "Betrag", "Betrag in EUR")),
            ("source_account", ("source_account", "account", "Quellkonto", "Konto")),
            ("target_account", ("target_account", "Zielkonto")),
            (
                "source_date",
                (
                    "source_date",
                    "payment_date",
                    "value_date",
                    "date",
                    "Datum",
                    "Wertstellung",
                    "Wertstellungsdatum",
                ),
            ),
            ("target_date", ("target_date", "Ziel-Datum", "Zielwertstellung")),
            ("reference", ("reference", "Referenz")),
        ],
    )

    return {
        "type": row_type,
        "invalid_type": invalid_type,
        "raw_type": raw_type,
        "alias_conflicts": alias_conflicts,
        "date": payment_date,
        "payment_date": payment_date,
        "invoice_date": invoice_date,
        "source_date": source_date,
        "target_date": target_date,
        "party": get_row_value(
            row,
            "party",
            "vendor",
            "source",
            "counterparty",
            "Lieferant",
            "Quelle",
            "Partei",
        ),
        "category": normalize_category_name(category_value),
        "amount_eur": amount,
        "amount_raw": amount_value,
        "account": get_row_value(row, "account", "Konto"),
        "source_account": get_row_value(row, "source_account", "account", "Quellkonto", "Konto"),
        "target_account": get_row_value(row, "target_account", "Zielkonto"),
        "reference": get_row_value(row, "reference", "Referenz"),
        "transfer_id_raw": get_row_value(row, "transfer_id"),
        "uuid_raw": get_row_value(row, "uuid"),
        "fee_expense_id_raw": get_row_value(row, "fee_expense_id"),
        "fee_expense_uuid_raw": get_row_value(row, "fee_expense_uuid"),
        "status_raw": get_row_value(row, "status"),
        "ledger_account": get_row_value(
            row,
            "ledger_account",
            "ledger",
            "Buchungskonto",
            "konto",
        ),
        "foreign_amount": get_row_value(
            row, "foreign_amount", "foreign", "Fremdwährung", "Fremdwaehrung"
        ),
        "receipt_name": get_row_value(row, "receipt_name", "receipt", "Belegname", "Beleg"),
        "invoice_number": get_row_value(row, "invoice_number", "Rechnungsnummer"),
        "notes": get_row_value(row, "notes", "Bemerkung", "Notiz"),
        "rc_type": rc_type,
        "rc_raw": rc_value,
        "rc_jurisdiction_raw": rc_jurisdiction_value,
        "private_paid": parse_bool(get_row_value(row, "private_paid", "Privat bezahlt")),
        "is_private_received_raw": get_row_value(row, "is_private_received"),
        "private_classification_raw": get_row_value(row, "private_classification"),
        "vat_input": parse_amount(get_row_value(row, "vat_input", "Vorsteuer", "USt-VA")),
        "entertainment_tip_eur": parse_amount(entertainment_tip_raw),
        "entertainment_tip_raw": entertainment_tip_raw,
        "entertainment_vat_status": (
            str(entertainment_vat_status_raw).strip() or None
            if entertainment_vat_status_raw is not None
            else None
        ),
        "trip_distance_km": parse_amount(trip_distance_raw),
        "trip_distance_raw": trip_distance_raw,
        "trip_rate_per_km": parse_amount(trip_rate_raw),
        "trip_rate_raw": trip_rate_raw,
        "trip_vehicle_type": (
            str(trip_vehicle_type_raw).strip().lower() or None
            if trip_vehicle_type_raw is not None
            else None
        ),
        "trip_route": str(trip_route_raw).strip() or None if trip_route_raw is not None else None,
        "trip_purpose": (
            str(trip_purpose_raw).strip() or None if trip_purpose_raw is not None else None
        ),
        "commute_distance_km": parse_amount(commute_distance_raw),
        "commute_distance_raw": commute_distance_raw,
        "commute_days": parse_amount(commute_days_raw),
        "commute_days_raw": commute_days_raw,
        "commute_rate_per_km": parse_amount(commute_rate_raw),
        "commute_rate_raw": commute_rate_raw,
        "commute_mode": (
            str(commute_mode_raw).strip().lower() or None if commute_mode_raw is not None else None
        ),
        "commute_route": (
            str(commute_route_raw).strip() or None if commute_route_raw is not None else None
        ),
        "vat_output": parse_amount(get_row_value(row, "vat_output", "Umsatzsteuer")),
        "vat_rate": parse_vat_rate(vat_rate_raw),
        "vat_rate_raw": vat_rate_raw,
        "vat_code": str(vat_code).strip() if vat_code is not None else None,
        "tax_free": parse_bool(get_row_value(row, "tax_free", "tax-free", "Steuerfrei")),
        "raw_data": row,
    }


def import_decision_fields(row: dict, fmt: str) -> tuple[str | None, list[str] | None]:
    reserved = {
        "decision",
        "decision_file",
        "decision_updated",
        "decision_id",
        "status_reasons",
        "sources",
        "observations",
        "uncertainties",
        "decision_status",
        "decision_status_reasons",
        "decision_data",
        "_context",
        "rules",
        "rule",
    }
    if fmt == "csv":
        reserved.add("assumptions")
    unsupported = reserved.intersection(row)
    if fmt == "jsonl":
        unsupported.update(
            key
            for key, value in row.items()
            if key != "assumptions" and isinstance(value, (dict, list))
        )
    if unsupported:
        raise ValidationError("Unzulässige Nachweisfelder: " + ", ".join(sorted(unsupported)))
    reasoning = row.get("reasoning")
    if fmt == "csv" and isinstance(reasoning, str) and not reasoning.strip():
        reasoning = None
    if fmt == "jsonl" and any(
        key in row and row[key] is None for key in ("reasoning", "assumptions")
    ):
        raise ValidationError("Gelieferte Nachweisfelder dürfen nicht null sein.")
    return validate_decision(reasoning, row.get("assumptions"))


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Doppelter JSON-Schlüssel: {key}")
        result[key] = value
    return result


def _finite_float(raw):
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError(f"Nicht endliche JSON-Zahl: {raw}")
    return value


def _read_rows(stream, fmt):
    if fmt == "csv":
        return list(csv.DictReader(stream))
    rows = []
    for idx, line in enumerate(stream, 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(
                line,
                object_pairs_hook=_json_object,
                parse_float=_finite_float,
                parse_constant=_finite_float,
            )
            if not isinstance(obj, dict):
                raise ValueError("JSON-Zeile muss ein Objekt enthalten.")
        except ValueError as exc:
            raise ValueError(f"Zeile {idx}: {exc}") from exc
        rows.append(obj)
    return rows


def iter_import_rows(path: str, fmt: str) -> list[dict]:
    """Lädt Importdaten aus Datei oder stdin."""
    if path == "-":
        return _read_rows(sys.stdin, fmt)
    encoding = "utf-8-sig" if fmt == "csv" else "utf-8"
    with open(path, encoding=encoding) as stream:
        return _read_rows(stream, fmt)
