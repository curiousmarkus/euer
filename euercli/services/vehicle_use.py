"""Fahrtkosten (Nutzungseinlage) für betriebliche Auswärtstätigkeiten mit Privatfahrzeug."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from .errors import ValidationError
from .utils import clean_optional_text, parse_finite_decimal

CENT = Decimal("0.01")
VALID_VEHICLE_TYPES = {"car", "motorcycle", "custom"}
VEHICLE_TYPE_RATES: dict[str, Decimal] = {
    "car": Decimal("0.30"),
    "motorcycle": Decimal("0.20"),
}


@dataclass(frozen=True)
class ResolvedVehicleUseFields:
    amount_eur: float
    distance_km: float | None
    rate_per_km: float | None
    vehicle_type: str | None
    route: str | None
    purpose: str | None


def has_complete_vehicle_use_record(
    *,
    distance_km: float | None,
    rate_per_km: float | None,
    route: str | None,
    purpose: str | None,
) -> bool:
    """Prüft, ob die strukturierten Eigenbeleg-Angaben einer Fahrt vollständig sind."""
    return bool(
        distance_km is not None
        and distance_km > 0
        and rate_per_km is not None
        and rate_per_km > 0
        and clean_optional_text(route)
        and clean_optional_text(purpose)
    )


def collect_vehicle_use_warnings(
    *,
    distance_km: float | None,
    rate_per_km: float | None,
    vehicle_type: str | None,
    route: str | None,
    purpose: str | None,
    warnings_out: list[str] | None,
) -> None:
    """Ergänzt fachliche Hinweise zu individuellen Kilometersätzen und fehlenden Eigenbelegen."""
    if warnings_out is None:
        return
    if vehicle_type == "custom":
        warnings_out.append(
            "Hinweis: Ein individueller Kilometersatz (--vehicle-type custom) erfordert "
            "einen gesonderten Nachweis der tatsächlichen Fahrzeuggesamtkosten je km "
            "(Fahrtenbuch/Belegsammlung) und darf nicht für die Entfernungspauschale verwendet werden."
        )
    if not has_complete_vehicle_use_record(
        distance_km=distance_km,
        rate_per_km=rate_per_km,
        route=route,
        purpose=purpose,
    ):
        warnings_out.append(
            "Hinweis: Für 'Fahrtkosten (Nutzungseinlage)' fehlen vollständige Eigenbeleg-Angaben "
            "(--km, --route, --purpose); die Buchung erscheint in `euer incomplete list`."
        )


def resolve_vehicle_use_fields(
    *,
    amount_eur: float | None,
    distance_km: float | None,
    rate_per_km: float | None,
    vehicle_type: str | None,
    route: str | None,
    purpose: str | None,
) -> ResolvedVehicleUseFields:
    """Validiert Fahrtdaten für Nutzungseinlagen und berechnet/prüft den Betrag."""
    resolved_route = clean_optional_text(route)
    resolved_purpose = clean_optional_text(purpose)

    if vehicle_type is not None and vehicle_type not in VALID_VEHICLE_TYPES:
        raise ValidationError(
            "Ungültiger Fahrzeugtyp. Erlaubt sind: car, motorcycle, custom.",
            code="invalid_vehicle_type",
            details={"trip_vehicle_type": vehicle_type},
        )

    km_dec = parse_finite_decimal(
        distance_km,
        label="Gefahrene Kilometer",
        code="invalid_vehicle_distance",
        detail_key="trip_distance_km",
    )
    if km_dec is not None and km_dec <= 0:
        raise ValidationError(
            "Gefahrene Kilometer müssen positiv sein.",
            code="invalid_vehicle_distance",
            details={"trip_distance_km": distance_km},
        )

    rate_dec = parse_finite_decimal(
        rate_per_km,
        label="Kilometersatz",
        code="invalid_vehicle_rate",
        detail_key="trip_rate_per_km",
    )
    if rate_dec is not None and rate_dec <= 0:
        raise ValidationError(
            "Kilometersatz muss positiv sein.",
            code="invalid_vehicle_rate",
            details={"trip_rate_per_km": rate_per_km},
        )

    if km_dec is None and (vehicle_type is not None or rate_dec is not None):
        raise ValidationError(
            "Fahrzeugtyp und Kilometersatz erfordern eine Kilometerangabe (--km).",
            code="vehicle_km_required",
        )

    resolved_type: str | None = vehicle_type
    resolved_rate: Decimal | None = None
    if km_dec is not None:
        if resolved_type is None:
            resolved_type = "car"
        if resolved_type in VEHICLE_TYPE_RATES:
            expected_rate = VEHICLE_TYPE_RATES[resolved_type]
            if rate_dec is not None and rate_dec != expected_rate:
                raise ValidationError(
                    f"Abweichender Kilometersatz ({rate_dec} EUR/km) passt nicht zum Fahrzeugtyp "
                    f"'{resolved_type}' ({expected_rate} EUR/km). Für individuelle Sätze "
                    "--vehicle-type custom verwenden.",
                    code="vehicle_rate_type_mismatch",
                    details={
                        "trip_vehicle_type": resolved_type,
                        "trip_rate_per_km": float(rate_dec),
                        "expected_rate": float(expected_rate),
                    },
                )
            resolved_rate = expected_rate
        else:
            if rate_dec is None:
                raise ValidationError(
                    "Fahrzeugtyp 'custom' erfordert einen expliziten Kilometersatz (--trip-rate).",
                    code="vehicle_custom_rate_required",
                )
            resolved_rate = rate_dec

    amount_dec = parse_finite_decimal(
        amount_eur,
        label="Betrag",
        code="invalid_vehicle_use_amount",
        detail_key="amount_eur",
    )
    if amount_dec is not None:
        if amount_dec.quantize(CENT, rounding=ROUND_HALF_UP) != amount_dec:
            raise ValidationError(
                "Betrag darf höchstens zwei Nachkommastellen haben.",
                code="invalid_vehicle_use_cents",
                details={"amount_eur": amount_eur},
            )
        if amount_dec >= 0:
            raise ValidationError(
                "Fahrtkosten (Nutzungseinlage) benötigen einen negativen Betrag.",
                code="invalid_vehicle_use_sign",
                details={"amount_eur": amount_eur},
            )

    if km_dec is not None:
        assert resolved_rate is not None
        expected_amount = -(km_dec * resolved_rate).quantize(CENT, rounding=ROUND_HALF_UP)
        if amount_dec is not None and amount_dec != expected_amount:
            raise ValidationError(
                f"Betrag ({float(amount_dec):.2f} EUR) weicht von {float(km_dec):g} km × "
                f"{float(resolved_rate):.2f} EUR/km ({float(expected_amount):.2f} EUR) ab.",
                code="vehicle_use_amount_mismatch",
                details={
                    "provided_amount": float(amount_dec),
                    "expected_amount": float(expected_amount),
                },
            )
        final_amount = float(expected_amount)
    else:
        if amount_dec is None:
            raise ValidationError(
                "Für Fahrtkosten (Nutzungseinlage) ist --amount oder --km erforderlich.",
                code="missing_amount",
            )
        final_amount = float(amount_dec)

    return ResolvedVehicleUseFields(
        amount_eur=final_amount,
        distance_km=float(km_dec) if km_dec is not None else None,
        rate_per_km=float(resolved_rate) if resolved_rate is not None else None,
        vehicle_type=resolved_type,
        route=resolved_route,
        purpose=resolved_purpose,
    )
