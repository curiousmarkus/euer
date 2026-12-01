"""Entfernungspauschale (Wohnung – erste Betriebsstätte) gemäß § 4 Abs. 5 Nr. 6 EStG."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from .errors import ValidationError
from .utils import clean_optional_text, parse_finite_decimal

CENT = Decimal("0.01")
COMMUTE_ANNUAL_CAP_OTHER_EUR = Decimal("4500.00")
COMMUTE_ANNUAL_DAYS_WARN = 250
COMMUTE_ANNUAL_DAYS_MAX = 366
VALID_COMMUTE_MODES = {"private_car", "other"}

# Versionierte Satz-Tabelle je Veranlagungsjahr (ab 2026: einheitlich 0,38 EUR/km ab 1. km).
COMMUTE_RATES_BY_YEAR: dict[int, Decimal] = {
    2026: Decimal("0.38"),
}


@dataclass(frozen=True)
class CommuteYearSummary:
    private_car_total: Decimal
    other_raw_total: Decimal
    other_deductible_total: Decimal
    other_non_deductible_total: Decimal
    deductible_total: Decimal
    other_capped: bool


@dataclass(frozen=True)
class ResolvedCommuteFields:
    amount_eur: float
    distance_km: int
    days: int
    rate_per_km: float
    mode: str
    route: str | None


def normalize_commute_mode(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().lower().replace("-", "_")
    return normalized or None


def _parse_positive_int(value: int | float | None, name: str, code: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValidationError(
            f"{name} muss eine positive ganze Zahl sein.",
            code=code,
            details={name: value},
        )
    if isinstance(value, float):
        if not value.is_integer():
            raise ValidationError(
                f"{name} muss eine ganze Zahl sein (ggf. auf volle Kilometer abrunden).",
                code=code,
                details={name: value},
            )
        value = int(value)
    if not isinstance(value, int) or value <= 0:
        raise ValidationError(
            f"{name} muss eine positive ganze Zahl sein.",
            code=code,
            details={name: value},
        )
    return value


def has_complete_commute_record(
    *,
    payment_date: str | None,
    distance_km: int | None,
    days: int | None,
    rate_per_km: float | None,
    mode: str | None,
    route: str | None,
) -> bool:
    """Prüft, ob alle Pflichtangaben einer Entfernungspauschalen-Buchung vorliegen."""
    return bool(
        payment_date
        and distance_km is not None
        and distance_km > 0
        and days is not None
        and days > 0
        and rate_per_km is not None
        and rate_per_km > 0
        and mode in VALID_COMMUTE_MODES
        and clean_optional_text(route)
    )


def resolve_commute_fields(
    *,
    payment_date: str | None,
    amount_eur: float | None,
    distance_km: int | float | None,
    days: int | float | None,
    mode: str | None,
    route: str | None,
    rate_per_km: float | None = None,
) -> ResolvedCommuteFields:
    """Validiert Eingaben für die Entfernungspauschale und berechnet den Periodenbetrag."""
    if not payment_date or len(payment_date) < 4 or not payment_date[:4].isdigit():
        raise ValidationError(
            "Entfernungspauschale erfordert ein gültiges Wertstellungsdatum (--date / --payment-date).",
            code="commute_requires_payment_date",
        )
    year = int(payment_date[:4])
    if year not in COMMUTE_RATES_BY_YEAR:
        supported = ", ".join(str(y) for y in sorted(COMMUTE_RATES_BY_YEAR))
        raise ValidationError(
            f"Entfernungspauschale wird für das Jahr {year} nicht unterstützt "
            f"(aktuell unterstützt: {supported}).",
            code="commute_unsupported_year",
            details={"year": year, "supported_years": sorted(COMMUTE_RATES_BY_YEAR)},
        )
    expected_rate = COMMUTE_RATES_BY_YEAR[year]

    if rate_per_km is not None:
        provided_rate = parse_finite_decimal(
            rate_per_km,
            label="Kilometersatz",
            code="commute_rate_mismatch",
            detail_key="commute_rate_per_km",
        )
        if provided_rate is None or provided_rate != expected_rate:
            raise ValidationError(
                f"Entfernungspauschale für {year} beträgt fest {float(expected_rate):.2f} EUR/km.",
                code="commute_rate_mismatch",
                details={"expected_rate": float(expected_rate), "provided_rate": rate_per_km},
            )

    resolved_km = _parse_positive_int(
        distance_km, "Einfache Entfernung (km)", "invalid_commute_distance"
    )
    if resolved_km is None:
        raise ValidationError(
            "Einfache Entfernung (--km) in ganzen Kilometern ist erforderlich.",
            code="commute_km_required",
        )

    resolved_days = _parse_positive_int(days, "Arbeitstage (--days)", "invalid_commute_days")
    if resolved_days is None or resolved_days > 366:
        raise ValidationError(
            "Arbeitstage (--days) müssen zwischen 1 und 366 liegen.",
            code="invalid_commute_days",
            details={"commute_days": days},
        )

    resolved_mode = normalize_commute_mode(mode)
    if resolved_mode not in VALID_COMMUTE_MODES:
        raise ValidationError(
            "Ungültiger Modus für Entfernungspauschale. Erlaubt sind: private-car, other.",
            code="invalid_commute_mode",
            details={"commute_mode": mode},
        )

    resolved_route = clean_optional_text(route)

    expected_amount = -(Decimal(resolved_km) * expected_rate * Decimal(resolved_days)).quantize(
        CENT, rounding=ROUND_HALF_UP
    )
    provided_amount = parse_finite_decimal(
        amount_eur,
        label="Betrag",
        code="invalid_commute_amount",
        detail_key="amount_eur",
    )
    if provided_amount is not None:
        if provided_amount.quantize(CENT, rounding=ROUND_HALF_UP) != provided_amount:
            raise ValidationError(
                "Betrag darf höchstens zwei Nachkommastellen haben.",
                code="invalid_commute_cents",
                details={"amount_eur": amount_eur},
            )
        if provided_amount >= 0:
            raise ValidationError(
                "Entfernungspauschale benötigt einen negativen Betrag.",
                code="invalid_commute_sign",
                details={"amount_eur": amount_eur},
            )
        if provided_amount != expected_amount:
            raise ValidationError(
                f"Betrag ({float(provided_amount):.2f} EUR) weicht von {resolved_km} km × "
                f"{resolved_days} Tagen × {float(expected_rate):.2f} EUR/km "
                f"({float(expected_amount):.2f} EUR) ab.",
                code="commute_amount_mismatch",
                details={
                    "provided_amount": float(provided_amount),
                    "expected_amount": float(expected_amount),
                },
            )

    return ResolvedCommuteFields(
        amount_eur=float(expected_amount),
        distance_km=resolved_km,
        days=resolved_days,
        rate_per_km=float(expected_rate),
        mode=resolved_mode,
        route=resolved_route,
    )


def get_commute_other_year_total(
    conn: sqlite3.Connection,
    *,
    year: int,
    exclude_id: int | None = None,
) -> Decimal:
    """Summiert die im Kalenderjahr gebuchten ungedeckelten `other`-Entfernungspauschalen."""
    query = """
        SELECT COALESCE(SUM(ABS(e.amount_eur)), 0) AS total
        FROM expenses e
        JOIN categories c ON e.category_id = c.id
        WHERE c.eur_key = 'commute_allowance'
          AND e.commute_mode = 'other'
          AND e.payment_date IS NOT NULL
          AND e.deleted_at IS NULL
          AND strftime('%Y', e.payment_date) = ?
    """
    params: list[object] = [str(year)]
    if exclude_id is not None:
        query += " AND e.id != ?"
        params.append(exclude_id)
    row = conn.execute(query, params).fetchone()
    return Decimal(str(row["total"] or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def get_commute_year_days(
    conn: sqlite3.Connection,
    *,
    year: int,
    exclude_id: int | None = None,
) -> int:
    """Summiert die im Kalenderjahr gebuchten Arbeitstage aller Entfernungspauschalen."""
    query = """
        SELECT COALESCE(SUM(e.commute_days), 0) AS total_days
        FROM expenses e
        JOIN categories c ON e.category_id = c.id
        WHERE c.eur_key = 'commute_allowance'
          AND e.commute_days IS NOT NULL
          AND e.payment_date IS NOT NULL
          AND e.deleted_at IS NULL
          AND strftime('%Y', e.payment_date) = ?
    """
    params: list[object] = [str(year)]
    if exclude_id is not None:
        query += " AND e.id != ?"
        params.append(exclude_id)
    row = conn.execute(query, params).fetchone()
    return int(row["total_days"] or 0)


def summarize_commute_year(conn: sqlite3.Connection, *, year: int) -> CommuteYearSummary:
    """Ermittelt abziehbare und ggf. durch den 4.500-EUR-Deckel gekappte Entfernungspauschalen."""
    rows = conn.execute(
        """
        SELECT e.commute_mode, e.amount_eur
        FROM expenses e
        JOIN categories c ON e.category_id = c.id
        WHERE c.eur_key = 'commute_allowance'
          AND e.payment_date IS NOT NULL
          AND e.deleted_at IS NULL
          AND strftime('%Y', e.payment_date) = ?
        """,
        (str(year),),
    ).fetchall()

    private_car_total = Decimal("0.00")
    other_raw_total = Decimal("0.00")
    for row in rows:
        amount = abs(Decimal(str(row["amount_eur"] or 0))).quantize(CENT, rounding=ROUND_HALF_UP)
        if row["commute_mode"] == "other":
            other_raw_total += amount
        else:
            private_car_total += amount

    other_deductible = min(other_raw_total, COMMUTE_ANNUAL_CAP_OTHER_EUR)
    other_non_deductible = (other_raw_total - other_deductible).quantize(
        CENT, rounding=ROUND_HALF_UP
    )
    return CommuteYearSummary(
        private_car_total=private_car_total,
        other_raw_total=other_raw_total,
        other_deductible_total=other_deductible,
        other_non_deductible_total=other_non_deductible,
        deductible_total=(private_car_total + other_deductible).quantize(
            CENT, rounding=ROUND_HALF_UP
        ),
        other_capped=other_non_deductible > Decimal("0.00"),
    )
