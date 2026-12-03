"""Lesendes Datenmodell des lokalen Jahresprüfberichts."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from sqlite3 import Connection, Row

from ..config import get_ledger_accounts, get_receipt_config, resolve_receipt_path
from .completeness import collect_expense_missing, collect_income_missing
from .eur import get_category_display_name, get_category_eur_line
from .private_transfers import get_private_summary
from .receipts import SUPPORTED_EXTENSIONS
from .summary import AnnualSummary, build_annual_summary
from .vat_report import VatReport, build_vat_report

WARNING_LABELS = {
    "payment_date": "Wertstellung fehlt",
    "invoice_date": "Rechnungsdatum fehlt",
    "category": "Kategorie fehlt",
    "receipt": "Belegzuordnung fehlt",
    "account": "Zahlungskonto fehlt",
    "vat": "USt-Angaben fehlen",
    "rc_type": "Reverse-Charge-Typ prüfen",
    "entertainment_vat_status": "Bewirtung prüfen",
    "trip_distance_km": "Kilometerzahl fehlt",
    "trip_rate_per_km": "Kilometersatz fehlt",
    "trip_route": "Fahrtstrecke fehlt",
    "trip_purpose": "Fahrtanlass fehlt",
    "commute_distance_km": "Entfernung fehlt",
    "commute_days": "Arbeitstage fehlen",
    "commute_mode": "Fortbewegungsart fehlt",
    "commute_route": "Pendelstrecke fehlt",
}


@dataclass(frozen=True)
class ReviewEntry:
    id: int
    kind: str
    day: str
    party: str
    amount: int
    paid: str | None
    private: bool
    category: str = ""
    line: int | None = None
    account: str | None = None
    ledger: str | None = None
    notes: str | None = None
    receipt: str | None = None
    receipt_path: Path | None = None
    invoice: str | None = None
    vat_input: float | None = None
    vat_output: float | None = None
    vat_rate: float | None = None
    vat_code: str | None = None
    rc: str | None = None
    warnings: tuple[str, ...] = ()
    vat_details: tuple[str, ...] = ()


@dataclass
class ReviewMonth:
    income: int = 0
    expense: int = 0
    count: int = 0


@dataclass
class ReviewCategory:
    amount: int = 0
    count: int = 0


@dataclass(frozen=True)
class ReviewReport:
    year: int
    tax_mode: str
    entries: list[ReviewEntry]
    months: list[ReviewMonth]
    categories: dict[str, dict[str, ReviewCategory]]
    summary: AnnualSummary
    private: dict
    vat: VatReport
    vat_periods: dict[str, VatReport]


def _cents(amount: float) -> int:
    return round(Decimal(str(amount)) * 100)


def _receipt_file(
    name: str,
    payment: str | None,
    table: str,
    year: int,
    config: dict,
    root: Path,
) -> Path | None:
    relative = Path(name)
    if relative.is_absolute() or relative.anchor or ".." in relative.parts:
        return None
    found, _ = resolve_receipt_path(name, payment, table, config, fallback_year=year)
    if found is None:
        return None
    path = found.resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None
    return path if path.suffix.lower() in SUPPORTED_EXTENSIONS else None


def _booking_entry(
    row: Row,
    kind: str,
    table: str,
    year: int,
    tax_mode: str,
    config: dict,
    receipt_root: Path | None,
    use_ledger: bool,
    vat_details: tuple[str, ...],
) -> ReviewEntry:
    expense = kind == "expense"
    data_check = collect_expense_missing if expense else collect_income_missing
    warnings = [WARNING_LABELS.get(code, code) for code in data_check(row, tax_mode)]
    if use_ledger and not row["ledger_account"]:
        warnings.append("Buchungskonto fehlt")
    if vat_details:
        warnings.append("UStVA-Hinweis")
    if (expense and row["amount_eur"] > 0) or (not expense and row["amount_eur"] < 0):
        warnings.append("Vorzeichen prüfen")

    receipt = row["receipt_name"]
    receipt_path = None
    if receipt and receipt_root is not None:
        receipt_path = _receipt_file(
            receipt, row["payment_date"], table, year, config, receipt_root
        )
        if receipt_path is None:
            warnings.append("Belegdatei fehlt oder ist nicht auflösbar")

    return ReviewEntry(
        id=row["id"],
        kind=kind,
        day=row["payment_date"] or row["invoice_date"],
        party=row["party"],
        amount=_cents(row["amount_eur"]),
        paid=row["payment_date"],
        private=bool(row["is_private_paid"] if expense else row["is_private_received"]),
        category=get_category_display_name(row["category"], row["eur_key"]) or "Ohne Kategorie",
        line=get_category_eur_line(year, row["eur_key"]),
        account=row["account"],
        ledger=row["ledger_account"],
        notes=row["notes"],
        receipt=receipt,
        receipt_path=receipt_path,
        invoice=row["invoice_date"],
        vat_input=row["vat_input"] if expense else None,
        vat_output=row["vat_output"],
        vat_rate=row["vat_rate"],
        vat_code=row["vat_code"],
        rc=row["rc_type"] if expense else None,
        warnings=tuple(warnings),
        vat_details=vat_details,
    )


def build_review_report(
    conn: Connection, *, year: int, tax_mode: str, config: dict
) -> ReviewReport:
    """Liest Buchungen und Kennzahlen aus dem vom Aufrufer gewählten DB-Snapshot."""
    annual_vat = build_vat_report(conn, year=year, tax_mode=tax_mode)
    diagnostic_lookup = defaultdict(list)
    for diagnostic in annual_vat.warnings:
        diagnostic_lookup[diagnostic.booking_type, diagnostic.booking_id].append(diagnostic.reason)

    use_ledger = bool(get_ledger_accounts(config))
    receipt_config = get_receipt_config(config)
    receipt_root = Path(receipt_config.root).resolve() if receipt_config.root else None
    entries = []
    months = [ReviewMonth() for _ in range(12)]
    categories = {"expense": {}, "income": {}}
    for kind, table, party in (
        ("expense", "expenses", "vendor"),
        ("income", "income", "source"),
    ):
        rows = conn.execute(
            f"""SELECT b.*, b.{party} AS party, c.name AS category, c.eur_key
                FROM {table} AS b LEFT JOIN categories AS c ON c.id = b.category_id
                WHERE b.deleted_at IS NULL
                  AND strftime('%Y', COALESCE(b.payment_date, b.invoice_date)) = ?""",
            (str(year),),
        )
        for row in rows:
            entry = _booking_entry(
                row,
                kind,
                table,
                year,
                tax_mode,
                config,
                receipt_root,
                use_ledger,
                tuple(diagnostic_lookup[kind, row["id"]]),
            )
            entries.append(entry)
            month = months[int(entry.day[5:7]) - 1]
            month.count += 1
            if entry.paid:
                if kind == "expense":
                    month.expense += entry.amount
                else:
                    month.income += entry.amount
                category = categories[kind].setdefault(entry.category, ReviewCategory())
                category.amount += entry.amount
                category.count += 1

    transfers = conn.execute(
        """SELECT id, type, date, description, amount_eur, account, notes
           FROM private_transfers WHERE deleted_at IS NULL AND strftime('%Y', date) = ?""",
        (str(year),),
    )
    for row in transfers:
        sign = 1 if row["type"] == "deposit" else -1
        entries.append(
            ReviewEntry(
                id=row["id"],
                kind=row["type"],
                day=row["date"],
                party=row["description"],
                amount=_cents(row["amount_eur"]) * sign,
                paid=row["date"],
                private=True,
                account=row["account"],
                notes=row["notes"],
            )
        )
        months[int(row["date"][5:7]) - 1].count += 1

    entries.sort(key=lambda entry: (entry.day, entry.id, entry.kind), reverse=True)
    periods = {
        f"m{month}": build_vat_report(conn, year=year, tax_mode=tax_mode, month=month)
        for month in range(1, 13)
    }
    periods.update(
        {
            f"q{quarter}": build_vat_report(conn, year=year, tax_mode=tax_mode, quarter=quarter)
            for quarter in range(1, 5)
        }
    )
    return ReviewReport(
        year=year,
        tax_mode=tax_mode,
        entries=entries,
        months=months,
        categories=categories,
        summary=build_annual_summary(conn, year=year),
        private=get_private_summary(conn, year=year),
        vat=annual_vat,
        vat_periods=periods,
    )
