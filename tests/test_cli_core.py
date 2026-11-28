import tomllib
import unittest

from euercli import VERSION
from tests.cli_test_base import BaseCLITestCase


class CLICoreTestCase(BaseCLITestCase):
    def test_version_flag(self) -> None:
        result = self.run_cli(["--version"])

        self.assertEqual(0, result.returncode)
        self.assertEqual(f"{VERSION}\n", result.stdout)

    def test_init_and_list_categories(self):
        result = self.run_cli(["list", "categories"], check=True)
        self.assertIn("Telekommunikation", result.stdout)
        self.assertIn("Arbeitsmittel", result.stdout)

    def test_query_select(self):
        self.add_expense(vendor="QueryTest")
        result = self.run_cli(
            ["query", "SELECT", "id", "vendor", "FROM", "expenses", "LIMIT", "1"],
            check=True,
        )
        rows = self.parse_csv(result.stdout)
        self.assertGreaterEqual(len(rows), 2)
        self.assertIn("vendor", rows[0])

    def test_query_rejects_write(self):
        result = self.run_cli(["query", "UPDATE", "expenses", "SET", "vendor='X'"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Nur SELECT", result.stderr)

    def test_audit_log(self):
        self.add_expense()
        self.run_cli(["update", "expense", "1", "--amount", "-12.00"], check=True)
        self.run_cli(["delete", "expense", "1", "--force"], check=True)

        audit_result = self.run_cli(["audit", "1", "--table", "expenses"], check=True)
        self.assertIn("INSERT", audit_result.stdout)
        self.assertIn("UPDATE", audit_result.stdout)
        self.assertIn("DELETE", audit_result.stdout)

    def test_config_show_when_missing(self):
        result = self.run_cli(["config", "show"], check=True)
        self.assertIn("nicht vorhanden", result.stdout)
        self.assertIn("euer setup", result.stdout)

    def test_setup_writes_config(self):
        receipts_root = self.root / "receipts"
        export_dir = self.root / "exports"
        input_data = f"{receipts_root}\n\n\n\n{export_dir}\n"

        result = self.run_cli(["setup"], input=input_data, check=True)
        self.assertIn("Konfiguration gespeichert", result.stdout)

        config_path = self.expected_config_path()
        content = config_path.read_text(encoding="utf-8")
        config = tomllib.loads(content)
        self.assertEqual(config.get("receipts", {}).get("root"), str(receipts_root))
        self.assertEqual(config.get("receipts", {}).get("year_dir"), "{year}")
        self.assertEqual(config.get("receipts", {}).get("expenses_dir"), "Ausgaben")
        self.assertEqual(config.get("receipts", {}).get("income_dir"), "Einnahmen")
        self.assertEqual(config.get("exports", {}).get("directory"), str(export_dir))
        self.assertEqual(config.get("tax", {}).get("mode"), "small_business")
        self.assertEqual(config.get("accounts", {}).get("private"), ["privat"])

    def test_setup_writes_ledger_accounts(self):
        receipts_root = self.root / "receipts"
        export_dir = self.root / "exports"
        input_data = (
            f"{receipts_root}\n"
            "\n"
            "\n"
            "\n"
            f"{export_dir}\n"
            "\n"
            "\n"
            "\n"
            "j\n"
            "hosting\n"
            "Hosting & Cloud-Dienste\n"
            "9\n"
            "4940\n"
            "n\n"
        )

        result = self.run_cli(["setup"], input=input_data, check=True)
        self.assertIn("Konfiguration gespeichert", result.stdout)

        config = tomllib.loads(self.expected_config_path().read_text(encoding="utf-8"))
        self.assertEqual(len(config.get("ledger_accounts", [])), 1)
        self.assertEqual(config["ledger_accounts"][0]["key"], "hosting")
        self.assertEqual(config["ledger_accounts"][0]["account_number"], "4940")

    def test_list_ledger_accounts(self):
        self.write_config(
            """
[[ledger_accounts]]
key = "hosting"
name = "Hosting & Cloud-Dienste"
category = "Laufende EDV-Kosten"
account_number = "4940"

[[ledger_accounts]]
key = "saas"
name = "Software / SaaS-Abos"
category = "Laufende EDV-Kosten"
""".strip()
            + "\n"
        )

        result = self.run_cli(["list", "ledger-accounts"], check=True)
        self.assertIn("Kontenrahmen", result.stdout)
        self.assertIn("Laufende EDV-Kosten", result.stdout)
        self.assertIn("hosting", result.stdout)
        self.assertIn("4940", result.stdout)

    def test_setup_set_accounts_private(self):
        result = self.run_cli(
            ["setup", "--set", "accounts.private", "privat, Sparkasse Kreditkarte"],
            check=True,
        )
        self.assertIn("Konfiguration gespeichert", result.stdout)

        config_path = self.expected_config_path()
        config = tomllib.loads(config_path.read_text(encoding="utf-8"))
        self.assertEqual(
            config.get("accounts", {}).get("private"),
            ["privat", "Sparkasse Kreditkarte"],
        )

    def test_setup_set_receipt_root_normalizes_quotes_and_home(self):
        result = self.run_cli(
            ["setup", "--set", "receipts.root", "'~/Buchhaltung'"],
            check=True,
        )
        self.assertIn("Konfiguration gespeichert", result.stdout)

        config = tomllib.loads(self.expected_config_path().read_text(encoding="utf-8"))
        self.assertEqual(
            config.get("receipts", {}).get("root"),
            str(self.home / "Buchhaltung"),
        )

    def test_setup_set_receipt_year_dir_validates_pattern(self):
        result = self.run_cli(
            ["setup", "--set", "receipts.year_dir", "Buchhaltung {year}"],
            check=True,
        )
        self.assertIn("Konfiguration gespeichert", result.stdout)

        config = tomllib.loads(self.expected_config_path().read_text(encoding="utf-8"))
        self.assertEqual(config.get("receipts", {}).get("year_dir"), "Buchhaltung {year}")

        invalid = self.run_cli(["setup", "--set", "receipts.year_dir", "Buchhaltung"])
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn("{year}", invalid.stderr)

        empty = self.run_cli(["setup", "--set", "receipts.year_dir", ""])
        self.assertNotEqual(empty.returncode, 0)
        self.assertIn("darf nicht leer sein", empty.stderr)

    def test_setup_writes_tax_mode_standard(self):
        receipts_root = self.root / "receipts"
        export_dir = self.root / "exports"
        input_data = f"{receipts_root}\n\n\n\n{export_dir}\nstandard\n"

        self.run_cli(["setup"], input=input_data, check=True)

        config_path = self.expected_config_path()
        content = config_path.read_text(encoding="utf-8")
        config = tomllib.loads(content)
        self.assertEqual(config.get("tax", {}).get("mode"), "standard")

    def test_incomplete_list_from_bookings(self):
        self.run_cli(
            [
                "add",
                "expense",
                "--date",
                "2026-01-10",
                "--vendor",
                "Vendor A",
                "--amount",
                "-20.00",
            ],
            check=True,
        )

        incomplete_result = self.run_cli(["incomplete", "list", "--format", "csv"], check=True)
        rows = self.parse_csv(incomplete_result.stdout)
        self.assertEqual(len(rows), 2)
        self.assertIn("category", incomplete_result.stdout)
        self.assertIn("receipt", incomplete_result.stdout)
        self.assertIn("account", incomplete_result.stdout)

    def test_incomplete_list_income_account(self):
        # 1. Paid income without account -> missing account
        self.run_cli(
            [
                "add",
                "income",
                "--date",
                "2026-01-10",
                "--source",
                "Kunde Paid",
                "--amount",
                "100.00",
                "--category",
                "Umsatzsteuerpflichtige Betriebseinnahmen",
                "--receipt",
                "rec.pdf",
            ],
            check=True,
        )
        # 2. Unpaid invoice income without account -> does NOT miss account
        self.run_cli(
            [
                "add",
                "income",
                "--invoice-date",
                "2026-01-12",
                "--source",
                "Kunde Unpaid",
                "--amount",
                "200.00",
                "--category",
                "Umsatzsteuerpflichtige Betriebseinnahmen",
                "--receipt",
                "rec.pdf",
            ],
            check=True,
        )
        # 3. Paid income WITH account -> does NOT miss account
        self.run_cli(
            [
                "add",
                "income",
                "--date",
                "2026-01-15",
                "--invoice-date",
                "2026-01-15",
                "--source",
                "Kunde With Acc",
                "--amount",
                "300.00",
                "--category",
                "Umsatzsteuerpflichtige Betriebseinnahmen",
                "--receipt",
                "rec.pdf",
                "--account",
                "n26",
            ],
            check=True,
        )

        res = self.run_cli(["incomplete", "list", "--format", "csv"], check=True)
        rows = self.parse_csv(res.stdout)
        # Row 1 is header
        # Kunde Paid should be incomplete with "account"
        paid_row = next(r for r in rows if r[4] == "Kunde Paid")
        self.assertIn("account", paid_row[9])

        # Kunde Unpaid has payment_date missing, but NOT account missing
        unpaid_row = next(r for r in rows if r[4] == "Kunde Unpaid")
        self.assertIn("payment_date", unpaid_row[9])
        self.assertNotIn("account", unpaid_row[9])

        # Alle Buchungsdaten sind vollständig, die Begründung fehlt.
        with_acc_rows = [r for r in rows if r[4] == "Kunde With Acc"]
        self.assertEqual([row[9] for row in with_acc_rows], ["reasoning (Begründung fehlt)"])

    def test_schema_preflight_blocks_command_when_pending_migrations(self):
        import sqlite3

        from euercli.migrations import MIGRATIONS
        from euercli.schema import SCHEMA

        # Set up a database with schema 009 (missing account in income)
        self.db_path.unlink()
        with sqlite3.connect(self.db_path) as conn:
            from euercli.migrations import init_migration_table

            init_migration_table(conn)
            conn.executescript(
                SCHEMA.replace("    account TEXT,\n", "").replace(
                    "CREATE INDEX IF NOT EXISTS idx_income_account ON income(account);\n", ""
                )
            )
            for i in range(1, 10):
                m = next(m for m in MIGRATIONS if m.id.startswith(f"{i:03d}"))
                conn.execute(
                    "INSERT OR REPLACE INTO _schema_migrations (version, name) VALUES (?, ?)",
                    (m.id, m.name),
                )

        conn.close()
        res = self.run_cli(["list", "income"])
        self.assertNotEqual(res.returncode, 0)
        self.assertIn(
            f"Schemastand '009_invoice_number', erforderlich ist '{MIGRATIONS[-1].id}'", res.stderr
        )
        self.assertIn("Bitte 'euer init' ausführen", res.stderr)

        # After running euer init, migrations are applied and the command works
        self.run_cli(["init"], check=True)
        res_after = self.run_cli(["list", "income"], check=True)
        self.assertIn("Keine Einnahmen gefunden.", res_after.stdout)

    def test_schema_preflight_rejects_unknown_and_incomplete_history(self):
        import sqlite3

        for mutation, expected in (
            (
                "INSERT INTO _schema_migrations(version, name) VALUES ('011_future', 'future')",
                "Unbekannte",
            ),
            (
                "DELETE FROM _schema_migrations WHERE version = '005_vat_classifications'",
                "lückenhafte",
            ),
        ):
            with self.subTest(expected=expected):
                with sqlite3.connect(self.db_path) as conn:
                    before = conn.execute("SELECT version, name FROM _schema_migrations").fetchall()
                    conn.execute(mutation)
                conn.close()
                result = self.add_income(account="bank")
                self.assertEqual(result.returncode, 1)
                self.assertIn(expected, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                with sqlite3.connect(self.db_path) as conn:
                    self.assertEqual(conn.execute("SELECT count(*) FROM income").fetchone()[0], 0)
                    self.assertEqual(
                        conn.execute("SELECT count(*) FROM audit_log").fetchone()[0], 0
                    )
                    conn.execute("DELETE FROM _schema_migrations")
                    conn.executemany(
                        "INSERT INTO _schema_migrations(version, name) VALUES (?, ?)", before
                    )
                conn.close()

    def test_invalid_private_config_is_reported_by_all_affected_commands(self):
        self.add_income(account="bank")
        self.add_expense(account="bank")
        self.write_config('[accounts]\nprivate = "p-giro"\n')
        commands = (
            ["add", "income", "--source", "Kunde", "--amount", "12", "--date", "2026-02-01"],
            ["add", "expense", "--vendor", "Anbieter", "--amount", "-12", "--date", "2026-02-01"],
            ["update", "income", "1", "--account", "bank"],
            ["update", "expense", "1", "--account", "bank"],
            ["import", "--file", "-", "--format", "jsonl"],
            ["reconcile", "private"],
            ["setup"],
        )
        for command in commands:
            with self.subTest(command=command):
                result = self.run_cli(command)
                self.assertEqual(result.returncode, 1)
                self.assertIn("accounts.private", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_empty_private_list_remains_compatible(self):
        self.write_config("[accounts]\nprivate = []\n")
        self.add_income(account="bank").check_returncode()
        inc = self.add_income(source="Privatkunde", account="privat")
        self.assertEqual(inc.returncode, 0, inc.stderr)
        q = self.run_cli(
            ["query", "SELECT is_private_received FROM income WHERE id = 2"], check=True
        )
        self.assertEqual(self.parse_csv(q.stdout)[1][0], "1")
        result = self.run_cli(
            [
                "add",
                "transfer",
                "--from",
                "bank",
                "--to",
                "privat",
                "--amount",
                "10",
                "--date",
                "2026-01-20",
            ]
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("Privatkonto", result.stderr)


if __name__ == "__main__":
    unittest.main()
