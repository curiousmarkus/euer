from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Category:
    id: int | None
    uuid: str
    name: str
    eur_line: int | None
    type: str
    eur_key: str | None = None


@dataclass
class LedgerAccount:
    key: str
    name: str
    category: str
    account_number: str | None = None


@dataclass
class Expense:
    id: int | None
    uuid: str
    payment_date: str | None
    invoice_date: str | None
    vendor: str
    amount_eur: float
    category_id: int | None
    category_name: str | None = None
    category_eur_line: int | None = None
    category_eur_key: str | None = None
    account: str | None = None
    ledger_account: str | None = None
    receipt_name: str | None = None
    invoice_number: str | None = None
    foreign_amount: str | None = None
    notes: str | None = None
    rc_type: str = "none"
    vat_input: float | None = None
    vat_output: float | None = None
    vat_rate: float | None = None
    vat_code: str | None = None
    entertainment_tip_eur: float | None = None
    entertainment_vat_status: str | None = None
    trip_distance_km: float | None = None
    trip_rate_per_km: float | None = None
    trip_vehicle_type: str | None = None
    trip_route: str | None = None
    trip_purpose: str | None = None
    commute_distance_km: int | None = None
    commute_days: int | None = None
    commute_rate_per_km: float | None = None
    commute_mode: str | None = None
    commute_route: str | None = None
    is_private_paid: bool = False
    private_classification: str = "none"
    hash: str | None = None
    deleted_at: str | None = None

    @property
    def date(self) -> str:
        """Kompatibilitätsalias: priorisiert Wertstellungsdatum."""
        return self.payment_date or self.invoice_date or ""

    @property
    def is_rc(self) -> bool:
        """Gibt an, ob die Ausgabe Reverse Charge ist."""
        return self.rc_type != "none"


@dataclass
class Income:
    id: int | None
    uuid: str
    payment_date: str | None
    invoice_date: str | None
    source: str
    amount_eur: float
    category_id: int | None
    category_name: str | None = None
    category_eur_line: int | None = None
    category_eur_key: str | None = None
    account: str | None = None
    ledger_account: str | None = None
    receipt_name: str | None = None
    invoice_number: str | None = None
    foreign_amount: str | None = None
    notes: str | None = None
    vat_output: float | None = None
    vat_rate: float | None = None
    vat_code: str | None = None
    is_private_received: bool = False
    private_classification: str = "none"
    hash: str | None = None
    deleted_at: str | None = None

    @property
    def date(self) -> str:
        """Kompatibilitätsalias: priorisiert Wertstellungsdatum."""
        return self.payment_date or self.invoice_date or ""


@dataclass
class PrivateTransfer:
    id: int | None
    uuid: str
    date: str
    type: str
    amount_eur: float
    description: str
    account: str | None = None
    notes: str | None = None
    related_expense_id: int | None = None
    hash: str | None = None
    deleted_at: str | None = None


@dataclass
class InternalTransfer:
    id: int | None
    uuid: str
    source_account: str
    target_account: str
    amount_eur: float
    source_date: str | None = None
    target_date: str | None = None
    reference: str | None = None
    fee_expense_id: int | None = None
    notes: str | None = None
    created_at: str | None = None
    deleted_at: str | None = None

    @property
    def status(self) -> str:
        return "complete" if (self.source_date and self.target_date) else "pending"
