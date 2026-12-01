import sys
import uuid as uuid_lib
from pathlib import Path

from ..config import (
    get_audit_user,
    get_default_account,
    get_ledger_accounts,
    get_private_accounts,
    load_config,
)
from ..db import get_db_connection
from ..importers import (
    get_tax_config,
    import_decision_fields,
    iter_import_rows,
    normalize_import_row,
)
from ..services.categories import get_category_by_name
from ..services.duplicates import DuplicateAction
from ..services.errors import ValidationError
from ..services.expenses import create_expense
from ..services.income import check_forwarding_guard, create_income
from ..services.transfer_import import import_transfer_row
from ..utils import parse_bool


def print_import_schema() -> None:
    """Gibt Schema, Beispiele und Alias-Keys für den Import aus."""
    print("Import-Schema (CSV/JSONL)")
    print()
    print("Pflichtfelder (Ausgaben / Einnahmen):")
    print("  - type: expense|income|transfer (oder aus Vorzeichen von amount_eur abgeleitet)")
    print("  - payment_date oder invoice_date: YYYY-MM-DD (mindestens eins)")
    print("  - party: Lieferant/Quelle")
    print("  - amount_eur: Betrag in EUR (Ausgaben negativ, Einnahmen positiv)")
    print()
    print("Pflichtfelder (Umbuchungen / type=transfer):")
    print("  - type: transfer|umbuchung")
    print("  - source_account: Geschäftliches Quellkonto (Alias: account, Quellkonto, Konto)")
    print("  - target_account: Geschäftliches Zielkonto (Alias: Zielkonto)")
    print("  - source_date oder target_date: YYYY-MM-DD (mindestens eins)")
    print("  - amount_eur: Positiver Betrag in EUR (> 0)")
    print("  - Optional: reference, transfer_id, uuid, fee_expense_id, fee_expense_uuid, notes")
    print()
    print("Optionale Felder (Ausgaben / Einnahmen):")
    print(
        "  category, account, ledger_account, foreign_amount, receipt_name, invoice_number, notes, rc, "
        "private_paid, is_private_received, private_classification, "
        "vat_input, vat_output, vat_rate, vat_code, tax_free"
        ", entertainment_tip_eur, entertainment_vat_status, "
        "trip_distance_km, trip_rate_per_km, trip_vehicle_type, trip_route, trip_purpose, "
        "commute_distance_km, commute_days, commute_rate_per_km, commute_mode, commute_route, "
        "reasoning, assumptions (nur JSONL)"
    )
    print()
    print("Minimaler JSONL-Datensatz (Ausgabe):")
    print(
        '  {"type":"expense","date":"2025-03-19","party":"1und1",'
        '"category":"Telekommunikation","amount_eur":-39.99}'
    )
    print("Minimaler JSONL-Datensatz (Einnahme):")
    print(
        '  {"type":"income","date":"2025-03-19","party":"Kunde GmbH",'
        '"category":"Umsatzsteuerpflichtige Betriebseinnahmen","amount_eur":2500.00}'
    )
    print("Minimaler JSONL-Datensatz (Umbuchung):")
    print(
        '  {"type":"transfer","source_account":"stripe","target_account":"giro",'
        '"source_date":"2026-01-12","amount_eur":480.00,"reference":"po_123"}'
    )
    print()
    print("Alias-Keys (werden akzeptiert):")
    print("  party: party, vendor, source, counterparty, Lieferant, Quelle, Partei")
    print("  category: category, category_name, Kategorie")
    print("  amount_eur: amount_eur, amount, EUR, Betrag, Betrag in EUR")
    print("  receipt_name: receipt_name, receipt, Belegname, Beleg")
    print("  invoice_number: invoice_number, Rechnungsnummer")
    print("  rc: rc, rc_type, is_rc, RC")
    print("  rc_jurisdiction (Legacy): rc_jurisdiction, rc-jurisdiction, RC-Jurisdiktion")
    print("  private_paid: private_paid, Privat bezahlt")
    print("  vat_input: vat_input, Vorsteuer, USt-VA")
    print("  entertainment_tip_eur: entertainment_tip_eur, tip, Trinkgeld")
    print("  entertainment_vat_status: entertainment_vat_status, Bewirtung Vorsteuerstatus")
    print("  trip_distance_km: trip_distance_km, km, Kilometer")
    print("  trip_rate_per_km: trip_rate_per_km, trip_rate, Kilometersatz")
    print("  trip_vehicle_type: trip_vehicle_type, vehicle_type, Fahrzeugtyp")
    print("  trip_route: trip_route, route, Strecke")
    print("  trip_purpose: trip_purpose, purpose, Anlass")
    print("  commute_distance_km: commute_distance_km, Entfernung (km)")
    print("  commute_days: commute_days, days, Arbeitstage")
    print("  commute_rate_per_km: commute_rate_per_km, commute_rate, Entfernungspauschale Satz")
    print("  commute_mode: commute_mode, mode, Fortbewegungsart")
    print("  commute_route: commute_route, Pendelstrecke")
    print("  vat_output: vat_output, Umsatzsteuer")
    print("  vat_rate: vat_rate, vat-rate, Steuersatz")
    print("  vat_code: vat_code, vat-code, Steuerklasse")
    print("  tax_free: tax_free, tax-free, Steuerfrei")
    print("  notes: notes, Bemerkung, Notiz")
    print("  account: account, Konto")
    print("  source_account: source_account, account, Quellkonto, Konto")
    print("  target_account: target_account, Zielkonto")
    print("  ledger_account: ledger_account, Buchungskonto, konto")
    print("  foreign_amount: foreign_amount, foreign, Fremdwährung")
    print("  payment_date: payment_date, date, Datum, Wertstellung")
    print("  source_date: source_date, payment_date, date, Datum, Wertstellung")
    print("  target_date: target_date, Ziel-Datum, Zielwertstellung")
    print("  invoice_date: invoice_date, Rechnungsdatum")
    print("  reference: reference, Referenz")
    print()
    print("Hinweis:")
    print("  - CSV-Exporte von 'euer export' können direkt re-importiert werden.")
    print("  - Kategorien mit '(NN)' oder '(Zeile NN)' werden automatisch bereinigt.")
    print("  - private_paid=true|1|yes|X markiert manuell als Sacheinlage.")
    print("  - rc akzeptiert leer, eu oder third-country.")
    print("  - Legacy rc=true|X erfordert rc_jurisdiction=eu|third-country.")
    print("  - vat_rate akzeptiert 19, 7, 0 sowie Werte mit %-Zeichen.")
    print("  - Unbekannte Kategorien werden als fehlend behandelt.")
    print("  - Unvollständige Felder (category/receipt/vat/account) werden später per")
    print("    `euer incomplete list` angezeigt.")


def _parse_optional_positive_int(raw: object) -> int | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    value = int(text)
    if value <= 0:
        raise ValueError("muss positiv sein")
    return value


def _parse_private_income_expectations(
    raw_flag: object, raw_cls: object
) -> tuple[bool | None, str | None, str | None]:
    """Parst optionale private Einnahmen-Klassifikationsspalten aus dem Import."""
    expected_flag: bool | None = None
    expected_cls: str | None = None

    if raw_flag is not None and str(raw_flag).strip() != "":
        text = str(raw_flag).strip().lower()
        if text in {"1", "true", "yes", "ja", "x"}:
            expected_flag = True
        elif text in {"0", "false", "no", "nein"}:
            expected_flag = False
        else:
            return None, None, "invalid_is_private_received"

    if raw_cls is not None and str(raw_cls).strip() != "":
        cls_text = str(raw_cls).strip().lower()
        if cls_text not in {"none", "auto"}:
            return None, None, "invalid_private_classification"
        expected_cls = cls_text

    if expected_flag is not None and expected_cls is not None:
        if expected_flag and expected_cls != "auto":
            return None, None, "invalid_private_classification_pair"
        if not expected_flag and expected_cls != "none":
            return None, None, "invalid_private_classification_pair"
    elif expected_flag is not None:
        expected_cls = "auto" if expected_flag else "none"
    elif expected_cls is not None:
        expected_flag = expected_cls == "auto"

    return expected_flag, expected_cls, None


def cmd_import(args):
    """Bulk-Import von Transaktionen."""
    if args.schema:
        print_import_schema()
        return

    if not args.file or not args.format:
        print(
            "Fehler: --file und --format sind erforderlich (oder --schema).",
            file=sys.stderr,
        )
        sys.exit(1)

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
        conn.close()
        print(f"Fehler: {exc.message}", file=sys.stderr)
        sys.exit(1)

    try:
        rows = iter_import_rows(args.file, args.format)
    except (OSError, ValueError) as exc:
        conn.close()
        print(f"Fehler: Importdatei konnte nicht gelesen werden: {exc}", file=sys.stderr)
        sys.exit(1)

    total = 0
    inserted_expenses = 0
    inserted_income = 0
    inserted_transfers = 0
    updated_transfers = 0
    duplicates = 0

    normalized_rows: list[dict] = []
    errors: list[tuple[int, list[str]]] = []

    for idx, row in enumerate(rows, start=1):
        total += 1
        try:
            reasoning, assumptions = import_decision_fields(row, args.format)
        except ValidationError as exc:
            errors.append((idx, [exc.message]))
            continue
        normalized = normalize_import_row(row)
        normalized["reasoning"] = reasoning
        normalized["assumptions"] = assumptions
        missing_fields = list(normalized.get("alias_conflicts") or [])
        if normalized.get("invalid_type"):
            missing_fields.append("invalid_type")
        elif not normalized["type"]:
            missing_fields.append("type")

        row_type = normalized["type"]
        if row_type == "transfer":
            if not normalized["source_account"]:
                missing_fields.append("source_account")
            if not normalized["target_account"]:
                missing_fields.append("target_account")
            if not normalized["source_date"] and not normalized["target_date"]:
                missing_fields.append("source_date|target_date")
            if normalized["amount_eur"] is None:
                missing_fields.append("amount_eur")

            # Transfers dürfen keine EÜR-/USt-Felder tragen
            forbidden_checks = [
                ("vat_rate", normalized["vat_rate_raw"] is not None),
                ("vat_input", normalized["vat_input"] is not None),
                ("vat_output", normalized["vat_output"] is not None),
                ("vat_code", normalized["vat_code"] is not None),
                ("tax_free", bool(normalized["tax_free"])),
                (
                    "rc",
                    normalized["rc_raw"] is not None
                    or normalized["rc_jurisdiction_raw"] is not None,
                ),
                ("private_paid", bool(normalized["private_paid"])),
                ("entertainment_tip_eur", normalized["entertainment_tip_raw"] is not None),
                ("entertainment_vat_status", normalized["entertainment_vat_status"] is not None),
                ("trip_distance_km", normalized["trip_distance_raw"] is not None),
                ("trip_rate_per_km", normalized["trip_rate_raw"] is not None),
                ("trip_vehicle_type", normalized["trip_vehicle_type"] is not None),
                ("trip_route", normalized["trip_route"] is not None),
                ("trip_purpose", normalized["trip_purpose"] is not None),
                ("commute_distance_km", normalized["commute_distance_raw"] is not None),
                ("commute_days", normalized["commute_days_raw"] is not None),
                ("commute_rate_per_km", normalized["commute_rate_raw"] is not None),
                ("commute_mode", normalized["commute_mode"] is not None),
                ("commute_route", normalized["commute_route"] is not None),
                ("category", normalized["category"] is not None),
                ("party", normalized["party"] is not None),
                ("invoice_date", normalized["invoice_date"] is not None),
                ("invoice_number", normalized["invoice_number"] is not None),
                ("receipt_name", normalized["receipt_name"] is not None),
                ("ledger_account", normalized["ledger_account"] is not None),
                ("is_private_received", normalized["is_private_received_raw"] is not None),
                ("private_classification", normalized["private_classification_raw"] is not None),
            ]
            for field_label, present in forbidden_checks:
                if present:
                    missing_fields.append(f"forbidden_for_transfer:{field_label}")

            parsed_transfer_id = None
            if normalized["transfer_id_raw"] is not None:
                try:
                    parsed_transfer_id = _parse_optional_positive_int(normalized["transfer_id_raw"])
                except ValueError:
                    missing_fields.append("invalid_transfer_id")
            normalized["_parsed_transfer_id"] = parsed_transfer_id

            parsed_fee_id = None
            if normalized["fee_expense_id_raw"] is not None:
                try:
                    parsed_fee_id = _parse_optional_positive_int(normalized["fee_expense_id_raw"])
                except ValueError:
                    missing_fields.append("invalid_fee_expense_id")
            normalized["_parsed_fee_expense_id"] = parsed_fee_id

            if normalized["uuid_raw"] is not None:
                try:
                    uuid_lib.UUID(str(normalized["uuid_raw"]).strip())
                except ValueError:
                    missing_fields.append("invalid_uuid")

            if missing_fields:
                errors.append((idx, missing_fields))
            normalized_rows.append(normalized)
            continue

        has_trip_calc = normalized["trip_distance_km"] is not None
        has_commute_calc = (
            normalized["commute_distance_km"] is not None
            and normalized["commute_days"] is not None
            and normalized["commute_mode"] is not None
        )
        if not normalized["payment_date"] and not normalized["invoice_date"]:
            missing_fields.append("payment_date|invoice_date")
        if normalized["amount_eur"] is None and not (
            row_type == "expense" and (has_trip_calc or has_commute_calc)
        ):
            missing_fields.append("amount_eur")
        if not normalized["party"] and not (
            row_type == "expense"
            and (normalized["trip_route"] is not None or normalized["commute_route"] is not None)
        ):
            missing_fields.append("party")
        if normalized["vat_rate_raw"] is not None and normalized["vat_rate"] is None:
            missing_fields.append("invalid_vat_rate")
        if (
            normalized["entertainment_tip_raw"] is not None
            and normalized["entertainment_tip_eur"] is None
        ):
            missing_fields.append("invalid_entertainment_tip")
        if normalized["trip_distance_raw"] is not None and normalized["trip_distance_km"] is None:
            missing_fields.append("invalid_trip_distance_km")
        if normalized["trip_rate_raw"] is not None and normalized["trip_rate_per_km"] is None:
            missing_fields.append("invalid_trip_rate_per_km")
        if (
            normalized["commute_distance_raw"] is not None
            and normalized["commute_distance_km"] is None
        ):
            missing_fields.append("invalid_commute_distance_km")
        if normalized["commute_days_raw"] is not None and normalized["commute_days"] is None:
            missing_fields.append("invalid_commute_days")
        if normalized["commute_rate_raw"] is not None and normalized["commute_rate_per_km"] is None:
            missing_fields.append("invalid_commute_rate_per_km")

        rc_type = normalized["rc_type"]
        rc_raw = normalized["rc_raw"]
        rc_jurisdiction_raw = normalized["rc_jurisdiction_raw"]
        if row_type == "expense":
            if rc_type is None:
                missing_fields.append("invalid_rc_type")
            if parse_bool(rc_raw) and rc_type == "none":
                if rc_jurisdiction_raw is None:
                    missing_fields.append("rc_type")
                else:
                    missing_fields.append("invalid_rc_type")
            if rc_type == "unclassified":
                missing_fields.append("unclassified_rc_type_not_allowed")
            if (
                normalized["is_private_received_raw"] is not None
                or normalized["private_classification_raw"] is not None
            ):
                missing_fields.append("private_received_only_for_income")
        elif row_type == "income":
            if rc_raw is not None or rc_jurisdiction_raw is not None:
                missing_fields.append("rc_type_without_expense")
            if any(
                normalized[key] is not None
                for key in (
                    "trip_distance_raw",
                    "trip_rate_raw",
                    "trip_vehicle_type",
                    "trip_route",
                    "trip_purpose",
                    "commute_distance_raw",
                    "commute_days_raw",
                    "commute_rate_raw",
                    "commute_mode",
                    "commute_route",
                )
            ):
                missing_fields.append("vehicle_or_commute_fields_only_for_expense")

        expected_priv_flag = None
        expected_priv_cls = None
        if row_type == "income":
            expected_priv_flag, expected_priv_cls, priv_err = _parse_private_income_expectations(
                normalized["is_private_received_raw"],
                normalized["private_classification_raw"],
            )
            if priv_err:
                missing_fields.append(priv_err)
        normalized["_expected_is_private_received"] = expected_priv_flag
        normalized["_expected_private_classification"] = expected_priv_cls

        if missing_fields:
            errors.append((idx, missing_fields))
        else:
            resolved_category_name = normalized["category"]
            if resolved_category_name:
                category = get_category_by_name(
                    conn,
                    str(resolved_category_name),
                    row_type,
                )
                if category:
                    resolved_category_name = category.name
                else:
                    resolved_category_name = None
            normalized["_resolved_category_name"] = resolved_category_name
        normalized_rows.append(normalized)

    if errors:
        print(
            "Fehler: Import abgebrochen. Pflichtfelder fehlen oder Werte sind ungültig:",
            file=sys.stderr,
        )
        for row_idx, fields in errors:
            fields_str = ", ".join(fields)
            print(f"  Zeile {row_idx}: {fields_str}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    new_business_income = []
    private_paid_income_count = 0
    allow_duplicate_import = getattr(args, "allow_duplicate", False)
    conn.execute("BEGIN IMMEDIATE")
    max_expense_id = conn.execute("SELECT COALESCE(MAX(id), 0) FROM expenses").fetchone()[0]
    max_income_id = conn.execute("SELECT COALESCE(MAX(id), 0) FROM income").fetchone()[0]
    consumed_pre_existing_expense_ids: set[int] = set()
    consumed_pre_existing_income_ids: set[int] = set()
    duplicate_cache: dict[tuple, list[int]] = {}
    warnings: list[str] = []

    try:
        for row_idx, normalized in enumerate(normalized_rows, start=1):
            row_type = normalized["type"]
            if row_type == "transfer":
                outcome = import_transfer_row(
                    conn,
                    normalized,
                    private_accounts=private_accounts,
                    audit_user=audit_user,
                )
                if outcome == "duplicate":
                    duplicates += 1
                elif outcome == "updated":
                    updated_transfers += 1
                else:
                    inserted_transfers += 1
                continue

            payment_date = normalized["payment_date"]
            invoice_date = normalized["invoice_date"]
            party = normalized["party"]
            category_name = normalized["_resolved_category_name"]
            amount = normalized["amount_eur"]
            account = normalized["account"]
            ledger_account = normalized["ledger_account"]
            foreign_amount = normalized["foreign_amount"]
            receipt_name = normalized["receipt_name"]
            invoice_number = normalized["invoice_number"]
            notes = normalized["notes"]
            rc_type = normalized["rc_type"]
            private_paid = normalized["private_paid"]
            vat_input = normalized["vat_input"]
            vat_output = normalized["vat_output"]
            vat_rate = normalized["vat_rate"]
            vat_code = normalized["vat_code"]
            tax_free = normalized["tax_free"]
            entertainment_tip_eur = normalized["entertainment_tip_eur"]
            entertainment_vat_status = normalized["entertainment_vat_status"]

            if row_type == "expense":
                created = create_expense(
                    conn,
                    payment_date=str(payment_date) if payment_date is not None else None,
                    invoice_date=str(invoice_date) if invoice_date is not None else None,
                    vendor=str(party) if party is not None else None,
                    category_name=str(category_name) if category_name is not None else None,
                    amount_eur=float(amount) if amount is not None else None,
                    reasoning=normalized["reasoning"],
                    assumptions=normalized["assumptions"],
                    account=str(account) if account is not None else None,
                    default_account=default_account,
                    ledger_account_key=(
                        str(ledger_account) if ledger_account is not None else None
                    ),
                    ledger_accounts=ledger_accounts,
                    foreign_amount=str(foreign_amount) if foreign_amount is not None else None,
                    receipt_name=str(receipt_name) if receipt_name is not None else None,
                    invoice_number=str(invoice_number) if invoice_number is not None else None,
                    notes=str(notes) if notes is not None else None,
                    rc_type=str(rc_type),
                    vat_input=vat_input,
                    vat_output=vat_output,
                    vat_rate=vat_rate,
                    vat_code=vat_code,
                    entertainment_tip_eur=entertainment_tip_eur,
                    entertainment_vat_status=entertainment_vat_status,
                    allow_historical_entertainment_vat=entertainment_vat_status is not None,
                    trip_distance_km=normalized["trip_distance_km"],
                    trip_rate_per_km=normalized["trip_rate_per_km"],
                    trip_vehicle_type=normalized["trip_vehicle_type"],
                    trip_route=normalized["trip_route"],
                    trip_purpose=normalized["trip_purpose"],
                    commute_distance_km=normalized["commute_distance_km"],
                    commute_days=normalized["commute_days"],
                    commute_rate_per_km=normalized["commute_rate_per_km"],
                    commute_mode=normalized["commute_mode"],
                    commute_route=normalized["commute_route"],
                    private_paid=bool(private_paid),
                    private_accounts=private_accounts,
                    audit_user=audit_user,
                    tax_mode=tax_mode,
                    allow_duplicate=allow_duplicate_import,
                    allow_exact_duplicate=False,
                    on_duplicate=(
                        DuplicateAction.SKIP
                        if not allow_duplicate_import
                        else DuplicateAction.RAISE
                    ),
                    max_id=max_expense_id,
                    consumed_ids=consumed_pre_existing_expense_ids,
                    duplicate_cache=duplicate_cache,
                    warnings_out=warnings,
                    auto_commit=False,
                )
                if created is None:
                    duplicates += 1
                else:
                    inserted_expenses += 1
            else:
                created = create_income(
                    conn,
                    payment_date=str(payment_date) if payment_date is not None else None,
                    invoice_date=str(invoice_date) if invoice_date is not None else None,
                    source=str(party),
                    category_name=str(category_name) if category_name is not None else None,
                    amount_eur=float(amount),
                    reasoning=normalized["reasoning"],
                    assumptions=normalized["assumptions"],
                    account=str(account) if account is not None else None,
                    default_account=default_account,
                    private_accounts=private_accounts,
                    ledger_account_key=(
                        str(ledger_account) if ledger_account is not None else None
                    ),
                    ledger_accounts=ledger_accounts,
                    foreign_amount=str(foreign_amount) if foreign_amount is not None else None,
                    receipt_name=str(receipt_name) if receipt_name is not None else None,
                    invoice_number=str(invoice_number) if invoice_number is not None else None,
                    notes=str(notes) if notes is not None else None,
                    vat_output=vat_output,
                    vat_rate=vat_rate,
                    vat_code=vat_code,
                    tax_free=bool(tax_free),
                    audit_user=audit_user,
                    tax_mode=tax_mode,
                    expected_is_private_received=normalized["_expected_is_private_received"],
                    expected_private_classification=normalized["_expected_private_classification"],
                    allow_duplicate=allow_duplicate_import,
                    allow_exact_duplicate=False,
                    on_duplicate=(
                        DuplicateAction.SKIP
                        if not allow_duplicate_import
                        else DuplicateAction.RAISE
                    ),
                    max_id=max_income_id,
                    consumed_ids=consumed_pre_existing_income_ids,
                    duplicate_cache=duplicate_cache,
                    warnings_out=warnings,
                    auto_commit=False,
                )
                if created is None:
                    duplicates += 1
                else:
                    inserted_income += 1
                    if created.payment_date and created.is_private_received:
                        private_paid_income_count += 1
                    elif created.payment_date and created.account and created.amount_eur > 0:
                        new_business_income.append((row_idx, created))
        # Nur tatsächlich angelegte spätere Privateinnahmen können zusätzliche
        # Kandidaten sein. Vorhandene Dubletten behalten ihre Klassifikation.
        if private_paid_income_count:
            for row_idx, income in new_business_income:
                check_forwarding_guard(
                    conn,
                    amount_eur=income.amount_eur,
                    payment_date=income.payment_date,
                    account=income.account,
                    is_private_received=False,
                    allow_duplicate=allow_duplicate_import,
                    force=False,
                    after_id=income.id,
                    warnings_out=warnings,
                )
    except ValidationError as exc:
        conn.rollback()
        conn.close()
        print(f"Fehler: Import abgebrochen in Zeile {row_idx}: {exc.message}", file=sys.stderr)
        sys.exit(1)

    if args.dry_run:
        conn.rollback()
    else:
        conn.commit()
    conn.close()

    for warning in warnings:
        print(f"Warnung: {warning}", file=sys.stderr)

    print("Import abgeschlossen")
    print(f"  Zeilen gesamt: {total}")
    print(f"  Ausgaben angelegt: {inserted_expenses}")
    print(f"  Einnahmen angelegt: {inserted_income}")
    if private_paid_income_count:
        print(f"  Privat vereinnahmt (abgeleitete Entnahmen): {private_paid_income_count}")
    if inserted_transfers or updated_transfers:
        print(f"  Umbuchungen angelegt: {inserted_transfers}")
        if updated_transfers:
            print(f"  Umbuchungen ergänzt: {updated_transfers}")
    print(f"  Duplikate übersprungen: {duplicates}")
    if args.dry_run:
        print("  Dry-Run: keine Änderungen gespeichert")
