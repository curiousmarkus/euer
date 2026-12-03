"""Gemeinsame Berechnung der EÜR-Zusammenfassung."""

from dataclasses import dataclass
from decimal import Decimal
from sqlite3 import Connection

from .commute import summarize_commute_year
from .entertainment import calculate_entertainment_breakdown
from .eur import (
    EurField,
    get_category_display_name,
    get_category_eur_field,
    get_eur_field,
    is_commute_category,
    is_entertainment_category,
    is_small_business_subset,
)

ZERO = Decimal("0.00")
ENTERTAINMENT_CATEGORY = "Bewirtungsaufwendungen"


@dataclass(frozen=True)
class SummaryLine:
    label: str
    amount: Decimal
    field: EurField | None = None
    suffix: str = ""
    form_amount: Decimal | None = None

    @property
    def display_label(self) -> str:
        line = f" (Zeile {self.field.line})" if self.field else ""
        return f"{self.label}{line}{self.suffix}"


@dataclass(frozen=True)
class EntertainmentTotals:
    payment: Decimal
    deductible: Decimal
    non_deductible: Decimal
    provisional_deductible: Decimal
    provisional_non_deductible: Decimal
    provisional_input_vat: Decimal
    open_ids: tuple[int, ...]


@dataclass(frozen=True)
class AnnualSummary:
    expenses: list[SummaryLine]
    income: list[SummaryLine]
    expense_total: Decimal
    income_total: Decimal
    vat_input: float
    vat_output: float
    skipped_expenses: int
    skipped_income: int
    legacy_rc_count: int
    entertainment: EntertainmentTotals | None

    @property
    def result(self) -> Decimal:
        return self.income_total + self.expense_total


def _entertainment_totals(conn: Connection, year: int) -> EntertainmentTotals | None:
    rows = conn.execute(
        """SELECT e.id, e.amount_eur, e.vat_input, e.entertainment_vat_status, e.rc_type
           FROM expenses e
           JOIN categories c ON e.category_id = c.id
           WHERE c.eur_key = 'entertainment'
             AND e.payment_date IS NOT NULL
             AND e.deleted_at IS NULL
             AND strftime('%Y', e.payment_date) = ?
           ORDER BY e.id""",
        (str(year),),
    ).fetchall()
    if not rows:
        return None

    payment = deductible = non_deductible = provisional_deductible = ZERO
    provisional_non_deductible = provisional_input_vat = ZERO
    open_ids = []
    for row in rows:
        breakdown = calculate_entertainment_breakdown(
            amount_eur=row["amount_eur"],
            vat_input=row["vat_input"],
            vat_status=row["entertainment_vat_status"],
            rc_type=row["rc_type"],
        )
        if breakdown.provisional:
            open_ids.append(row["id"])
            if row["rc_type"] == "none":
                provisional_input_vat += Decimal(str(row["vat_input"] or 0)).quantize(ZERO)
            provisional_deductible += breakdown.deductible_eur or ZERO
            provisional_non_deductible += breakdown.non_deductible_eur or ZERO
        else:
            payment += Decimal(str(abs(row["amount_eur"]))).quantize(ZERO)
            deductible += breakdown.deductible_eur or ZERO
            non_deductible += breakdown.non_deductible_eur or ZERO

    return EntertainmentTotals(
        payment,
        deductible,
        non_deductible,
        provisional_deductible,
        provisional_non_deductible,
        provisional_input_vat,
        tuple(open_ids),
    )


def _expense_lines(
    conn: Connection, year: int, entertainment: EntertainmentTotals | None
) -> tuple[list[SummaryLine], Decimal]:
    rows = conn.execute(
        """SELECT c.name, c.eur_key, SUM(e.amount_eur) AS total,
                  SUM(CASE WHEN COALESCE(e.rc_type, 'none') = 'none'
                           THEN COALESCE(e.vat_input, 0) ELSE 0 END) AS vat_input_total
           FROM expenses e
           LEFT JOIN categories c ON e.category_id = c.id
           WHERE e.deleted_at IS NULL AND strftime('%Y', e.payment_date) = ?
           GROUP BY c.id
           ORDER BY c.name""",
        (str(year),),
    ).fetchall()
    commute = summarize_commute_year(conn, year=year)
    lines = []
    total_input_vat = expense_total = ZERO
    for row in rows:
        vat = Decimal(str(row["vat_input_total"] or 0)).quantize(ZERO)
        total_input_vat += vat
        key = row["eur_key"]
        field = get_category_eur_field(year, key)
        label = get_category_display_name(row["name"], key) or "Ohne Kategorie"

        if is_entertainment_category(key) and entertainment is not None:
            if entertainment.deductible:
                lines.append(
                    SummaryLine(
                        ENTERTAINMENT_CATEGORY,
                        -entertainment.deductible,
                        field,
                        " – abziehbar",
                        entertainment.deductible,
                    )
                )
                expense_total -= entertainment.deductible
            if entertainment.non_deductible:
                lines.append(
                    SummaryLine(
                        ENTERTAINMENT_CATEGORY,
                        entertainment.non_deductible,
                        get_eur_field(year, "entertainment_non_deductible"),
                        " – nicht abziehbar",
                        entertainment.non_deductible,
                    )
                )
            if entertainment.provisional_deductible:
                lines.append(
                    SummaryLine(
                        ENTERTAINMENT_CATEGORY,
                        -entertainment.provisional_deductible,
                        field,
                        " – vorläufig abziehbar",
                    )
                )
            if entertainment.provisional_non_deductible:
                lines.append(
                    SummaryLine(
                        "Bewirtung – vorläufig nicht abziehbar",
                        entertainment.provisional_non_deductible,
                    )
                )
            continue

        amount = (
            -commute.deductible_total
            if is_commute_category(key)
            else Decimal(str(row["total"] or 0)) + vat
        )
        lines.append(SummaryLine(label, amount, field, form_amount=-amount))
        expense_total += amount
        if is_commute_category(key) and commute.other_capped:
            raw = commute.private_car_total + commute.other_raw_total
            lines.append(SummaryLine(label, -raw, field, " – erfasst vor Deckelung"))
            lines.append(
                SummaryLine(
                    label,
                    -commute.other_non_deductible_total,
                    field,
                    " – nicht abziehbar (> 4.500 EUR Deckel)",
                )
            )

    provisional_vat = entertainment.provisional_input_vat if entertainment else ZERO
    known_vat = total_input_vat - provisional_vat
    field = get_eur_field(year, "input_vat")
    if known_vat:
        label = field.label if field else "Abziehbare Vorsteuer"
        lines.append(SummaryLine(label, -known_vat, field, form_amount=known_vat))
        expense_total -= known_vat
    if provisional_vat:
        label = field.label if field else "Vorsteuer, Bewirtung – vorläufig"
        lines.append(SummaryLine(label, -provisional_vat, field, " – Prüfung offen"))
    return lines, expense_total


def _income_lines(conn: Connection, year: int) -> tuple[list[SummaryLine], Decimal]:
    rows = conn.execute(
        """SELECT c.name, c.eur_key, SUM(i.amount_eur) AS total
           FROM income i
           LEFT JOIN categories c ON i.category_id = c.id
           WHERE i.deleted_at IS NULL AND strftime('%Y', i.payment_date) = ?
           GROUP BY c.id
           ORDER BY c.name""",
        (str(year),),
    ).fetchall()
    lines = []
    small_business = ZERO
    subset = ZERO
    has_small_business = False
    for row in rows:
        amount = Decimal(str(row["total"] or 0))
        key = row["eur_key"]
        if is_small_business_subset(key):
            subset += amount
        elif key == "small_business_income":
            small_business += amount
            has_small_business = True
        else:
            label = get_category_display_name(row["name"], key) or "Ohne Kategorie"
            lines.append(
                SummaryLine(label, amount, get_category_eur_field(year, key), form_amount=amount)
            )

    if has_small_business or subset:
        amount = small_business + subset
        field = get_eur_field(year, "small_business_income")
        lines.append(
            SummaryLine("Betriebseinnahmen als Kleinunternehmer", amount, field, form_amount=amount)
        )

    total = sum((line.amount for line in lines), ZERO)
    if subset:
        field = get_eur_field(year, "small_business_non_taxable_subset")
        lines.append(
            SummaryLine(
                "davon: Nicht steuerbare Kleinunternehmerumsätze", subset, field, form_amount=subset
            )
        )
    return lines, total


def build_annual_summary(conn: Connection, *, year: int) -> AnnualSummary:
    """Liest die EÜR-Zusammenfassung samt Formularbezug aus einem Datenstand."""
    entertainment = _entertainment_totals(conn, year)
    expenses, expense_total = _expense_lines(conn, year, entertainment)
    income, income_total = _income_lines(conn, year)
    vat_expenses = conn.execute(
        """SELECT SUM(vat_input) AS vat_input, SUM(vat_output) AS vat_output,
                  COUNT(CASE WHEN rc_type = 'unclassified' THEN 1 END) AS legacy_count
           FROM expenses WHERE deleted_at IS NULL AND strftime('%Y', payment_date) = ?""",
        (str(year),),
    ).fetchone()
    vat_income = conn.execute(
        """SELECT SUM(vat_output)
           FROM income WHERE deleted_at IS NULL AND strftime('%Y', payment_date) = ?""",
        (str(year),),
    ).fetchone()[0]
    skipped = [
        conn.execute(
            f"""SELECT COUNT(*) FROM {table}
                WHERE deleted_at IS NULL AND payment_date IS NULL AND strftime('%Y', invoice_date) = ?""",
            (str(year),),
        ).fetchone()[0]
        for table in ("expenses", "income")
    ]
    return AnnualSummary(
        expenses=expenses,
        income=income,
        expense_total=expense_total,
        income_total=income_total,
        vat_input=vat_expenses["vat_input"] or 0.0,
        vat_output=(vat_expenses["vat_output"] or 0.0) + (vat_income or 0.0),
        skipped_expenses=skipped[0],
        skipped_income=skipped[1],
        legacy_rc_count=vat_expenses["legacy_count"],
        entertainment=entertainment,
    )
