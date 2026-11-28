-- Schema 011 aus Core-Commit 59461a2. Ohne Mandantendaten.
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    eur_line INTEGER,
    eur_key TEXT,
    type TEXT NOT NULL CHECK(type IN ('expense', 'income'))
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_name_type ON categories(name, type);

CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid TEXT UNIQUE NOT NULL,
    receipt_name TEXT,
    payment_date DATE,
    invoice_date DATE,
    invoice_number TEXT,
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
    entertainment_tip_eur REAL CHECK(entertainment_tip_eur IS NULL OR entertainment_tip_eur >= 0),
    entertainment_vat_status TEXT CHECK(entertainment_vat_status IS NULL OR
        entertainment_vat_status IN ('deductible', 'no_deduction', 'needs_review')),
    is_private_paid INTEGER NOT NULL DEFAULT 0 CHECK(is_private_paid IN (0, 1)),
    private_classification TEXT NOT NULL DEFAULT 'none'
        CHECK(private_classification IN ('none', 'account_rule', 'category_rule', 'manual')),
    reasoning TEXT,
    assumptions TEXT NOT NULL DEFAULT '[]',
    decision_status TEXT NOT NULL DEFAULT 'missing' CHECK(decision_status IN ('missing', 'current', 'stale', 'source_changed')),
    decision_status_reasons TEXT NOT NULL DEFAULT '["reasoning_missing"]',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    deleted_at TIMESTAMP DEFAULT NULL,
    hash TEXT UNIQUE NOT NULL,
    CHECK(invoice_date IS NOT NULL OR payment_date IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_expenses_payment_date ON expenses(payment_date);
CREATE INDEX IF NOT EXISTS idx_expenses_category ON expenses(category_id);
CREATE INDEX IF NOT EXISTS idx_expenses_vendor ON expenses(vendor);
CREATE INDEX IF NOT EXISTS idx_expenses_deleted_at ON expenses(deleted_at);

CREATE TABLE IF NOT EXISTS income (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid TEXT UNIQUE NOT NULL,
    receipt_name TEXT,
    payment_date DATE,
    invoice_date DATE,
    invoice_number TEXT,
    source TEXT NOT NULL,
    category_id INTEGER REFERENCES categories(id),
    amount_eur REAL NOT NULL,
    account TEXT,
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
    reasoning TEXT,
    assumptions TEXT NOT NULL DEFAULT '[]',
    decision_status TEXT NOT NULL DEFAULT 'missing' CHECK(decision_status IN ('missing', 'current', 'stale', 'source_changed')),
    decision_status_reasons TEXT NOT NULL DEFAULT '["reasoning_missing"]',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    deleted_at TIMESTAMP DEFAULT NULL,
    hash TEXT UNIQUE NOT NULL,
    CHECK(invoice_date IS NOT NULL OR payment_date IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_income_payment_date ON income(payment_date);
CREATE INDEX IF NOT EXISTS idx_income_category ON income(category_id);
CREATE INDEX IF NOT EXISTS idx_income_deleted_at ON income(deleted_at);
CREATE INDEX IF NOT EXISTS idx_income_account ON income(account);


CREATE TABLE IF NOT EXISTS private_transfers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid TEXT UNIQUE NOT NULL,
    date DATE NOT NULL,
    type TEXT NOT NULL CHECK(type IN ('deposit', 'withdrawal')),
    amount_eur REAL NOT NULL CHECK(amount_eur > 0),
    description TEXT NOT NULL,
    notes TEXT,
    related_expense_id INTEGER REFERENCES expenses(id) ON DELETE SET NULL,
    reasoning TEXT,
    assumptions TEXT NOT NULL DEFAULT '[]',
    decision_status TEXT NOT NULL DEFAULT 'missing' CHECK(decision_status IN ('missing', 'current', 'stale', 'source_changed')),
    decision_status_reasons TEXT NOT NULL DEFAULT '["reasoning_missing"]',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    deleted_at TIMESTAMP DEFAULT NULL,
    hash TEXT UNIQUE NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_private_transfers_date ON private_transfers(date);
CREATE INDEX IF NOT EXISTS idx_private_transfers_type ON private_transfers(type);
CREATE INDEX IF NOT EXISTS idx_private_transfers_related_expense ON private_transfers(related_expense_id);
CREATE INDEX IF NOT EXISTS idx_private_transfers_deleted_at ON private_transfers(deleted_at);


CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    table_name TEXT NOT NULL,
    record_id INTEGER NOT NULL,
    record_uuid TEXT,
    action TEXT NOT NULL CHECK(action IN ('INSERT', 'UPDATE', 'DELETE', 'MIGRATE')),
    old_data TEXT,
    new_data TEXT,
    user TEXT NOT NULL DEFAULT 'default'
);

CREATE INDEX IF NOT EXISTS idx_audit_table_record ON audit_log(table_name, record_id);
CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_log(timestamp);

CREATE TABLE _schema_migrations (
            version TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
INSERT INTO "_schema_migrations" VALUES('001_initial_schema','Basis-Tabellen und Standardkategorien','2026-11-27 15:01:24');
INSERT INTO "_schema_migrations" VALUES('002_payment_invoice_dates','Wertstellungs- und Rechnungsdatum trennen (Spec 006)','2026-11-27 15:01:24');
INSERT INTO "_schema_migrations" VALUES('003_private_columns','Spalten für Privatauslagen (Spec 008)','2026-11-27 15:01:24');
INSERT INTO "_schema_migrations" VALUES('004_ledger_accounts','Buchungskonten je Kategorie (Spec 010)','2026-11-27 15:01:24');
INSERT INTO "_schema_migrations" VALUES('005_vat_classifications','Umsatzsteuer-Klassifikation (Spec 012)','2026-11-27 15:01:24');
INSERT INTO "_schema_migrations" VALUES('006_entertainment_fields','Bewirtungsaufwendungen & Vorsteuerstatus (Spec 018)','2026-11-27 15:01:24');
INSERT INTO "_schema_migrations" VALUES('007_category_eur_key','Fachlicher EÜR-Schlüssel für Kategorien (Spec 018)','2026-11-27 15:01:24');
INSERT INTO "_schema_migrations" VALUES('008_soft_delete','Soft-Delete Unterstützung für Ausgaben, Einnahmen und Privatvorgänge (Spec 016)','2026-11-27 15:01:24');
INSERT INTO "_schema_migrations" VALUES('009_invoice_number','Optionale Rechnungsnummer (Spec 025)','2026-11-27 15:01:24');
INSERT INTO "_schema_migrations" VALUES('010_income_account','Zahlungskonto für Einnahmen (Spec 029)','2026-11-27 15:01:24');
INSERT INTO "_schema_migrations" VALUES('011_booking_decisions','Entscheidungsnachweise (Spec 023)','2026-11-27 15:01:24');
