import csv
import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path

from tests.cli_test_base import BaseCLITestCase


class CLIImportExportTestCase(BaseCLITestCase):
    def test_private_export_keeps_signed_income_with_source_and_account(self):
        self.add_income(source="Korrektur", amount="-19", account="privat").check_returncode()
        self.run_cli(
            [
                "add",
                "private-deposit",
                "--amount",
                "20",
                "--date",
                "2026-01-12",
                "--description",
                "Einlage",
                "--account",
                "giro",
            ],
            check=True,
        )
        output = self.root / "private-export"
        self.run_cli(["export", "--output", str(output), "--year", "2026"], check=True)
        with (output / "EÜR_2026_PrivateTransfers.csv").open(
            encoding="utf-8-sig", newline=""
        ) as stream:
            rows = list(csv.DictReader(stream))
        self.assertCountEqual(
            [(r["source"], r["Typ"], r["EUR"], r["Konto"]) for r in rows],
            [
                ("direct", "deposit", "20.00", "giro"),
                ("income:1", "withdrawal", "-19.00", "privat"),
            ],
        )

    def test_export_csv(self):
        self.write_config(
            """
[[ledger_accounts]]
key = "hosting"
name = "Hosting & Cloud-Dienste"
category = "Laufende EDV-Kosten"
account_number = "4940"

[[ledger_accounts]]
key = "erloese-19"
name = "Erlöse 19% USt"
category = "Umsatzsteuerpflichtige Betriebseinnahmen"
account_number = "8400"
""".strip()
            + "\n"
        )
        self.add_expense(category=None, ledger_account="hosting")
        self.add_income(category=None, ledger_account="erloese-19")
        self.add_private_deposit()
        export_dir = self.root / "exports"
        export_dir.mkdir()

        result = self.run_cli(
            [
                "export",
                "--year",
                "2026",
                "--format",
                "csv",
                "--output",
                str(export_dir),
            ],
            check=True,
        )
        self.assertIn("Exportiert:", result.stdout)

        exported = [
            line.split("Exportiert: ", 1)[1]
            for line in result.stdout.splitlines()
            if line.startswith("Exportiert: ")
        ]
        self.assertEqual(len(exported), 5)
        exp_file = Path(exported[0])
        inc_file = Path(exported[1])
        private_file = Path(exported[2])
        sache_file = Path(exported[3])
        transfer_file = Path(exported[4])
        self.assertTrue(exp_file.exists())
        self.assertTrue(inc_file.exists())
        self.assertTrue(private_file.exists())
        self.assertTrue(sache_file.exists())
        self.assertTrue(transfer_file.exists())

        exp_header = exp_file.read_text(encoding="utf-8-sig").splitlines()[0]
        inc_header = inc_file.read_text(encoding="utf-8-sig").splitlines()[0]
        private_header = private_file.read_text(encoding="utf-8-sig").splitlines()[0]
        sache_header = sache_file.read_text(encoding="utf-8-sig").splitlines()[0]
        self.assertIn("Belegname", exp_header)
        self.assertIn("Buchungskonto", exp_header)
        self.assertIn("Kontonummer", exp_header)
        self.assertIn("Belegname", inc_header)
        self.assertIn("Konto", inc_header)
        self.assertIn("Buchungskonto", inc_header)
        self.assertIn("Kontonummer", inc_header)
        self.assertIn("Typ", private_header)
        self.assertIn("expense_id", sache_header)

        exp_rows = list(csv.reader(exp_file.read_text(encoding="utf-8-sig").splitlines()))
        inc_rows = list(csv.reader(inc_file.read_text(encoding="utf-8-sig").splitlines()))
        self.assertEqual(exp_rows[1][8], "hosting")
        self.assertEqual(exp_rows[1][9], "4940")
        self.assertEqual(inc_rows[1][7], "")
        self.assertEqual(inc_rows[1][8], "erloese-19")
        self.assertEqual(inc_rows[1][9], "8400")

        for path, booking_type in ((exp_file, "Ausgaben"), (inc_file, "Einnahmen")):
            with self.subTest(booking_type=booking_type):
                imported = self.run_cli(
                    ["import", "--file", str(path), "--format", "csv", "--allow-duplicate"],
                    check=True,
                )
                self.assertIn(f"{booking_type} angelegt: 1", imported.stdout)

        self.assertEqual({row[0] for row in self.list_expenses_csv()[1:]}, {"1", "2"})
        self.assertEqual({row[0] for row in self.list_income_csv()[1:]}, {"1", "2"})

    def test_export_csv_includes_rc_type(self):
        self.add_expense(
            vendor="OpenAI",
            category="Laufende EDV-Kosten",
            amount="-100.00",
            rc="third-country",
        )
        export_dir = self.root / "exports"
        export_dir.mkdir()

        result = self.run_cli(
            [
                "export",
                "--year",
                "2026",
                "--format",
                "csv",
                "--output",
                str(export_dir),
            ],
            check=True,
        )
        exp_file = Path(
            next(
                line.split("Exportiert: ", 1)[1]
                for line in result.stdout.splitlines()
                if line.startswith("Exportiert: ") and "Ausgaben" in line
            )
        )
        rows = list(csv.reader(exp_file.read_text(encoding="utf-8-sig").splitlines()))
        self.assertIn("RC", rows[0])
        self.assertEqual(rows[1][12], "third-country")

    def test_export_csv_all_years_default(self):
        self.add_expense(date="2026-01-15", vendor="Neu")
        self.add_expense(date="2025-12-31", vendor="Alt")
        self.add_income(date="2026-02-01", source="Neu")
        self.add_income(date="2025-12-05", source="Alt")
        self.add_private_deposit(date="2025-12-20", amount="100.00", description="Alt")
        self.add_private_deposit(date="2026-02-20", amount="200.00", description="Neu")
        export_dir = self.root / "exports"
        export_dir.mkdir()

        result = self.run_cli(["export", "--output", str(export_dir)], check=True)
        self.assertIn("Exportiert:", result.stdout)

        exported = [
            line.split("Exportiert: ", 1)[1]
            for line in result.stdout.splitlines()
            if line.startswith("Exportiert: ")
        ]
        self.assertEqual(len(exported), 5)
        exp_file = Path(exported[0])
        inc_file = Path(exported[1])
        private_file = Path(exported[2])
        self.assertTrue(exp_file.exists())
        self.assertTrue(inc_file.exists())
        self.assertTrue(private_file.exists())

        exp_rows = list(csv.reader(exp_file.read_text(encoding="utf-8-sig").splitlines()))
        inc_rows = list(csv.reader(inc_file.read_text(encoding="utf-8-sig").splitlines()))
        private_rows = list(csv.reader(private_file.read_text(encoding="utf-8-sig").splitlines()))

        self.assertEqual(exp_rows[0][-1], "Buchungs-ID")
        self.assertEqual(inc_rows[0][-1], "Buchungs-ID")
        self.assertEqual(
            [(row[1], row[-1]) for row in exp_rows[1:]], [("2025-12-31", "2"), ("2026-01-15", "1")]
        )
        self.assertEqual(
            [(row[1], row[-1]) for row in inc_rows[1:]], [("2025-12-05", "2"), ("2026-02-01", "1")]
        )
        private_dates = {row[1] for row in private_rows[1:]}
        self.assertIn("2025-12-20", private_dates)
        self.assertIn("2026-02-20", private_dates)

    def test_import_accepts_export_headers(self):
        self.write_config(
            """
[[ledger_accounts]]
key = "hosting"
name = "Hosting & Cloud-Dienste"
category = "Arbeitsmittel"
account_number = "4940"
""".strip()
            + "\n"
        )
        import_file = self.root / "import_export_headers.csv"
        import_file.write_text(
            "\n".join(
                [
                    "Belegname,Datum,Lieferant,Kategorie,EUR,Konto,Buchungskonto,"
                    "Kontonummer,Fremdwährung,Bemerkung,RC,Vorsteuer,Umsatzsteuer",
                    "2026-01-10_1und1,2026-01-10,1und1,Arbeitsmittel (51),"
                    "-39.99,Bank,hosting,4940,,Note,eu,0.00,0.00",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        result = self.run_cli(["import", "--file", str(import_file), "--format", "csv"], check=True)
        self.assertIn("Ausgaben angelegt: 1", result.stdout)

        rows = self.list_expenses_csv()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][4], "(52) Arbeitsmittel")
        self.assertEqual(rows[1][3], "1und1")

    def test_import_accepts_vat_classification_fields(self):
        self.run_cli(["setup"], input="\n\n\n\n\nstandard\n", check=True)
        import_file = self.root / "import_vat_fields.csv"
        import_file.write_text(
            "\n".join(
                [
                    "type,date,party,category,amount_eur,vat_rate",
                    "income,2026-01-10,Kunde,Umsatzsteuerpflichtige Betriebseinnahmen,107.00,7%",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        self.run_cli(["import", "--file", str(import_file), "--format", "csv"], check=True)
        query = self.run_cli(
            ["query", "SELECT vat_rate, vat_code, vat_output FROM income WHERE id = 1"],
            check=True,
        )
        rows = self.parse_csv(query.stdout)
        self.assertEqual(rows[1][0], "7.0")
        self.assertEqual(rows[1][1], "output_reduced_7")
        self.assertEqual(rows[1][2], "7.0")

    def test_import_legacy_rc_boolean_requires_jurisdiction(self):
        import_file = self.root / "import_missing_rc_type.csv"
        import_file.write_text(
            "\n".join(
                [
                    "type,date,party,category,amount_eur,rc",
                    "expense,2026-01-10,Vendor A,Arbeitsmittel,-20.00,true",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        result = self.run_cli(["import", "--file", str(import_file), "--format", "csv"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rc_type", result.stderr)

    def test_init_migrates_legacy_rc_columns_to_rc_type(self):
        self.db_path.unlink()
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    uuid TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    eur_line INTEGER,
                    type TEXT NOT NULL CHECK(type IN ('expense', 'income'))
                );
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
                    is_rc INTEGER NOT NULL DEFAULT 0,
                    vat_input REAL,
                    vat_output REAL,
                    is_private_paid INTEGER NOT NULL DEFAULT 0,
                    private_classification TEXT NOT NULL DEFAULT 'none',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    hash TEXT UNIQUE NOT NULL,
                    CHECK(invoice_date IS NOT NULL OR payment_date IS NOT NULL)
                );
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
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    hash TEXT UNIQUE NOT NULL,
                    CHECK(invoice_date IS NOT NULL OR payment_date IS NOT NULL)
                );
                CREATE TABLE audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    table_name TEXT NOT NULL,
                    record_id INTEGER NOT NULL,
                    record_uuid TEXT,
                    action TEXT NOT NULL,
                    old_data TEXT,
                    new_data TEXT,
                    user TEXT NOT NULL DEFAULT 'default'
                );
                """
            )
            conn.execute(
                """INSERT INTO expenses
                   (uuid, payment_date, vendor, amount_eur, is_rc, vat_input,
                    vat_output, hash)
                   VALUES (?, ?, ?, ?, 1, 0.0, 19.0, ?)""",
                (
                    "legacy-rc",
                    "2026-01-15",
                    "Legacy SaaS",
                    -100.0,
                    "legacy-rc-hash",
                ),
            )

        self.run_cli(["init"], check=True)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(expenses)").fetchall()}
            income_columns = {
                row[1] for row in conn.execute("PRAGMA table_info(income)").fetchall()
            }
            rc_type = conn.execute(
                "SELECT rc_type FROM expenses WHERE uuid = ?",
                ("legacy-rc",),
            ).fetchone()[0]
        self.assertIn("rc_type", columns)
        self.assertIn("vat_rate", columns)
        self.assertIn("vat_code", columns)
        self.assertIn("vat_rate", income_columns)
        self.assertIn("vat_code", income_columns)
        self.assertNotIn("is_rc", columns)
        self.assertNotIn("rc_jurisdiction", columns)
        self.assertEqual(rc_type, "unclassified")

    def test_import_missing_required_fails(self):
        import_file = self.root / "import_missing.csv"
        import_file.write_text(
            "\n".join(
                [
                    "type,date,party,category,amount_eur,receipt_name,notes",
                    "expense,2026-01-10,Vendor A,Arbeitsmittel,-20.00,rec1.pdf,Note",
                    ",2026-01-13,Vendor B,Arbeitsmittel,,missing.pdf,",
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        result = self.run_cli(["import", "--file", str(import_file), "--format", "csv"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Pflichtfelder fehlen", result.stderr)

    def test_export_csv_income_with_account(self):
        self.add_income(
            source="Kunde Stripe",
            amount="500.00",
            category="Umsatzsteuerpflichtige Betriebseinnahmen",
            extra_args=["--account", "Stripe"],
        )
        export_dir = self.root / "exports_acc"
        export_dir.mkdir()
        self.run_cli(
            ["export", "--year", "2026", "--format", "csv", "--output", str(export_dir)], check=True
        )
        inc_file = export_dir / "EÜR_2026_Einnahmen.csv"
        inc_rows = list(csv.reader(inc_file.read_text(encoding="utf-8-sig").splitlines()))
        self.assertEqual(inc_rows[1][6], "500.00")
        self.assertEqual(inc_rows[1][7], "stripe")

    def test_import_income_with_account_and_default(self):
        self.write_config("[accounts]\ndefault = 'girokonto'\n")
        import_file = self.root / "import_income_acc.csv"
        import_file.write_text(
            "\n".join(
                [
                    "type,date,party,category,amount_eur,account",
                    "income,2026-02-01,Kunde 1,Umsatzsteuerpflichtige Betriebseinnahmen,100.00,paypal",
                    "income,2026-02-02,Kunde 2,Umsatzsteuerpflichtige Betriebseinnahmen,200.00,",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        self.run_cli(["import", "--file", str(import_file), "--format", "csv"], check=True)
        q1 = self.run_cli(["query", "SELECT account FROM income WHERE id = 1"], check=True)
        self.assertEqual(self.parse_csv(q1.stdout)[1][0], "paypal")
        q2 = self.run_cli(["query", "SELECT account FROM income WHERE id = 2"], check=True)
        self.assertEqual(self.parse_csv(q2.stdout)[1][0], "girokonto")

    def test_import_income_classifies_private_account(self):
        import_file = self.root / "import_income_priv.csv"
        import_file.write_text(
            "\n".join(
                [
                    "type,date,party,category,amount_eur,account",
                    "income,2026-02-01,Kunde 1,Umsatzsteuerpflichtige Betriebseinnahmen,100.00,privat",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        result = self.run_cli(["import", "--file", str(import_file), "--format", "csv"])
        self.assertEqual(result.returncode, 0, result.stderr)
        booking = self.run_cli(
            ["query", "SELECT account, is_private_received, private_classification FROM income"],
            check=True,
        )
        self.assertEqual(self.parse_csv(booking.stdout)[1:], [["privat", "1", "auto"]])

    def test_import_rejects_explicit_unknown_type(self):
        import_file = self.root / "import_transfer.jsonl"
        import_file.write_text(
            '{"type": "unbekannte-buchungsart", "amount_eur": 290.0, "account": "g-n26", "party": "Stripe Payout", "date": "2026-03-01"}\n',
            encoding="utf-8",
        )
        result = self.run_cli(["import", "--file", str(import_file), "--format", "jsonl"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Pflichtfelder fehlen oder Werte sind ungültig", result.stderr)
        self.assertIn("Zeile 1: invalid_type", result.stderr)

        # Ensure no income was created
        q = self.run_cli(["query", "SELECT COUNT(*) FROM income"], check=True)
        self.assertEqual(self.parse_csv(q.stdout)[1][0], "0")

    def test_import_preserves_intra_file_duplicates(self):
        import_file = self.root / "import_duplicates.csv"
        import_file.write_text(
            "\n".join(
                [
                    "type,date,party,category,amount_eur",
                    "expense,2026-03-01,BVG,Arbeitsmittel,-3.50",
                    "expense,2026-03-01,BVG,Arbeitsmittel,-3.50",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        res1 = self.run_cli(["import", "--file", str(import_file), "--format", "csv"], check=True)
        self.assertIn("Ausgaben angelegt: 2", res1.stdout)
        self.assertIn("Duplikate übersprungen: 0", res1.stdout)

        q1 = self.run_cli(["query", "SELECT COUNT(*) FROM expenses"], check=True)
        self.assertEqual(self.parse_csv(q1.stdout)[1][0], "2")

        # Re-importing identical file skips both
        res2 = self.run_cli(["import", "--file", str(import_file), "--format", "csv"], check=True)
        self.assertIn("Ausgaben angelegt: 0", res2.stdout)
        self.assertIn("Duplikate übersprungen: 2", res2.stdout)

    def test_import_allow_duplicate_flag(self):
        import_file = self.root / "import_duplicates.csv"
        import_file.write_text(
            "\n".join(
                [
                    "type,date,party,category,amount_eur",
                    "expense,2026-03-01,BVG,Arbeitsmittel,-3.50",
                    "expense,2026-03-01,BVG,Arbeitsmittel,-3.50",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        res1 = self.run_cli(["import", "--file", str(import_file), "--format", "csv"], check=True)
        self.assertIn("Ausgaben angelegt: 2", res1.stdout)

        # Re-importing with --allow-duplicate imports both again
        res2 = self.run_cli(
            ["import", "--file", str(import_file), "--format", "csv", "--allow-duplicate"],
            check=True,
        )
        self.assertIn("Ausgaben angelegt: 2", res2.stdout)
        self.assertIn("Duplikate übersprungen: 0", res2.stdout)

        q = self.run_cli(["query", "SELECT COUNT(*) FROM expenses"], check=True)
        self.assertEqual(self.parse_csv(q.stdout)[1][0], "4")

    def test_import_retains_unbooked_occurrence_when_partial_match_exists(self):
        # 1 manual booking exists
        res_add = self.add_expense(
            date="2026-03-01",
            vendor="BVG",
            category="Arbeitsmittel",
            amount="-3.50",
        )
        self.assertEqual(res_add.returncode, 0, msg=res_add.stderr)
        import_file = self.root / "import_duplicates.csv"
        import_file.write_text(
            "\n".join(
                [
                    "type,date,party,category,amount_eur",
                    "expense,2026-03-01,BVG,Arbeitsmittel,-3.50",
                    "expense,2026-03-01,BVG,Arbeitsmittel,-3.50",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        res = self.run_cli(["import", "--file", str(import_file), "--format", "csv"], check=True)
        self.assertIn("Ausgaben angelegt: 1", res.stdout)
        self.assertIn("Duplikate übersprungen: 1", res.stdout)

        q = self.run_cli(["query", "SELECT COUNT(*) FROM expenses"], check=True)
        self.assertEqual(self.parse_csv(q.stdout)[1][0], "2")

    def test_import_validation_not_bypassed_by_duplicate_skip(self):
        self.add_income(
            source="Kunde A",
            amount="100.00",
            category="Umsatzsteuerpflichtige Betriebseinnahmen",
            date="2026-02-01",
            extra_args=["--account", "bank"],
        )
        self.write_config("[accounts]\nprivate = ['privat']\n")

        q_inc_before = self.run_cli(["query", "SELECT COUNT(*) FROM income"], check=True)
        self.assertEqual(self.parse_csv(q_inc_before.stdout)[1][0], "1")
        q_audit_before = self.run_cli(["query", "SELECT COUNT(*) FROM audit_log"], check=True)
        count_audit_before = int(self.parse_csv(q_audit_before.stdout)[1][0])

        import_file = self.root / "import_invalid_priv_dup.csv"
        import_file.write_text(
            "\n".join(
                [
                    "type,date,party,category,amount_eur,account,is_private_received,private_classification",
                    "income,2026-02-01,Kunde A,Umsatzsteuerpflichtige Betriebseinnahmen,100.00,bank,1,auto",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        result = self.run_cli(["import", "--file", str(import_file), "--format", "csv"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Zeile 1", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

        q_inc_after = self.run_cli(["query", "SELECT COUNT(*) FROM income"], check=True)
        self.assertEqual(self.parse_csv(q_inc_after.stdout)[1][0], "1")
        q_audit_after = self.run_cli(["query", "SELECT COUNT(*) FROM audit_log"], check=True)
        self.assertEqual(int(self.parse_csv(q_audit_after.stdout)[1][0]), count_audit_before)

    def test_import_different_payment_accounts_not_merged(self):
        import_file1 = self.root / "import_bank.csv"
        import_file1.write_text(
            "\n".join(
                [
                    "type,date,party,category,amount_eur,account",
                    "income,2026-02-01,Kunde,Umsatzsteuerpflichtige Betriebseinnahmen,100.00,bank",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        res1 = self.run_cli(["import", "--file", str(import_file1), "--format", "csv"], check=True)
        self.assertIn("Einnahmen angelegt: 1", res1.stdout)

        import_file2 = self.root / "import_paypal.csv"
        import_file2.write_text(
            "\n".join(
                [
                    "type,date,party,category,amount_eur,account",
                    "income,2026-02-01,Kunde,Umsatzsteuerpflichtige Betriebseinnahmen,100.00,paypal",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        res2 = self.run_cli(["import", "--file", str(import_file2), "--format", "csv"], check=True)
        self.assertIn("Einnahmen angelegt: 1", res2.stdout)
        self.assertIn("Duplikate übersprungen: 0", res2.stdout)

        q = self.run_cli(["query", "SELECT COUNT(*) FROM income"], check=True)
        self.assertEqual(self.parse_csv(q.stdout)[1][0], "2")

    def test_import_ambiguous_account_rolls_back_in_both_row_orders(self):
        self.write_config('[tax]\nmode = "small_business"\n')
        for row_type, add in (("expense", self.add_expense), ("income", self.add_income)):
            amount = "-100.00" if row_type == "expense" else "100.00"
            for account in ("bank", "paypal"):
                result = add(amount=amount, account=account, extra_args=["--allow-duplicate"])
                self.assertEqual(result.returncode, 0, result.stderr)

        def snapshot():
            with closing(sqlite3.connect(self.db_path)) as conn:
                return [
                    conn.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
                    for table in ("expenses", "income", "audit_log")
                ]

        before = snapshot()
        for row_type in ("expense", "income"):
            amount = -100.0 if row_type == "expense" else 100.0
            party = "TestVendor" if row_type == "expense" else "TestClient"
            date = "2026-01-15" if row_type == "expense" else "2026-01-20"
            for accounts in (("", "bank"), ("bank", "")):
                for import_format in ("csv", "jsonl"):
                    for dry_run in (False, True):
                        with self.subTest(
                            type=row_type,
                            accounts=accounts,
                            format=import_format,
                            dry_run=dry_run,
                        ):
                            rows = [
                                {
                                    "type": row_type,
                                    "date": date,
                                    "party": "Neuer Vorgang",
                                    "amount_eur": amount,
                                    "account": "bank",
                                },
                                *[
                                    {
                                        "type": row_type,
                                        "date": date,
                                        "party": party,
                                        "amount_eur": amount,
                                        "account": account,
                                    }
                                    for account in accounts
                                ],
                            ]
                            import_file = self.root / f"ambiguous.{import_format}"
                            if import_format == "csv":
                                with import_file.open("w", newline="", encoding="utf-8") as stream:
                                    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                                    writer.writeheader()
                                    writer.writerows(rows)
                            else:
                                import_file.write_text(
                                    "\n".join(json.dumps(row) for row in rows),
                                    encoding="utf-8",
                                )
                            args = ["import", "--file", str(import_file), "--format", import_format]
                            if dry_run:
                                args.append("--dry-run")
                            result = self.run_cli(args)
                            self.assertEqual(result.returncode, 1, result.stdout)
                            self.assertIn("Mehrdeutige Duplikatzuordnung", result.stderr)
                            self.assertIn("im Import angeben", result.stderr)
                            self.assertNotIn("Traceback", result.stderr)
                            self.assertEqual(snapshot(), before)

    def test_import_prefers_known_account_over_legacy_missing_account(self):
        self.write_config('[tax]\nmode = "small_business"\n')
        for row_type, add in (("expense", self.add_expense), ("income", self.add_income)):
            amount = "-100.00" if row_type == "expense" else "100.00"
            for account in (None, "bank"):
                account_args = {"account": account} if account is not None else {}
                result = add(amount=amount, extra_args=["--allow-duplicate"], **account_args)
                self.assertEqual(result.returncode, 0, result.stderr)

        with closing(sqlite3.connect(self.db_path)) as conn:
            audit_before = conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
        for row_type in ("expense", "income"):
            amount = "-100.00" if row_type == "expense" else "100.00"
            party = "TestVendor" if row_type == "expense" else "TestClient"
            date = "2026-01-15" if row_type == "expense" else "2026-01-20"
            table = "expenses" if row_type == "expense" else "income"
            for accounts in (("bank", "paypal"), ("paypal", "bank")):
                with self.subTest(type=row_type, accounts=accounts):
                    import_file = self.root / "known_accounts.csv"
                    import_file.write_text(
                        "type,date,party,amount_eur,account\n"
                        + "".join(f"{row_type},{date},{party},{amount},{a}\n" for a in accounts),
                        encoding="utf-8",
                    )
                    result = self.run_cli(
                        ["import", "--file", str(import_file), "--format", "csv"],
                        check=True,
                    )
                    self.assertIn("Duplikate übersprungen: 2", result.stdout)
                    with closing(sqlite3.connect(self.db_path)) as conn:
                        self.assertEqual(
                            conn.execute(f"SELECT id, account FROM {table} ORDER BY id").fetchall(),
                            [(1, None), (2, "bank")],
                        )
                        self.assertEqual(
                            conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall(),
                            audit_before,
                        )

    def test_import_default_account_and_duplicate_override(self):
        self.write_config('[tax]\nmode = "small_business"\n')
        for row_type, add in (("expense", self.add_expense), ("income", self.add_income)):
            amount = "-100.00" if row_type == "expense" else "100.00"
            for account in ("bank", "paypal"):
                result = add(amount=amount, account=account, extra_args=["--allow-duplicate"])
                self.assertEqual(result.returncode, 0, result.stderr)
            party = "TestVendor" if row_type == "expense" else "TestClient"
            date = "2026-01-15" if row_type == "expense" else "2026-01-20"
            table = "expenses" if row_type == "expense" else "income"
            import_file = self.root / "default_account.csv"
            import_file.write_text(
                f"type,date,party,amount_eur,account\n{row_type},{date},{party},{amount},\n",
                encoding="utf-8",
            )
            for default, flags, expected_count in (
                (" BANK ", [], 2),
                (None, ["--allow-duplicate"], 3),
                (None, ["--allow-duplicates"], 4),
            ):
                with self.subTest(type=row_type, default=default, flags=flags):
                    config = '[tax]\nmode = "small_business"\n'
                    if default is not None:
                        config += f'[accounts]\ndefault = "{default}"\n'
                    self.write_config(config)
                    result = self.run_cli(
                        ["import", "--file", str(import_file), "--format", "csv", *flags],
                        check=True,
                    )
                    self.assertIn(f"Duplikate übersprungen: {0 if flags else 1}", result.stdout)
                    with closing(sqlite3.connect(self.db_path)) as conn:
                        self.assertEqual(
                            conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],
                            expected_count,
                        )

    def test_import_contradictory_payment_accounts_on_same_invoice_fails(self):
        import_file1 = self.root / "import_inv_bank.csv"
        import_file1.write_text(
            "\n".join(
                [
                    "type,date,party,category,amount_eur,account,invoice_number",
                    "income,2026-02-01,Kunde,Umsatzsteuerpflichtige Betriebseinnahmen,100.00,bank,RE-100",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        self.run_cli(["import", "--file", str(import_file1), "--format", "csv"], check=True)

        import_file2 = self.root / "import_inv_paypal.csv"
        import_file2.write_text(
            "\n".join(
                [
                    "type,date,party,category,amount_eur,account,invoice_number",
                    "income,2026-02-01,Kunde,Umsatzsteuerpflichtige Betriebseinnahmen,100.00,paypal,RE-100",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        with closing(sqlite3.connect(self.db_path)) as conn:
            before = conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall()
        for flags in ([], ["--allow-duplicate"], ["--allow-duplicates"]):
            with self.subTest(flags=flags):
                result = self.run_cli(
                    ["import", "--file", str(import_file2), "--format", "csv", *flags]
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Widersprüchliche Angaben", result.stderr)
                self.assertIn("Prüfbedarf", result.stderr)
                with closing(sqlite3.connect(self.db_path)) as conn:
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM income").fetchone()[0], 1)
                    self.assertEqual(
                        conn.execute("SELECT * FROM audit_log ORDER BY id").fetchall(), before
                    )


if __name__ == "__main__":
    unittest.main()
