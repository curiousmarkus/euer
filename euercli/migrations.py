"""Transaktionale Datenbank-Migrations-Engine (Spec 020)."""

import sqlite3
import uuid
from dataclasses import dataclass, field
from typing import Callable

from .schema import (
    COMMUTE_COLUMNS,
    DECISION_COLUMNS,
    INTERNAL_TRANSFER_COLUMNS,
    INTERNAL_TRANSFER_SCHEMA,
    PRIVATE_TRANSFER_SCHEMA,
    SCHEMA,
    SEED_CATEGORIES,
    VEHICLE_USE_COLUMNS,
)
from .services.eur import category_key_for_name


@dataclass
class MigrationImpact:
    affected_count: int = 0
    affected_ids: list[int] = field(default_factory=list)
    description: str = ""
    next_steps: list[str] = field(default_factory=list)


@dataclass
class Migration:
    id: str
    name: str
    preflight: Callable[[sqlite3.Connection], MigrationImpact]
    apply: Callable[[sqlite3.Connection], None]


def _get_table_columns(conn: sqlite3.Connection, table_name: str) -> dict[str, dict]:
    try:
        rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        result = {}
        for row in rows:
            name = row["name"] if hasattr(row, "keys") else row[1]
            data = (
                dict(row)
                if hasattr(row, "keys")
                else {
                    "cid": row[0],
                    "name": row[1],
                    "type": row[2],
                    "notnull": row[3],
                    "dflt_value": row[4],
                    "pk": row[5],
                }
            )
            result[name] = data
        return result
    except Exception:
        return {}


def _get_tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    return {row[0] for row in rows}


# --- Preflights & Applies für Kern-Migrationen ---


def _preflight_001(conn: sqlite3.Connection) -> MigrationImpact:
    return MigrationImpact(
        affected_count=0,
        description="Erstellt Basistabellen und seeder Kategorien",
    )


def _apply_ddl(conn: sqlite3.Connection, ddl: str) -> None:
    # executescript() commits a pending transaction before running the script.
    # Execute statements individually so the surrounding migration can roll back.
    statement = ""
    for line in ddl.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            conn.execute(statement)
            statement = ""
    if statement.strip():
        raise ValueError("Unvollständiges Basisschema")


def _apply_001(conn: sqlite3.Connection) -> None:
    _apply_ddl(conn, SCHEMA)
    for name, eur_line, cat_type in SEED_CATEGORIES:
        eur_key = category_key_for_name(name, cat_type)
        exists = conn.execute(
            "SELECT 1 FROM categories WHERE name = ? AND type = ?",
            (name, cat_type),
        ).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO categories (uuid, name, eur_line, eur_key, type) "
                "VALUES (?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), name, eur_line, eur_key, cat_type),
            )


def _preflight_002(conn: sqlite3.Connection) -> MigrationImpact:
    exp_cols = _get_table_columns(conn, "expenses")
    inc_cols = _get_table_columns(conn, "income")
    needed = (
        "date" in exp_cols
        or "invoice_date" not in exp_cols
        or exp_cols.get("payment_date", {}).get("notnull") == 1
        or "rc_type" not in exp_cols
        or "is_rc" in exp_cols
        or "date" in inc_cols
        or "invoice_date" not in inc_cols
    )
    return MigrationImpact(
        affected_count=1 if needed else 0,
        description="Stellt Ausgaben und Einnahmen auf Wertstellungs- und Rechnungsdatum sowie rc_type um",
    )


def _apply_002(conn: sqlite3.Connection) -> None:
    # Migration Wertstellungs- und Rechnungsdatum (Spec 006)
    expense_columns = _get_table_columns(conn, "expenses")
    income_columns = _get_table_columns(conn, "income")

    migrate_expenses = (
        "date" in expense_columns
        or "invoice_date" not in expense_columns
        or expense_columns.get("payment_date", {}).get("notnull") == 1
        or "rc_type" not in expense_columns
        or "is_rc" in expense_columns
        or "rc_jurisdiction" in expense_columns
    )
    migrate_income = (
        "date" in income_columns
        or "invoice_date" not in income_columns
        or income_columns.get("payment_date", {}).get("notnull") == 1
    )

    if migrate_expenses:
        payment_expr = "payment_date" if "payment_date" in expense_columns else "date"
        invoice_expr = "invoice_date" if "invoice_date" in expense_columns else "NULL"
        is_private_paid_expr = "is_private_paid" if "is_private_paid" in expense_columns else "0"
        ledger_account_expr = "ledger_account" if "ledger_account" in expense_columns else "NULL"
        vat_rate_expr = "vat_rate" if "vat_rate" in expense_columns else "NULL"
        vat_code_expr = "vat_code" if "vat_code" in expense_columns else "NULL"
        if "rc_type" in expense_columns:
            rc_type_expr = "rc_type"
        elif "is_rc" in expense_columns:
            rc_jurisdiction_expr = (
                "rc_jurisdiction" if "rc_jurisdiction" in expense_columns else "NULL"
            )
            rc_type_expr = (
                "CASE "
                "WHEN COALESCE(is_rc, 0) = 0 THEN 'none' "
                f"WHEN {rc_jurisdiction_expr} IN ('eu', 'third_country') "
                f"THEN {rc_jurisdiction_expr} "
                "ELSE 'unclassified' END"
            )
        else:
            rc_type_expr = "'none'"
        private_classification_expr = (
            "private_classification" if "private_classification" in expense_columns else "'none'"
        )
        tip_expr = "entertainment_tip_eur" if "entertainment_tip_eur" in expense_columns else "NULL"
        vat_status_expr = (
            "entertainment_vat_status" if "entertainment_vat_status" in expense_columns else "NULL"
        )
        deleted_expr = "deleted_at" if "deleted_at" in expense_columns else "NULL"

        conn.execute("ALTER TABLE expenses RENAME TO expenses_old")
        conn.execute(
            """
                CREATE TABLE expenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    uuid TEXT UNIQUE NOT NULL,
                    receipt_name TEXT,
                    payment_date DATE,
                    invoice_date DATE,
                    vendor TEXT NOT NULL,
                    category_id INTEGER REFERENCES categories(id),
                    amount_eur REAL NOT NULL,
                    account TEXT,
                    ledger_account TEXT,
                    foreign_amount TEXT,
                    notes TEXT,
                    rc_type TEXT NOT NULL DEFAULT 'none'
                        CHECK(rc_type IN ('none', 'eu', 'third_country', 'unclassified')),
                    vat_input REAL,
                    vat_output REAL,
                    vat_rate REAL CHECK(vat_rate IS NULL OR vat_rate IN (0, 7, 19)),
                    vat_code TEXT CHECK(vat_code IS NULL OR vat_code IN (
                        'input_invoice',
                        'reverse_charge_eu',
                        'reverse_charge_third_country'
                    )),
                    is_private_paid INTEGER NOT NULL DEFAULT 0 CHECK(is_private_paid IN (0, 1)),
                    private_classification TEXT NOT NULL DEFAULT 'none'
                        CHECK(private_classification IN (
                            'none', 'account_rule', 'category_rule', 'manual'
                        )),
                    entertainment_tip_eur REAL CHECK(entertainment_tip_eur IS NULL OR entertainment_tip_eur >= 0),
                    entertainment_vat_status TEXT CHECK(entertainment_vat_status IS NULL OR entertainment_vat_status IN ('deductible', 'no_deduction', 'needs_review')),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    deleted_at TIMESTAMP DEFAULT NULL,
                    hash TEXT UNIQUE NOT NULL,
                    CHECK(invoice_date IS NOT NULL OR payment_date IS NOT NULL)
                )
                """
        )
        conn.execute(
            f"""
                INSERT INTO expenses (
                    id, uuid, receipt_name, payment_date, invoice_date, vendor, category_id,
                    amount_eur, account, ledger_account, foreign_amount, notes, rc_type,
                    vat_input, vat_output, vat_rate, vat_code,
                    is_private_paid, private_classification, entertainment_tip_eur,
                    entertainment_vat_status, created_at, deleted_at, hash
                )
                SELECT
                    id, uuid, receipt_name, {payment_expr}, {invoice_expr}, vendor, category_id,
                    amount_eur, account, {ledger_account_expr}, foreign_amount, notes,
                    {rc_type_expr}, vat_input, vat_output, {vat_rate_expr}, {vat_code_expr},
                    {is_private_paid_expr}, {private_classification_expr}, {tip_expr},
                    {vat_status_expr}, created_at, {deleted_expr}, hash
                FROM expenses_old
                """
        )
        conn.execute("DROP TABLE expenses_old")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_expenses_payment_date ON expenses(payment_date)"
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_expenses_category ON expenses(category_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_expenses_vendor ON expenses(vendor)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_expenses_deleted_at ON expenses(deleted_at)")

    if migrate_income:
        payment_expr = "payment_date" if "payment_date" in income_columns else "date"
        invoice_expr = "invoice_date" if "invoice_date" in income_columns else "NULL"
        ledger_account_expr = "ledger_account" if "ledger_account" in income_columns else "NULL"
        vat_rate_expr = "vat_rate" if "vat_rate" in income_columns else "NULL"
        vat_code_expr = "vat_code" if "vat_code" in income_columns else "NULL"
        deleted_expr = "deleted_at" if "deleted_at" in income_columns else "NULL"

        conn.execute("ALTER TABLE income RENAME TO income_old")
        conn.execute(
            """
                CREATE TABLE income (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    uuid TEXT UNIQUE NOT NULL,
                    receipt_name TEXT,
                    payment_date DATE,
                    invoice_date DATE,
                    source TEXT NOT NULL,
                    category_id INTEGER REFERENCES categories(id),
                    amount_eur REAL NOT NULL,
                    ledger_account TEXT,
                    foreign_amount TEXT,
                    notes TEXT,
                    vat_output REAL,
                    vat_rate REAL CHECK(vat_rate IS NULL OR vat_rate IN (0, 7, 19)),
                    vat_code TEXT CHECK(vat_code IS NULL OR vat_code IN (
                        'output_standard_19',
                        'output_reduced_7',
                        'output_zero_0',
                        'output_tax_free_no_vorsteuer'
                    )),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    deleted_at TIMESTAMP DEFAULT NULL,
                    hash TEXT UNIQUE NOT NULL,
                    CHECK(invoice_date IS NOT NULL OR payment_date IS NOT NULL)
                )
                """
        )
        conn.execute(
            f"""
                INSERT INTO income (
                    id, uuid, receipt_name, payment_date, invoice_date, source, category_id,
                    amount_eur, ledger_account, foreign_amount, notes,
                    vat_output, vat_rate, vat_code, created_at, deleted_at, hash
                )
                SELECT
                    id, uuid, receipt_name, {payment_expr}, {invoice_expr}, source, category_id,
                    amount_eur, {ledger_account_expr}, foreign_amount, notes,
                    vat_output, {vat_rate_expr}, {vat_code_expr}, created_at, {deleted_expr}, hash
                FROM income_old
                """
        )
        conn.execute("DROP TABLE income_old")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_income_payment_date ON income(payment_date)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_income_category ON income(category_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_income_deleted_at ON income(deleted_at)")
    conn.execute("DROP INDEX IF EXISTS idx_expenses_date")
    conn.execute("DROP INDEX IF EXISTS idx_income_date")


def _preflight_003(conn: sqlite3.Connection) -> MigrationImpact:
    cols = _get_table_columns(conn, "expenses")
    needed = "is_private_paid" not in cols or "private_classification" not in cols
    return MigrationImpact(
        affected_count=1 if needed else 0,
        description="Ergänzt Spalten für Privatauslagen (Spec 008)",
    )


def _apply_003(conn: sqlite3.Connection) -> None:
    cols = _get_table_columns(conn, "expenses")
    if "is_private_paid" not in cols:
        conn.execute(
            "ALTER TABLE expenses ADD COLUMN is_private_paid INTEGER NOT NULL DEFAULT 0 "
            "CHECK(is_private_paid IN (0, 1))"
        )
    if "private_classification" not in cols:
        conn.execute(
            "ALTER TABLE expenses ADD COLUMN private_classification TEXT NOT NULL DEFAULT 'none' "
            "CHECK(private_classification IN ('none', 'account_rule', 'category_rule', 'manual'))"
        )


def _preflight_004(conn: sqlite3.Connection) -> MigrationImpact:
    exp_cols = _get_table_columns(conn, "expenses")
    inc_cols = _get_table_columns(conn, "income")
    needed = "ledger_account" not in exp_cols or "ledger_account" not in inc_cols
    return MigrationImpact(
        affected_count=1 if needed else 0,
        description="Ergänzt Buchungskonten (Spec 010)",
    )


def _apply_004(conn: sqlite3.Connection) -> None:
    exp_cols = _get_table_columns(conn, "expenses")
    inc_cols = _get_table_columns(conn, "income")
    if "ledger_account" not in exp_cols:
        conn.execute("ALTER TABLE expenses ADD COLUMN ledger_account TEXT")
    if "ledger_account" not in inc_cols:
        conn.execute("ALTER TABLE income ADD COLUMN ledger_account TEXT")


def _preflight_005(conn: sqlite3.Connection) -> MigrationImpact:
    exp_cols = _get_table_columns(conn, "expenses")
    needed = "vat_rate" not in exp_cols or "vat_code" not in exp_cols
    return MigrationImpact(
        affected_count=1 if needed else 0,
        description="Ergänzt USt-Klassifikationsspalten (Spec 012)",
    )


def _apply_005(conn: sqlite3.Connection) -> None:
    exp_cols = _get_table_columns(conn, "expenses")
    inc_cols = _get_table_columns(conn, "income")
    if "vat_rate" not in exp_cols:
        conn.execute(
            "ALTER TABLE expenses ADD COLUMN vat_rate REAL "
            "CHECK(vat_rate IS NULL OR vat_rate IN (0, 7, 19))"
        )
    if "vat_code" not in exp_cols:
        conn.execute(
            "ALTER TABLE expenses ADD COLUMN vat_code TEXT "
            "CHECK(vat_code IS NULL OR vat_code IN ("
            "'input_invoice', 'reverse_charge_eu', 'reverse_charge_third_country'))"
        )
    if "vat_rate" not in inc_cols:
        conn.execute(
            "ALTER TABLE income ADD COLUMN vat_rate REAL "
            "CHECK(vat_rate IS NULL OR vat_rate IN (0, 7, 19))"
        )
    if "vat_code" not in inc_cols:
        conn.execute(
            "ALTER TABLE income ADD COLUMN vat_code TEXT "
            "CHECK(vat_code IS NULL OR vat_code IN ("
            "'output_standard_19', 'output_reduced_7', 'output_zero_0', "
            "'output_tax_free_no_vorsteuer'))"
        )


def _preflight_006(conn: sqlite3.Connection) -> MigrationImpact:
    # Prüft, wie viele Bewirtungsbuchungen auf 'needs_review' gesetzt werden (Spec 018 / 020)
    tables = _get_tables(conn)
    if "expenses" not in tables or "categories" not in tables:
        return MigrationImpact()
    cols = _get_table_columns(conn, "expenses")
    has_status_col = "entertainment_vat_status" in cols

    # Bewirtungskategorien finden
    cat_query = "SELECT id FROM categories WHERE name LIKE '%Bewirtung%'"
    cat_cols = _get_table_columns(conn, "categories")
    if "eur_key" in cat_cols:
        cat_query = (
            "SELECT id FROM categories WHERE eur_key = 'entertainment' OR name LIKE '%Bewirtung%'"
        )

    cat_rows = conn.execute(cat_query).fetchall()
    cat_ids = [r[0] for r in cat_rows]
    if not cat_ids:
        return MigrationImpact(description="Bewirtungsspalten ergänzen (Spec 018)")

    placeholders = ",".join("?" for _ in cat_ids)
    if has_status_col:
        query = (
            f"SELECT id FROM expenses WHERE category_id IN ({placeholders}) "
            f"AND entertainment_vat_status IS NULL ORDER BY id"
        )
    else:
        query = f"SELECT id FROM expenses WHERE category_id IN ({placeholders}) ORDER BY id"

    rows = conn.execute(query, cat_ids).fetchall()
    affected_ids = [r[0] for r in rows]

    next_steps = []
    if affected_ids:
        next_steps = [
            "Führe 'euer incomplete list' aus.",
            "Prüfe die Belege der betroffenen Buchungen auf ausgewiesene Vorsteuer.",
            "Pflege die Vorsteuer nach mit: euer update expense <ID> --vat <BETRAG>",
        ]

    return MigrationImpact(
        affected_count=len(affected_ids),
        affected_ids=affected_ids,
        description="Bewirtungsaufwendungen & Vorsteuerstatus ergänzen (Spec 018)",
        next_steps=next_steps,
    )


def _apply_006(conn: sqlite3.Connection) -> None:
    cols = _get_table_columns(conn, "expenses")
    if "entertainment_tip_eur" not in cols:
        conn.execute(
            "ALTER TABLE expenses ADD COLUMN entertainment_tip_eur REAL "
            "CHECK(entertainment_tip_eur IS NULL OR entertainment_tip_eur >= 0)"
        )
    if "entertainment_vat_status" not in cols:
        conn.execute(
            "ALTER TABLE expenses ADD COLUMN entertainment_vat_status TEXT "
            "CHECK(entertainment_vat_status IS NULL OR entertainment_vat_status IN "
            "('deductible', 'no_deduction', 'needs_review'))"
        )

    # Status auf needs_review setzen für bestehende Bewirtungen
    cat_cols = _get_table_columns(conn, "categories")
    cat_clause = (
        "eur_key = 'entertainment' OR name LIKE '%Bewirtung%'"
        if "eur_key" in cat_cols
        else "name LIKE '%Bewirtung%'"
    )
    conn.execute(
        f"""
        UPDATE expenses
        SET entertainment_vat_status = 'needs_review'
        WHERE category_id IN (
            SELECT id FROM categories WHERE {cat_clause}
        )
        AND entertainment_vat_status IS NULL
        """
    )


def _preflight_007(conn: sqlite3.Connection) -> MigrationImpact:
    cols = _get_table_columns(conn, "categories")
    needed = "eur_key" not in cols
    return MigrationImpact(
        affected_count=1 if needed else 0,
        description="Fachlicher EÜR-Schlüssel für Kategorien (Spec 018)",
    )


def _apply_007(conn: sqlite3.Connection) -> None:
    cols = _get_table_columns(conn, "categories")
    if "eur_key" not in cols:
        conn.execute("ALTER TABLE categories ADD COLUMN eur_key TEXT")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_eur_key "
        "ON categories(type, eur_key) WHERE eur_key IS NOT NULL"
    )

    # Fix Zeile 14 -> 15 für USt-pflichtige Betriebseinnahmen
    conn.execute(
        "UPDATE categories SET eur_line = 15 WHERE name = ? AND type = ? AND eur_line = 14",
        ("Umsatzsteuerpflichtige Betriebseinnahmen", "income"),
    )

    for name, eur_line, cat_type in SEED_CATEGORIES:
        eur_key = category_key_for_name(name, cat_type)
        exists = conn.execute(
            "SELECT 1 FROM categories WHERE name = ? AND type = ?",
            (name, cat_type),
        ).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO categories (uuid, name, eur_line, eur_key, type) "
                "VALUES (?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), name, eur_line, eur_key, cat_type),
            )
        if eur_key is not None:
            conn.execute(
                "UPDATE categories SET eur_key = ? WHERE name = ? AND type = ? "
                "AND (eur_key IS NULL OR eur_key = ?)",
                (eur_key, name, cat_type, eur_key),
            )


def _preflight_008(conn: sqlite3.Connection) -> MigrationImpact:
    tables = _get_tables(conn)
    exp_cols = _get_table_columns(conn, "expenses") if "expenses" in tables else {}
    inc_cols = _get_table_columns(conn, "income") if "income" in tables else {}
    priv_cols = (
        _get_table_columns(conn, "private_transfers") if "private_transfers" in tables else {}
    )
    needed = (
        ("expenses" in tables and "deleted_at" not in exp_cols)
        or ("income" in tables and "deleted_at" not in inc_cols)
        or ("private_transfers" in tables and "deleted_at" not in priv_cols)
    )
    return MigrationImpact(
        affected_count=1 if needed else 0,
        description="Fügt deleted_at Spalte zu expenses, income und private_transfers für Soft-Delete hinzu",
    )


def _apply_008(conn: sqlite3.Connection) -> None:
    tables = _get_tables(conn)
    if "expenses" in tables:
        exp_cols = _get_table_columns(conn, "expenses")
        if "deleted_at" not in exp_cols:
            conn.execute("ALTER TABLE expenses ADD COLUMN deleted_at TIMESTAMP DEFAULT NULL")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_expenses_deleted_at ON expenses(deleted_at)"
            )

    if "income" in tables:
        inc_cols = _get_table_columns(conn, "income")
        if "deleted_at" not in inc_cols:
            conn.execute("ALTER TABLE income ADD COLUMN deleted_at TIMESTAMP DEFAULT NULL")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_income_deleted_at ON income(deleted_at)")

    if "private_transfers" in tables:
        priv_cols = _get_table_columns(conn, "private_transfers")
        if "deleted_at" not in priv_cols:
            conn.execute(
                "ALTER TABLE private_transfers ADD COLUMN deleted_at TIMESTAMP DEFAULT NULL"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_private_transfers_deleted_at ON private_transfers(deleted_at)"
            )


def _preflight_009(conn: sqlite3.Connection) -> MigrationImpact:
    tables = _get_tables(conn)
    missing = [
        table
        for table in ("expenses", "income")
        if table in tables and "invoice_number" not in _get_table_columns(conn, table)
    ]
    return MigrationImpact(
        affected_count=len(missing),
        description="Ergänzt optionale Rechnungsnummern für Ausgaben und Einnahmen",
    )


def _apply_009(conn: sqlite3.Connection) -> None:
    for table in ("expenses", "income"):
        if table in _get_tables(conn) and "invoice_number" not in _get_table_columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN invoice_number TEXT")


def _preflight_010(conn: sqlite3.Connection) -> MigrationImpact:
    tables = _get_tables(conn)
    if "income" not in tables:
        return MigrationImpact(
            affected_count=0,
            description="Ergänzt Zahlungskonto (account) für Einnahmen (Spec 029)",
        )
    inc_cols = _get_table_columns(conn, "income")
    if "account" in inc_cols:
        return MigrationImpact(
            affected_count=0,
            description="Ergänzt Zahlungskonto (account) für Einnahmen (bereits vorhanden)",
        )
    count = conn.execute("SELECT COUNT(*) FROM income").fetchone()[0]
    return MigrationImpact(
        affected_count=count,
        description=f"Ergänzt Zahlungskonto (account) für {count} Einnahmen (bleiben initial NULL)",
    )


def _apply_010(conn: sqlite3.Connection) -> None:
    tables = _get_tables(conn)
    if "income" in tables:
        inc_cols = _get_table_columns(conn, "income")
        if "account" not in inc_cols:
            conn.execute("ALTER TABLE income ADD COLUMN account TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_income_account ON income(account)")


def _preflight_011(conn: sqlite3.Connection) -> MigrationImpact:
    count = sum(
        conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("expenses", "income", "private_transfers")
        if table in _get_tables(conn) and "reasoning" not in _get_table_columns(conn, table)
    )
    return MigrationImpact(
        affected_count=count,
        description="Ergänzt Entscheidungsnachweise. Bestehende Buchungen erhalten den Status missing.",
    )


def _apply_011(conn: sqlite3.Connection) -> None:
    # Frühe lokale Datenbanken enthielten nur die Einnahmen- und Ausgabentabellen.
    if "private_transfers" not in _get_tables(conn):
        _apply_ddl(conn, PRIVATE_TRANSFER_SCHEMA)
    for table in ("expenses", "income", "private_transfers"):
        columns = _get_table_columns(conn, table)
        for name, ddl in DECISION_COLUMNS.items():
            if name not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def _preflight_012(conn: sqlite3.Connection) -> MigrationImpact:
    return MigrationImpact(
        affected_count=0,
        description=(
            "Ergänzt interne Transfers, Konto an Privatvorgängen und "
            "Einnahmen-Privatklassifikation (Spec 030)"
        ),
    )


def _apply_012(conn: sqlite3.Connection) -> None:
    tables = _get_tables(conn)
    if "income" in tables:
        inc_cols = _get_table_columns(conn, "income")
        if "is_private_received" not in inc_cols:
            conn.execute(
                "ALTER TABLE income ADD COLUMN is_private_received INTEGER NOT NULL DEFAULT 0 "
                "CHECK(is_private_received IN (0, 1))"
            )
        if "private_classification" not in inc_cols:
            conn.execute(
                "ALTER TABLE income ADD COLUMN private_classification TEXT NOT NULL DEFAULT 'none' "
                "CHECK((private_classification = 'none' AND is_private_received = 0) OR "
                "(private_classification = 'auto' AND is_private_received = 1))"
            )
    if "private_transfers" in tables:
        priv_cols = _get_table_columns(conn, "private_transfers")
        if "account" not in priv_cols:
            conn.execute("ALTER TABLE private_transfers ADD COLUMN account TEXT")
    _apply_ddl(conn, INTERNAL_TRANSFER_SCHEMA)


def _preflight_013(conn: sqlite3.Connection) -> MigrationImpact:
    return MigrationImpact(
        affected_count=0,
        description="Ergänzt strukturierte Fahrtkosten-Felder für Nutzungseinlagen (Spec 031)",
    )


def _apply_013(conn: sqlite3.Connection) -> None:
    tables = _get_tables(conn)
    if "expenses" in tables:
        exp_cols = _get_table_columns(conn, "expenses")
        for name, ddl in VEHICLE_USE_COLUMNS.items():
            if name not in exp_cols:
                conn.execute(f"ALTER TABLE expenses ADD COLUMN {name} {ddl}")


def _preflight_014(conn: sqlite3.Connection) -> MigrationImpact:
    return MigrationImpact(
        affected_count=0,
        description=("Ergänzt Entfernungspauschale-Kategorie und -Felder an Ausgaben (Spec 032)"),
    )


def _apply_014(conn: sqlite3.Connection) -> None:
    tables = _get_tables(conn)
    if "expenses" in tables:
        exp_cols = _get_table_columns(conn, "expenses")
        for name, ddl in COMMUTE_COLUMNS.items():
            if name not in exp_cols:
                conn.execute(f"ALTER TABLE expenses ADD COLUMN {name} {ddl}")
    if "categories" in tables:
        cat_name = "Entfernungspauschale (Wohnung–Betriebsstätte)"
        existing = conn.execute(
            "SELECT id, eur_key FROM categories WHERE name = ? AND type = 'expense'",
            (cat_name,),
        ).fetchone()
        if existing is None:
            conn.execute(
                "INSERT INTO categories (uuid, name, eur_line, eur_key, type) "
                "VALUES (?, ?, ?, ?, 'expense')",
                (str(uuid.uuid4()), cat_name, 74, "commute_allowance"),
            )
        elif not existing[1]:
            conn.execute(
                "UPDATE categories SET eur_key = 'commute_allowance' WHERE id = ?",
                (existing[0],),
            )


# Registrierte Migrationen in sequentieller Reihenfolge
MIGRATIONS: list[Migration] = [
    Migration(
        "001_initial_schema", "Basis-Tabellen und Standardkategorien", _preflight_001, _apply_001
    ),
    Migration(
        "002_payment_invoice_dates",
        "Wertstellungs- und Rechnungsdatum trennen (Spec 006)",
        _preflight_002,
        _apply_002,
    ),
    Migration(
        "003_private_columns", "Spalten für Privatauslagen (Spec 008)", _preflight_003, _apply_003
    ),
    Migration(
        "004_ledger_accounts", "Buchungskonten je Kategorie (Spec 010)", _preflight_004, _apply_004
    ),
    Migration(
        "005_vat_classifications",
        "Umsatzsteuer-Klassifikation (Spec 012)",
        _preflight_005,
        _apply_005,
    ),
    Migration(
        "006_entertainment_fields",
        "Bewirtungsaufwendungen & Vorsteuerstatus (Spec 018)",
        _preflight_006,
        _apply_006,
    ),
    Migration(
        "007_category_eur_key",
        "Fachlicher EÜR-Schlüssel für Kategorien (Spec 018)",
        _preflight_007,
        _apply_007,
    ),
    Migration(
        "008_soft_delete",
        "Soft-Delete Unterstützung für Ausgaben, Einnahmen und Privatvorgänge (Spec 016)",
        _preflight_008,
        _apply_008,
    ),
    Migration(
        "009_invoice_number",
        "Optionale Rechnungsnummer (Spec 025)",
        _preflight_009,
        _apply_009,
    ),
    Migration(
        "010_income_account",
        "Zahlungskonto für Einnahmen (Spec 029)",
        _preflight_010,
        _apply_010,
    ),
    Migration(
        "011_booking_decisions", "Entscheidungsnachweise (Spec 023)", _preflight_011, _apply_011
    ),
    Migration(
        "012_account_movements",
        "Kontobewegungen, Privatkonten und Einnahmenklassifikation (Spec 030)",
        _preflight_012,
        _apply_012,
    ),
    Migration(
        "013_vehicle_use_fields",
        "Strukturierte Fahrtkosten für private Fahrzeuge (Spec 031)",
        _preflight_013,
        _apply_013,
    ),
    Migration(
        "014_commute_allowance_fields",
        "Entfernungspauschale Wohnung–Betriebsstätte (Spec 032)",
        _preflight_014,
        _apply_014,
    ),
]


def init_migration_table(conn: sqlite3.Connection) -> None:
    """Stellt sicher, dass die Migrationstabelle existiert."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS _schema_migrations (
            version TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def get_applied_migrations(conn: sqlite3.Connection) -> set[str]:
    """Liefert die Menge aller bereits erfassten Migrations-IDs."""
    tables = _get_tables(conn)
    if "_schema_migrations" not in tables:
        return set()
    rows = conn.execute("SELECT version FROM _schema_migrations").fetchall()
    return {row["version"] for row in rows}


def detect_legacy_schema_state(conn: sqlite3.Connection) -> tuple[str, list[str]]:
    """Ermittelt für Legacy-DBs ohne _schema_migrations den abgeleiteten Stand.

    Returns:
        (status_text, list_of_satisfied_migration_ids)
    """
    tables = _get_tables(conn)
    if not tables:
        return ("uninitialisiert", [])
    if not {"categories", "expenses", "income"}.issubset(tables):
        raise ValueError("Unvollständiges Legacy-Schema: Basistabellen fehlen.")

    exp_cols = _get_table_columns(conn, "expenses")
    inc_cols = _get_table_columns(conn, "income")
    cat_cols = _get_table_columns(conn, "categories")

    satisfied: list[str] = ["001_initial_schema"]

    exp_002 = (
        "payment_date" in exp_cols
        and "invoice_date" in exp_cols
        and "date" not in exp_cols
        and "rc_type" in exp_cols
        and "is_rc" not in exp_cols
        and exp_cols.get("payment_date", {}).get("notnull") != 1
    )
    inc_002 = (
        "payment_date" in inc_cols
        and "date" not in inc_cols
        and "invoice_date" in inc_cols
        and inc_cols.get("payment_date", {}).get("notnull") != 1
    )
    if exp_002 and inc_002:
        satisfied.append("002_payment_invoice_dates")
    if "is_private_paid" in exp_cols and "private_classification" in exp_cols:
        satisfied.append("003_private_columns")
    if "ledger_account" in exp_cols and "ledger_account" in inc_cols:
        satisfied.append("004_ledger_accounts")
    if {"vat_rate", "vat_code"}.issubset(exp_cols) and {"vat_rate", "vat_code"}.issubset(inc_cols):
        satisfied.append("005_vat_classifications")
    if {"entertainment_tip_eur", "entertainment_vat_status"}.issubset(exp_cols):
        satisfied.append("006_entertainment_fields")
    if "eur_key" in cat_cols:
        satisfied.append("007_category_eur_key")
    private_cols = (
        _get_table_columns(conn, "private_transfers") if "private_transfers" in tables else {}
    )
    if (
        "deleted_at" in exp_cols
        and "deleted_at" in inc_cols
        and ("private_transfers" not in tables or "deleted_at" in private_cols)
    ):
        satisfied.append("008_soft_delete")
    if "invoice_number" in exp_cols and "invoice_number" in inc_cols:
        satisfied.append("009_invoice_number")
    if "account" in inc_cols:
        satisfied.append("010_income_account")

    if all(DECISION_COLUMNS.keys() <= cols.keys() for cols in (exp_cols, inc_cols, private_cols)):
        satisfied.append("011_booking_decisions")

    internal_cols = (
        _get_table_columns(conn, "internal_transfers") if "internal_transfers" in tables else {}
    )
    if (
        "internal_transfers" in tables
        and INTERNAL_TRANSFER_COLUMNS <= internal_cols.keys()
        and "account" in private_cols
        and {"is_private_received", "private_classification"}.issubset(inc_cols)
    ):
        satisfied.append("012_account_movements")
    if VEHICLE_USE_COLUMNS.keys() <= exp_cols.keys():
        satisfied.append("013_vehicle_use_fields")
    if COMMUTE_COLUMNS.keys() <= exp_cols.keys():
        satisfied.append("014_commute_allowance_fields")

    current_version = satisfied[-1] if satisfied else "unbekannt"
    return (f"{current_version} (abgeleitet)", satisfied)


def get_migration_plan(
    conn: sqlite3.Connection,
) -> tuple[str, str, list[tuple[Migration, MigrationImpact]], list[str]]:
    """Erstellt den Migrationsplan für die übergebene DB.

    Returns:
        (current_schema, target_schema, pending_migrations_with_impact, legacy_stamps)
    """
    applied = get_applied_migrations(conn)
    known_ids = [migration.id for migration in MIGRATIONS]
    unknown = applied - set(known_ids)
    if unknown:
        raise ValueError(
            "Unbekannte oder neuere Datenbankmigrationen: " + ", ".join(sorted(unknown))
        )
    if applied and applied != set(known_ids[: len(applied)]):
        raise ValueError("Die Datenbank enthält eine lückenhafte Migrationshistorie.")

    if "011_booking_decisions" in applied:
        for table in ("expenses", "income", "private_transfers"):
            missing = DECISION_COLUMNS.keys() - _get_table_columns(conn, table).keys()
            if missing:
                raise ValueError(
                    f"Schemastand 011 unvollständig: In {table} fehlen {', '.join(sorted(missing))}."
                )

    if "012_account_movements" in applied:
        tables = _get_tables(conn)
        if "internal_transfers" not in tables:
            raise ValueError("Schemastand 012 unvollständig: Tabelle internal_transfers fehlt.")
        missing_int = (
            INTERNAL_TRANSFER_COLUMNS - _get_table_columns(conn, "internal_transfers").keys()
        )
        if missing_int:
            raise ValueError(
                "Schemastand 012 unvollständig: In internal_transfers fehlen "
                f"{', '.join(sorted(missing_int))}."
            )
        if "account" not in _get_table_columns(conn, "private_transfers"):
            raise ValueError("Schemastand 012 unvollständig: private_transfers.account fehlt.")
        missing_inc = {"is_private_received", "private_classification"} - _get_table_columns(
            conn, "income"
        ).keys()
        if missing_inc:
            raise ValueError(
                f"Schemastand 012 unvollständig: In income fehlen {', '.join(sorted(missing_inc))}."
            )
    if "013_vehicle_use_fields" in applied:
        missing_veh = VEHICLE_USE_COLUMNS.keys() - _get_table_columns(conn, "expenses").keys()
        if missing_veh:
            raise ValueError(
                "Schemastand 013 unvollständig: In expenses fehlen "
                f"{', '.join(sorted(missing_veh))}."
            )
    if "014_commute_allowance_fields" in applied:
        missing_com = COMMUTE_COLUMNS.keys() - _get_table_columns(conn, "expenses").keys()
        if missing_com:
            raise ValueError(
                "Schemastand 014 unvollständig: In expenses fehlen "
                f"{', '.join(sorted(missing_com))}."
            )

    legacy_stamps: list[str] = []
    if not applied:
        state_desc, legacy_stamps = detect_legacy_schema_state(conn)
        applied = set(legacy_stamps)
        current_schema = state_desc
    else:
        # Finde höchste angewendete Version
        known_applied = [m.id for m in MIGRATIONS if m.id in applied]
        current_schema = known_applied[-1] if known_applied else "000_empty"

    pending: list[tuple[Migration, MigrationImpact]] = []
    for migration in MIGRATIONS:
        if migration.id not in applied:
            impact = migration.preflight(conn)
            pending.append((migration, impact))

    target_schema = MIGRATIONS[-1].id if MIGRATIONS else current_schema
    if not pending:
        target_schema = legacy_stamps[-1] if legacy_stamps else current_schema

    return (current_schema, target_schema, pending, legacy_stamps)
