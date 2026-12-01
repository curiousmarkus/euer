from __future__ import annotations

import datetime
import math
import sqlite3
from decimal import Decimal, InvalidOperation

from .errors import ValidationError


def get_optional(row: sqlite3.Row, key: str):
    return row[key] if key in row.keys() else None


def clean_optional_text(value: str | None) -> str | None:
    """Trimmt optionalen Freitext und wandelt leere Zeichenketten in None um."""
    if value is None:
        return None
    stripped = str(value).strip()
    return stripped or None


def parse_finite_decimal(
    value: float | int | Decimal | None,
    *,
    label: str,
    code: str,
    detail_key: str,
) -> Decimal | None:
    """Konvertiert optionale Zahlenwerte strikt in ein endliches Decimal (ohne bool)."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValidationError(
            f"{label} muss eine gültige Zahl sein.",
            code=code,
            details={detail_key: value},
        )
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        number = Decimal("NaN")
    if not number.is_finite():
        raise ValidationError(
            f"{label} muss eine gültige Zahl sein.",
            code=code,
            details={detail_key: value},
        )
    return number


def resolve_dates(
    *,
    payment_date: str | None,
    invoice_date: str | None,
    legacy_date: str | None = None,
) -> tuple[str | None, str | None]:
    """Löst payment_date/invoice_date auf und validiert, dass mindestens eines gesetzt ist."""
    resolved_payment_date = payment_date if payment_date is not None else legacy_date
    resolved_invoice_date = invoice_date
    if not resolved_payment_date and not resolved_invoice_date:
        raise ValidationError(
            "Mindestens eines der Felder payment_date oder invoice_date muss gesetzt sein.",
            code="missing_dates",
        )
    return resolved_payment_date, resolved_invoice_date


def hash_date(payment_date: str | None, invoice_date: str | None) -> str:
    """Gibt das für die Hash-Berechnung relevante Datum zurück (payment > invoice)."""
    return payment_date or invoice_date or ""


RESERVED_PRIVATE_ACCOUNTS = {"privat", "privateinlage", "privatentnahme"}


def normalize_account_name(account: str | None) -> str | None:
    """Normalisiert Kontonamen: trimmt Leerzeichen und wandelt in Kleinbuchstaben."""
    if account is None:
        return None
    val = str(account).strip().lower()
    return val if val else None


def is_private_account(account: str | None, private_accounts: list[str] | None = None) -> bool:
    """Prüft nach zentralem Standard, ob das Konto als privat gilt."""
    norm = normalize_account_name(account)
    if not norm:
        return False
    all_private = set(RESERVED_PRIVATE_ACCOUNTS)
    if private_accounts:
        all_private.update(p.strip().lower() for p in private_accounts if p and p.strip())
    return norm in all_private


def validate_business_account(
    account: str | None,
    private_accounts: list[str] | None = None,
    *,
    field_label: str = "Konto",
    required: bool = False,
) -> str | None:
    """Normalisiert ein betriebliches Konto und weist Privatkonten ab."""
    norm = normalize_account_name(account)
    if norm is None:
        if required:
            raise ValidationError(
                f"{field_label} darf nicht leer sein.",
                code="invalid_account",
                details={"field": field_label},
            )
        return None
    if is_private_account(norm, private_accounts):
        raise ValidationError(
            f"{field_label} '{norm}' ist ein Privatkonto. Für Bewegungen mit Privatkonten "
            "bitte 'euer add private-deposit' oder 'euer add private-withdrawal' verwenden.",
            code="private_account_not_allowed",
            details={"account": norm, "field": field_label},
        )
    return norm


def validate_iso_date(value: str | None, *, field_label: str = "Datum") -> str | None:
    """Validiert und normalisiert ein optionales ISO-Datum (YYYY-MM-DD)."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) != 10:
        raise ValidationError(
            f"Ungültiges {field_label} '{value}' (erwartet YYYY-MM-DD).",
            code="invalid_date",
            details={"value": value, "field": field_label},
        )
    try:
        parsed = datetime.date.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError(
            f"Ungültiges {field_label} '{value}' (erwartet YYYY-MM-DD).",
            code="invalid_date",
            details={"value": value, "field": field_label},
        ) from exc
    return parsed.isoformat()


def validate_cent_amount(
    value: object,
    *,
    positive_only: bool = False,
    field_label: str = "Betrag",
) -> float:
    """Prüft endliche EUR-Beträge mit maximal zwei Nachkommastellen."""
    if isinstance(value, bool):
        raise ValidationError(
            f"Ungültiger {field_label}: {value!r}",
            code="invalid_amount",
            details={"amount": value},
        )
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(
            f"Ungültiger {field_label}: {value!r}",
            code="invalid_amount",
            details={"amount": value},
        ) from exc
    if not dec.is_finite():
        raise ValidationError(
            f"{field_label} muss endlich sein.",
            code="invalid_amount",
            details={"amount": str(value)},
        )
    try:
        rounded = dec.quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ValidationError(f"{field_label} ist zu groß.", code="invalid_amount") from exc
    if dec != rounded:
        raise ValidationError(
            f"{field_label} muss centgenau sein (maximal 2 Nachkommastellen): {value}.",
            code="invalid_amount",
            details={"amount": str(value)},
        )
    amount = float(dec)
    if not math.isfinite(amount):
        raise ValidationError(
            f"{field_label} muss endlich sein.",
            code="invalid_amount",
            details={"amount": str(value)},
        )
    if Decimal(str(amount)) != dec:
        raise ValidationError(
            f"{field_label} kann nicht centgenau gespeichert werden.", code="invalid_amount"
        )
    if positive_only and dec <= 0:
        raise ValidationError(
            f"{field_label} muss größer als 0 sein.",
            code="invalid_amount",
            details={"amount": amount},
        )
    return amount
