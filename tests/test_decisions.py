import json
import sqlite3
from contextlib import closing
from pathlib import Path

from tests.cli_test_base import BaseCLITestCase


class DecisionTestCase(BaseCLITestCase):
    def explain(self, kind="expense"):
        return json.loads(self.run_cli(["explain", kind, "1", "--json"], check=True).stdout)

    def test_expense_decision_lifecycle(self):
        added = self.add_expense(
            extra_args=[
                "--reasoning",
                " Nur für den Auftrag ",
                "--assumption",
                "Betriebliche Nutzung",
            ]
        )
        self.assertEqual(added.returncode, 0, added.stderr)
        initial = self.explain()
        self.assertEqual(initial["status"], "current")
        self.assertEqual(initial["booking"]["reasoning"], "Nur für den Auftrag")
        self.assertEqual(initial["booking"]["assumptions"], ["Betriebliche Nutzung"])
        self.run_cli(["update", "expense", "1", "--category", "Telekommunikation"], check=True)
        changed = self.explain()
        self.assertEqual(changed["status"], "stale")
        self.assertEqual(changed["status_reasons"], ["fields_modified"])
        self.assertIn(
            "TestVendor",
            self.run_cli(["incomplete", "list", "--missing", "reasoning"], check=True).stdout,
        )
        self.run_cli(["undo", "--force"], check=True)
        restored = self.explain()
        self.assertEqual(restored["booking"]["category_id"], initial["booking"]["category_id"])
        self.assertEqual(
            restored["latest_decision"]["audit_id"], initial["latest_decision"]["audit_id"]
        )
        self.assertEqual(restored["status"], "current")

    def test_source_change_and_renewal_history(self):
        args = [
            "--reasoning",
            "Leistung laut Auftrag",
            "--assumption",
            " Erste ",
            "--assumption",
            "Zweite",
        ]
        self.assertEqual(self.add_income(extra_args=args, amount="-45").returncode, 0)
        first = self.explain("income")["latest_decision"]
        self.assertEqual(first["booking"]["amount_eur"], -45)
        self.assertEqual(first["assumptions"], ["Erste", "Zweite"])
        self.assertTrue(first["booking"]["_context"]["decision_updated"])
        self.assertEqual(first["booking"]["_context"]["tax_mode"], "small_business")
        self.assertIsNotNone(first["booking"]["_context"]["category_name"])

        def update(*args):
            self.run_cli(["update", "income", "1", *args], check=True)
            return self.explain("income")

        self.assertEqual(update("--notes", "Zuordnung geprüft")["status"], "current")
        self.assertEqual(update("--receipt", "neu.pdf")["status"], "source_changed")
        changed = update("--amount", "-50")
        self.assertEqual(changed["status_reasons"], ["fields_modified", "receipt_modified"])
        self.assertEqual(update("--amount", "-45")["status"], "stale")
        renewed = update("--reasoning", first["reasoning"])
        self.assertEqual(renewed["status_reasons"], [])
        self.assertEqual(renewed["history"], [first])
        self.assertEqual(renewed["latest_decision"]["assumptions"], first["assumptions"])
        self.assertGreater(renewed["latest_decision"]["audit_id"], first["audit_id"])
        self.run_cli(["undo", "--force"], check=True)
        undone = self.explain("income")
        self.assertEqual(undone["latest_decision"], first)
        self.assertEqual(undone["status"], "stale")
        self.assertEqual(undone["history"], [renewed["latest_decision"]])
        self.assertEqual(
            update("--reasoning", "Neu geprüft", "--assumption", " Dritte ")["booking"][
                "assumptions"
            ],
            ["Dritte"],
        )
        self.assertEqual(
            update("--reasoning", "Bestätigt", "--clear-assumptions")["booking"]["assumptions"], []
        )

    def test_transfers_filter_delete_restore_and_purge(self):
        self.run_cli(
            [
                "add",
                "private-withdrawal",
                "--date",
                "2025-02-04",
                "--amount",
                "20",
                "--description",
                "Privater Einkauf",
                "--reasoning",
                "Vom Geschäftskonto bezahlt",
            ],
            check=True,
        )
        self.assertEqual(self.explain("transfer")["status"], "current")
        self.run_cli(
            ["update", "private-transfer", "1", "--description", "Privater Einkauf bar"], check=True
        )
        self.assertEqual(self.explain("transfer")["status_reasons"], ["fields_modified"])
        filters = [
            "incomplete",
            "list",
            "--missing",
            "reasoning-only",
            "--type",
            "transfer",
            "--format",
            "csv",
        ]

        def matching(year):
            return self.parse_csv(self.run_cli([*filters, "--year", str(year)], check=True).stdout)[
                1:
            ]

        self.assertEqual(len(matching(2025)), 1)
        self.assertEqual(matching(2026), [])
        self.run_cli(["delete", "private-transfer", "1", "--force"], check=True)
        self.assertEqual(matching(2025), [])
        self.run_cli(["restore", "1", "--table", "private_transfers"], check=True)
        self.assertEqual(self.explain("transfer")["status"], "stale")
        uuid = self.explain("transfer")["booking"]["uuid"]
        self.run_cli(["delete", "private-transfer", "1", "--force", "--purge"], check=True)
        with closing(sqlite3.connect(self.db_path)) as conn:
            last = conn.execute(
                "SELECT old_data FROM audit_log WHERE record_uuid=? ORDER BY id DESC LIMIT 1",
                (uuid,),
            ).fetchone()
            self.assertEqual(json.loads(last[0])["reasoning"], "Vom Geschäftskonto bezahlt")
        self.run_cli(["undo", "--force"], check=True)
        self.assertEqual(self.explain("transfer")["booking"]["uuid"], uuid)

    def test_incomplete_filter_matrix(self):
        def add(party, *, complete, reasoning):
            args = ["--invoice-date", "2026-01-15"] if complete else []
            if reasoning:
                args += ["--reasoning", "Für das Kundenprojekt"]
            result = self.add_expense(
                vendor=party, account="bank", receipt=party + ".pdf", extra_args=args
            )
            self.assertEqual(result.returncode, 0, result.stderr)

        add("A", complete=True, reasoning=True)
        add("B", complete=False, reasoning=True)
        add("C", complete=True, reasoning=False)
        add("D", complete=False, reasoning=False)
        for flag, names in [
            ("all", {"B", "C", "D"}),
            ("data", {"B", "D"}),
            ("reasoning", {"C", "D"}),
            ("reasoning-only", {"C"}),
        ]:
            rows = self.parse_csv(
                self.run_cli(
                    ["incomplete", "list", "--missing", flag, "--format", "csv"], check=True
                ).stdout
            )[1:]
            self.assertCountEqual([r[4] for r in rows], names)
            for row in rows:
                if row[4] == "D":
                    self.assertIn("invoice_date", row[9])
                    self.assertIn("Begründung fehlt", row[9])

    def test_jsonl_and_csv_rollback_and_duplicate_validation(self):
        args = ["import", "--file", "-", "--format"]
        base = {
            "type": "expense",
            "party": "Hosting",
            "date": "2026-01-01",
            "amount_eur": -25,
            "reasoning": "Betrieb der Website",
            "assumptions": [" Nur betrieblich "],
        }
        line = json.dumps(base)
        self.run_cli([*args, "jsonl", "--dry-run"], input=line, check=True)
        self.assertNotEqual(self.run_cli(["explain", "expense", "1"]).returncode, 0)
        self.run_cli([*args, "jsonl"], input=line, check=True)
        initial = self.explain()
        self.assertEqual(initial["booking"]["assumptions"], ["Nur betrieblich"])
        self.run_cli(
            [*args, "jsonl"],
            input=json.dumps({**base, "reasoning": "Andere Erklärung"}),
            check=True,
        )
        self.assertEqual(initial, self.explain())
        for invalid in (
            {"reasoning": None},
            {"reasoning": "   "},
            {"assumptions": None},
            {"assumptions": "a"},
            {"assumptions": ["  "]},
            {"decision_status": "current"},
            {"sources": []},
            {"decision": {}},
            {"assumptions": [], "reasoning": None},
        ):
            bad = json.dumps({**base, **invalid})
            res = self.run_cli(
                [*args, "jsonl"], input=json.dumps({**base, "party": "Zweiter"}) + "\n" + bad
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("Zeile 2", res.stderr)
        for bad in ('{"a":1,"a":2}', '{"n":NaN}', '{"n":1e1000}', "[]"):
            self.assertNotEqual(self.run_cli([*args, "jsonl"], input=bad).returncode, 0)
        with closing(sqlite3.connect(self.db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0], 1)
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM audit_log WHERE table_name='expenses'"
                ).fetchone()[0],
                1,
            )
        csv_data = "type,party,date,amount_eur,reasoning\nincome,Kunde,2026-01-01,50,\nincome,Auftrag,2026-01-03,120,Leistung erbracht"
        self.run_cli([*args, "csv"], input=csv_data, check=True)
        self.assertEqual(self.explain("income")["status"], "missing")
        self.assertEqual(
            json.loads(self.run_cli(["explain", "income", "2", "--json"], check=True).stdout)[
                "status"
            ],
            "current",
        )
        self.assertNotEqual(
            self.run_cli(
                [*args, "csv"], input="party,date,amount_eur,assumptions\nx,2026-01-01,-12,[]"
            ).returncode,
            0,
        )

    def test_invalid_updates_are_atomic(self):
        self.assertEqual(self.add_expense(extra_args=["--reasoning", "Auftrag"]).returncode, 0)
        initial = self.explain()
        for args in (
            ["--assumption", "A"],
            ["--clear-assumptions"],
            ["--reasoning", " "],
            ["--reasoning", "X", "--assumption", "A", "--clear-assumptions"],
        ):
            self.assertNotEqual(
                self.run_cli(["update", "expense", "1", "--amount", "-24", *args]).returncode, 0
            )
        self.assertEqual(self.explain(), initial)
        # Ein nach der Buchungsänderung auftretender Audit-Fehler muss den Serviceaufruf zurückrollen.
        from euercli.db import get_db_connection
        from euercli.services.expenses import update_expense

        with closing(get_db_connection(self.db_path)) as conn:
            conn.execute(
                "CREATE TEMP TRIGGER broken BEFORE INSERT ON audit_log BEGIN SELECT RAISE(ABORT,'Test'); END"
            )
            with self.assertRaises(sqlite3.IntegrityError):
                update_expense(
                    conn,
                    record_id=1,
                    amount_eur=-99,
                    reasoning="Erneuert",
                    tax_mode="small_business",
                    audit_user="test",
                )
            self.assertFalse(conn.in_transaction)
            self.assertEqual(conn.execute("SELECT amount_eur FROM expenses").fetchone()[0], -10)
        self.assertEqual(self.explain(), initial)

    def test_migrate_and_undo_legacy_record(self):
        from euercli.schema import DECISION_COLUMNS

        # Ein alter Stand mit einem ursprünglichen Audit-Ereignis ohne Nachweisfelder.
        self.db_path = self.root / "legacy.db"
        with closing(sqlite3.connect(self.db_path)) as conn:
            fixture = Path(__file__).parent / "fixtures" / "schema_011.sql"
            conn.executescript(fixture.read_text(encoding="utf-8"))
            for table in ("expenses", "income", "private_transfers"):
                for field in DECISION_COLUMNS:
                    conn.execute(f"ALTER TABLE {table} DROP COLUMN {field}")
            conn.execute("DELETE FROM _schema_migrations WHERE version='011_booking_decisions'")
            conn.execute(
                "INSERT INTO income(uuid,source,amount_eur,payment_date,hash) VALUES('alt','Neu',-49,'2025-12-04','h')"
            )
            old = json.dumps({"uuid": "alt", "source": "Alt", "amount_eur": -49})
            new = json.dumps({"uuid": "alt", "source": "Neu", "amount_eur": -49})
            conn.execute(
                "INSERT INTO audit_log(table_name, record_id, record_uuid, action, old_data, new_data) VALUES('income',1,'alt','UPDATE',?,?)",
                (old, new),
            )
            conn.commit()
        plan = self.run_cli(["init", "--dry-run", "--json"], check=True)
        pending = json.loads(plan.stdout)["pending_migrations"]
        self.assertEqual(pending[0]["id"], "011_booking_decisions")
        self.assertEqual(pending[0]["affected_count"], 1)
        self.run_cli(["init"], check=True)
        missing = self.explain("income")
        self.assertEqual(missing["status"], "missing")
        self.assertIsNone(missing["latest_decision"])
        self.assertEqual(missing["booking"]["amount_eur"], -49)
        self.assertEqual(missing["audit_history"][0]["old_data"], json.loads(old))
        with closing(sqlite3.connect(self.db_path)) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT old_data,new_data FROM audit_log WHERE record_uuid='alt'"
                ).fetchall(),
                [(old, new)],
            )
        self.run_cli(["undo", "--force"], check=True)
        after = self.explain("income")
        self.assertEqual(after["status_reasons"], ["reasoning_missing"])
        self.assertEqual(after["booking"]["source"], "Alt")
        self.assertEqual(after["booking"]["assumptions"], [])
        self.assertEqual(after["booking"]["amount_eur"], -49)
        self.assertEqual(
            after["audit_history"][-1]["new_data"]["undo_of_audit_id"],
            missing["audit_history"][0]["audit_id"],
        )
        self.run_cli(
            ["update", "income", "1", "--reasoning", "Heute als Erlösminderung geprüft"], check=True
        )
        self.assertEqual(self.explain("income")["booking"]["amount_eur"], -49)

    def test_linked_transfer_becomes_stale_on_purge(self):
        self.assertEqual(self.add_expense().returncode, 0)
        self.run_cli(
            [
                "add",
                "private-deposit",
                "--date",
                "2026-01-15",
                "--amount",
                "10",
                "--description",
                "Auslagenerstattung",
                "--related-expense-id",
                "1",
                "--reasoning",
                "Zahlung zur Ausgabe",
            ],
            check=True,
        )
        self.run_cli(["delete", "expense", "1", "--force", "--purge"], check=True)
        report = self.explain("transfer")
        self.assertEqual(report["status"], "stale")
        self.assertIsNone(report["booking"]["related_expense_id"])
        self.assertEqual(report["audit_history"][-1]["old_data"]["related_expense_id"], 1)

    def test_annotation_preserves_historical_entertainment_values(self):
        result = self.add_expense(category="Bewirtungsaufwendungen", amount="-50")
        self.assertEqual(result.returncode, 0, result.stderr)
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute(
                "UPDATE expenses SET amount_eur=50, entertainment_vat_status='needs_review'"
            )
            conn.commit()
        self.run_cli(
            [
                "update",
                "expense",
                "1",
                "--reasoning",
                "Historische Erstattung laut Beleg, fachliche Prüfung offen.",
            ],
            check=True,
        )
        current = self.explain()
        self.assertEqual(current["booking"]["amount_eur"], 50)
        self.assertEqual(current["booking"]["entertainment_vat_status"], "needs_review")
        self.run_cli(["update", "expense", "1", "--notes", "Rückfrage gestellt"], check=True)
        self.assertEqual(self.explain()["latest_decision"], current["latest_decision"])

    def test_incomplete_schema_rejected_before_booking(self):
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute("ALTER TABLE private_transfers DROP COLUMN assumptions")
        added = self.add_expense()
        self.assertNotEqual(added.returncode, 0)
        self.assertIn("private_transfers", added.stderr)
        self.assertIn("assumptions", added.stderr)
        with closing(sqlite3.connect(self.db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0], 0)
