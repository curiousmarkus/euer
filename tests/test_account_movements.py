"""Öffentlicher Core-Abnahmevertrag für Spec 030."""

import csv
import io
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID

from tests.cli_test_base import BaseCLITestCase


class AccountMovementsTest(BaseCLITestCase):
    def command(self, *args):
        return self.run_cli(list(args), check=True).stdout

    def count(self, table):
        return int(self.parse_csv(self.command("query", f"SELECT COUNT(*) FROM {table}"))[1][0])

    def transfers(self, year="2026"):
        output = self.command("list", "transfers", "--year", year, "--format", "csv")
        return list(csv.DictReader(io.StringIO(output)))

    def reconcile(self, account, *args):
        return json.loads(self.command("reconcile", "account", account, "--format", "json", *args))

    def import_rows(self, *rows, flags=(), check=True):
        return self.run_cli(
            ["import", "--file", "-", "--format", "jsonl", *flags],
            input="\n".join(json.dumps(row) for row in rows),
            check=check,
        )

    def private_rows(self, year="2026"):
        return list(
            csv.DictReader(
                io.StringIO(
                    self.command("list", "private-transfers", "--year", year, "--format", "csv")
                )
            )
        )

    def test_provider_payout_counts_fee_once(self):
        self.command(
            "add",
            "income",
            "--date",
            "2026-03-01",
            "--amount",
            "1000",
            "--source",
            "Kunde",
            "--account",
            "stripe",
        )
        self.command(
            "add",
            "expense",
            "--date",
            "2026-03-01",
            "--amount",
            "-29",
            "--vendor",
            "Gesonderte Auszahlungsgebühr",
            "--account",
            "stripe",
        )
        self.command(
            "add",
            "transfer",
            "--from",
            " STRIPE ",
            "--to",
            "Giro",
            "--amount",
            "971",
            "--date",
            "2026-03-01",
            "--target-date",
            "2026-03-03",
            "--fee-expense-id",
            "1",
            "--reference",
            "po_42",
        )
        summary = self.command("summary", "--year", "2026")
        for label, total in (
            ("GESAMT Ausgaben", "-29"),
            ("GESAMT Einnahmen", "1000"),
            ("GEWINN", "971"),
        ):
            self.assertRegex(summary, rf"{label}[^\n]*\s{total}[.,]00 EUR")
        self.assertEqual((self.count("income"), self.count("expenses")), (1, 1))
        [transfer] = self.transfers()
        self.assertEqual(
            (transfer["source_account"], transfer["target_account"], transfer["status"]),
            ("stripe", "giro", "complete"),
        )
        period = ("--year", "2026", "--month", "3", "--opening-balance", "1000")
        source = self.reconcile("stripe", *period, "--closing-balance", "1000")
        self.assertEqual(source["status"], "matched")
        self.assertEqual(source["movement_eur"], 0)
        for key, value in {"income": 1000, "expenses": -29, "transfer_out": -971}.items():
            self.assertEqual(source["components"][key], value)
        target = self.reconcile("giro", *period, "--closing-balance", "1970")
        self.assertEqual(
            (
                target["status"],
                target["components"]["transfer_in"],
                target["expected_closing_balance"],
                target["difference_eur"],
            ),
            ("mismatch", 971, 1971, -1),
        )
        no_balances = self.reconcile("giro", "--year", "2026")
        self.assertEqual(no_balances["status"], "movements_only")
        self.assertIsNone(no_balances["difference_eur"])

    def test_customer_payment_with_withheld_fee_and_independent_stripe_payout(self):
        self.command(
            "add",
            "income",
            "--source",
            "Kunde",
            "--amount",
            "50",
            "--invoice-date",
            "2026-01-06",
            "--invoice-number",
            "K-50",
            "--receipt",
            "kundenrechnung.pdf",
        )
        self.command("update", "income", "1", "--account", "stripe", "--payment-date", "2026-01-08")
        self.command(
            "add",
            "expense",
            "--vendor",
            "Stripe",
            "--amount",
            "-2",
            "--account",
            "stripe",
            "--date",
            "2026-01-08",
        )
        self.command(
            "update",
            "expense",
            "1",
            "--receipt",
            "stripe-gebuehren.pdf",
            "--invoice-number",
            "S-JAN",
            "--invoice-date",
            "2026-02-05",
        )

        def verify_bookings():
            for kind, amount, number, receipt, invoice_date in (
                ("income", 50, "K-50", "kundenrechnung.pdf", "2026-01-06"),
                ("expense", -2, "S-JAN", "stripe-gebuehren.pdf", "2026-02-05"),
            ):
                booking = json.loads(self.command("explain", kind, "1", "--json"))["booking"]
                self.assertEqual(
                    (
                        booking["amount_eur"],
                        booking["invoice_number"],
                        booking["receipt_name"],
                        booking["invoice_date"],
                        booking["account"],
                        booking["payment_date"],
                    ),
                    (amount, number, receipt, invoice_date, "stripe", "2026-01-08"),
                )
            self.assertEqual((self.count("income"), self.count("expenses")), (1, 1))

        verify_bookings()
        january = self.reconcile(
            "stripe",
            "--year",
            "2026",
            "--month",
            "1",
            "--opening-balance",
            "0",
            "--closing-balance",
            "48",
        )
        self.assertEqual(
            (
                january["status"],
                january["components"]["income"],
                january["components"]["expenses"],
                january["movement_eur"],
            ),
            ("matched", 50, -2, 48),
        )
        self.command(
            "add",
            "transfer",
            "--from",
            "stripe",
            "--to",
            "giro",
            "--amount",
            "30",
            "--date",
            "2026-02-10",
            "--target-date",
            "2026-02-11",
            "--reference",
            "po_30",
        )
        [payout] = self.transfers()
        self.assertEqual((payout["reference"], payout["fee_expense_id"]), ("po_30", ""))
        for account, start, end, movement in (("stripe", 48, 18, -30), ("giro", 0, 30, 30)):
            report = self.reconcile(
                account,
                "--year",
                "2026",
                "--month",
                "2",
                "--opening-balance",
                str(start),
                "--closing-balance",
                str(end),
            )
            self.assertEqual(
                (
                    report["status"],
                    report["movement_eur"],
                    report["components"]["income"],
                    report["components"]["expenses"],
                ),
                ("matched", movement, 0, 0),
            )
        verify_bookings()

    def test_stripe_partial_payouts_monthly_fee_invoice_and_carried_balance(self):
        activity = [
            ("2026-01-08", 600, -12),
            ("2026-01-19", 400, -18),
            ("2026-02-18", 200, -6),
        ]
        for date, gross, fee in activity:
            self.command(
                "add",
                "income",
                "--source",
                "Kunde",
                "--account",
                "stripe",
                "--amount",
                str(gross),
                "--date",
                date,
            )
            self.command(
                "add",
                "expense",
                "--vendor",
                "Stripe",
                "--account",
                "stripe",
                "--amount",
                str(fee),
                "--date",
                date,
            )

        # Dieselbe Januarrechnung belegt zwei bereits belastete Gebühren.
        for expense_id in ("1", "2"):
            self.command(
                "update",
                "expense",
                expense_id,
                "--receipt",
                "stripe-januar.pdf",
                "--invoice-number",
                "JAN-26",
                "--invoice-date",
                "2026-02-05",
            )
        rows = self.command(
            "query",
            "SELECT payment_date, amount_eur FROM expenses "
            "WHERE receipt_name='stripe-januar.pdf' AND invoice_number='JAN-26' "
            "AND invoice_date='2026-02-05' ORDER BY payment_date",
        )
        self.assertEqual(
            [(day, float(value)) for day, value in self.parse_csv(rows)[1:]],
            [("2026-01-08", -12), ("2026-01-19", -18)],
        )

        for ref, debit, credit, amount in (
            ("po_first", "2026-01-12", "2026-01-13", 400),
            ("po_second", "2026-01-22", "2026-01-23", 300),
            ("po_final", "2026-02-28", "2026-03-02", 464),
        ):
            self.command(
                "add",
                "transfer",
                "--from",
                "stripe",
                "--to",
                "giro",
                "--reference",
                ref,
                "--date",
                debit,
                "--target-date",
                credit,
                "--amount",
                str(amount),
            )
        transfers = self.transfers()
        self.assertEqual(len(transfers), 3)
        self.assertTrue(
            all(t["status"] == "complete" and not t["fee_expense_id"] for t in transfers)
        )
        self.assertEqual((self.count("income"), self.count("expenses")), (3, 3))
        for account, month, opening, ending, components in (
            ("stripe", 1, 0, 270, {"income": 1000, "expenses": -30, "transfer_out": -700}),
            ("stripe", 2, 270, 0, {"income": 200, "expenses": -6, "transfer_out": -464}),
            ("giro", 1, 0, 700, {"transfer_in": 700}),
            ("giro", 2, 700, 700, {"transfer_in": 0}),
            ("giro", 3, 700, 1164, {"transfer_in": 464}),
        ):
            with self.subTest(account=account, month=month):
                report = self.reconcile(
                    account,
                    "--year",
                    "2026",
                    "--month",
                    str(month),
                    "--opening-balance",
                    str(opening),
                    "--closing-balance",
                    str(ending),
                )
                self.assertEqual(
                    (report["status"], report["expected_closing_balance"]), ("matched", ending)
                )
                for key, amount in components.items():
                    self.assertEqual(report["components"][key], amount, key)

    def test_second_statement_and_reimport_across_year_boundary(self):
        for first_target in (False, True):
            with self.subTest(first_target=first_target):
                ref = "ziel-zuerst" if first_target else "quelle-zuerst"
                common = {
                    "type": "transfer",
                    "source_account": "stripe",
                    "target_account": "giro",
                    "amount_eur": 52.15,
                    "reference": ref,
                }
                source = {**common, "source_date": "2025-12-31"}
                target = {**common, "target_date": "2026-01-02"}
                first, second = (target, source) if first_target else (source, target)
                self.import_rows(first)
                first_year = "2026" if first_target else "2025"
                pending = next(r for r in self.transfers(first_year) if r["reference"] == ref)
                self.assertEqual(pending["status"], "pending")
                self.assertEqual(pending["source_date" if first_target else "target_date"], "")
                uuid = UUID(pending["uuid"])
                audit_count = self.count("audit_log")
                self.import_rows(second, flags=["--dry-run"])
                self.assertEqual(self.count("audit_log"), audit_count)
                self.import_rows(second)
                self.assertEqual(self.count("audit_log"), audit_count + 1)
                self.import_rows(first, second)
                self.assertEqual(self.count("audit_log"), audit_count + 1)
                for year in ("2025", "2026"):
                    [item] = [r for r in self.transfers(year) if r["reference"] == ref]
                    self.assertEqual(
                        (
                            UUID(item["uuid"]),
                            item["status"],
                            item["source_date"],
                            item["target_date"],
                        ),
                        (uuid, "complete", "2025-12-31", "2026-01-02"),
                    )
        self.assertEqual(self.reconcile("stripe", "--year", "2025")["movement_eur"], -104.30)
        self.assertEqual(self.reconcile("giro", "--year", "2025")["movement_eur"], 0)
        self.assertEqual(self.reconcile("giro", "--year", "2026")["movement_eur"], 104.30)

    def test_portable_csv_resolves_transfer_and_fee_by_uuid(self):
        fee = self.add_expense(account="stripe", amount="-29")
        self.assertEqual(fee.returncode, 0, fee.stderr)
        fee_uuid = json.loads(self.command("explain", "expense", "1", "--json"))["booking"]["uuid"]
        replica = self.root / "mit-gebuehr.db"
        with (
            closing(sqlite3.connect(self.db_path)) as source,
            closing(sqlite3.connect(replica)) as dest,
        ):
            source.backup(dest)
        self.command(
            "add",
            "transfer",
            "--from",
            "stripe",
            "--to",
            "giro",
            "--date",
            "2026-03-01",
            "--target-date",
            "2026-03-04",
            "--amount",
            "971",
            "--reference",
            "po_42",
            "--fee-expense-id",
            "1",
        )
        [original] = self.transfers()
        out = self.root / "export"
        self.command("export", "--year", "2026", "--format", "csv", "--output", str(out))
        path = out / "EÜR_2026_Umbuchungen.csv"
        with path.open(encoding="utf-8-sig", newline="") as stream:
            [row] = csv.DictReader(stream)
        self.assertEqual((row["uuid"], row["fee_expense_uuid"]), (original["uuid"], fee_uuid))
        self.assertFalse(row.get("fee_expense_id"))
        args = ["import", "--format", "csv", "--file", str(path)]

        self.db_path = self.root / "fremde-gebuehr.db"
        self.command("init", "--create")
        fee = self.add_expense(account="stripe", amount="-29")
        self.assertEqual(fee.returncode, 0, fee.stderr)
        before = self.count("audit_log")
        self.assertNotEqual(self.run_cli(args).returncode, 0)
        self.assertEqual((self.transfers(), self.count("audit_log")), ([], before))

        self.db_path = replica
        self.command(
            "add",
            "transfer",
            "--from",
            "kasse",
            "--to",
            "giro",
            "--date",
            "2026-01-01",
            "--amount",
            "15",
        )
        self.command(*args)
        rows = self.transfers()
        self.assertEqual(len(rows), 2)
        [item] = [r for r in rows if r["uuid"] == original["uuid"]]
        self.assertNotEqual(item["id"], original["id"])
        for key in (
            "amount_eur",
            "source_account",
            "target_account",
            "source_date",
            "target_date",
            "reference",
            "fee_expense_id",
            "status",
        ):
            self.assertEqual(item[key], original[key], key)
        before = self.count("audit_log")
        self.command(*args)
        self.assertEqual((self.count("audit_log"), self.count("expenses")), (before, 1))
        self.assertCountEqual(self.transfers(), rows)

    def test_pending_missing_account_and_balance_validation(self):
        self.command(
            "add",
            "transfer",
            "--from",
            "stripe",
            "--to",
            "giro",
            "--date",
            "2025-12-31",
            "--amount",
            "9",
        )
        [transfer] = self.transfers("2025")
        args = ("--year", "2026", "--opening-balance", "-6", "--closing-balance", "-6")
        report = self.reconcile("giro", *args)
        self.assertEqual(
            (report["movement_eur"], report["difference_eur"], report["status"]),
            (0, 0, "needs_review"),
        )
        self.assertIn(
            (transfer["uuid"], "target"),
            [(r["uuid"], r["missing_side"]) for r in report["pending_transfers"]],
        )
        self.command("update", "transfer", transfer["id"], "--target-date", "2026-01-02")
        self.command(
            "add",
            "private-deposit",
            "--amount",
            "10",
            "--description",
            "Konto ungeklärt",
            "--date",
            "2026-01-01",
        )
        report = self.reconcile("giro", *args)
        self.assertEqual(
            (report["movement_eur"], report["difference_eur"], report["status"]),
            (9, -9, "needs_review"),
        )
        self.assertIn(
            ("private_transfers", 1), [(r["table"], r["id"]) for r in report["unassigned"]]
        )
        for flags in (["--opening-balance", "0"], ["--closing-balance", "0"], ["--month", "13"]):
            self.assertNotEqual(
                self.run_cli(["reconcile", "account", "giro", "--year", "2026", *flags]).returncode,
                0,
            )

    def test_invalid_transfer_and_conflicting_batch_are_atomic(self):
        row = {
            "type": "transfer",
            "source_account": "a",
            "target_account": "b",
            "amount_eur": 80,
            "date": "2026-03-02",
            "reference": "po_1",
        }
        self.import_rows(row)
        baseline = self.transfers()
        audit = self.count("audit_log")
        ordinary = {"type": "expense", "party": "Gebühr", "date": "2026-03-04", "amount_eur": -2}
        for changes in (
            {"amount_eur": 81},
            {"source_date": "2026-03-03"},
            {"date": "2026-02-30"},
            {"amount_eur": -80},
            {"amount_eur": 2.001},
            {"target_account": " A "},
            {"target_account": "Privat"},
            {"vat_rate": 19},
            {"uuid": "keine-uuid"},
        ):
            with self.subTest(changes=changes):
                result = self.import_rows(
                    ordinary, {**row, **changes}, flags=["--allow-duplicate"], check=False
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.transfers(), baseline)
                self.assertEqual((self.count("expenses"), self.count("audit_log")), (0, audit))

    def test_csv_alias_and_ambiguous_transfer_identity(self):
        data = (
            "Typ,account,target_account,date,amount_eur\nUmbuchung,STRIPE,Giro,2026-01-12,80.01\n"
        )
        args = ["import", "--file", "-", "--format", "csv"]
        self.run_cli(args, input=data, check=True)
        [first] = self.transfers()
        self.run_cli(args, input=data, check=True)
        self.command(
            "add",
            "transfer",
            "--from",
            "stripe",
            "--to",
            "giro",
            "--amount",
            "80.01",
            "--date",
            "2026-01-15",
        )
        other = next(r for r in self.transfers() if r["id"] != first["id"])
        incoming = {
            "type": "transfer",
            "source_account": "stripe",
            "target_account": "giro",
            "amount_eur": 80.01,
            "target_date": "2026-01-16",
        }
        audit = self.count("audit_log")
        conflict = self.import_rows(incoming, check=False)
        self.assertNotEqual(conflict.returncode, 0)
        for candidate in (first, other):
            self.assertRegex(conflict.stderr, rf"\b{candidate['id']}\b")
        self.assertEqual(self.count("audit_log"), audit)
        self.import_rows({**incoming, "transfer_id": int(first["id"])})
        self.assertEqual(
            {r["id"]: r["status"] for r in self.transfers()},
            {first["id"]: "complete", other["id"]: "pending"},
        )

    def test_fee_lifecycle_and_private_transfer_id_collision(self):
        self.command(
            "add",
            "expense",
            "--vendor",
            "Provider",
            "--date",
            "2026-01-10",
            "--amount",
            "-2",
            "--account",
            "stripe",
        )
        self.command(
            "add",
            "private-deposit",
            "--date",
            "2026-01-10",
            "--amount",
            "55",
            "--description",
            "Einlage",
            "--reasoning",
            "Privater Zuschuss",
        )
        for ref, date in (("A", "2026-01-10"), ("B", "2026-01-11")):
            args = ["--fee-expense-id", "1"] if ref == "A" else []
            self.command(
                "add",
                "transfer",
                "--from",
                "stripe",
                "--to",
                "giro",
                "--amount",
                "100",
                "--date",
                date,
                "--reference",
                ref,
                *args,
            )
        original = self.transfers()
        audit = self.count("audit_log")
        for args in (
            ["update", "transfer", "2", "--fee-expense-id", "1"],
            ["update", "expense", "1", "--account", "giro"],
            ["delete", "expense", "1", "--force"],
            ["delete", "expense", "1", "--purge", "--force"],
        ):
            self.assertNotEqual(self.run_cli(args).returncode, 0)
        self.assertEqual((self.transfers(), self.count("audit_log")), (original, audit))
        self.command("delete", "transfer", "1", "--force")
        self.command("update", "transfer", "2", "--fee-expense-id", "1")
        self.assertNotEqual(
            self.run_cli(["restore", "1", "--table", "internal_transfers"]).returncode, 0
        )
        self.command("undo", "--force")
        self.command("restore", "1", "--table", "internal_transfers")
        self.assertEqual(self.transfers(), original)
        self.assertEqual(
            json.loads(self.command("explain", "transfer", "1", "--json"))["booking"][
                "description"
            ],
            "Einlage",
        )
        self.assertIn("DELETE", self.command("audit", "1", "--table", "internal_transfers"))

    def test_private_income_and_later_deposit_are_distinct(self):
        self.write_config('[tax]\nmode="standard"\n[accounts]\nprivate=["p-giro"]\n')

        def income(party, amount, day):
            self.command(
                "add",
                "income",
                "--source",
                party,
                "--amount",
                amount,
                "--date",
                day,
                "--account",
                "P-Giro",
                "--vat-rate",
                "19",
            )

        income("Kunde", "1190", "2026-03-10")
        income("Korrektur", "-119", "2026-03-12")
        self.command(
            "add",
            "private-deposit",
            "--date",
            "2026-03-14",
            "--amount",
            "1190",
            "--account",
            "giro",
            "--description",
            "Weiterleitung",
        )
        report = json.loads(self.command("explain", "income", "1", "--json"))["booking"]
        self.assertEqual(
            (
                report["account"],
                report["is_private_received"],
                report["private_classification"],
                report["vat_output"],
            ),
            ("p-giro", 1, "auto", 190),
        )
        self.assertEqual((self.count("income"), self.count("private_transfers")), (2, 1))
        rows = self.private_rows()
        self.assertCountEqual(
            [(r["type"], r["source"], float(r["amount_eur"])) for r in rows],
            [
                ("withdrawal", "income:1", 1190),
                ("withdrawal", "income:2", -119),
                ("deposit", "direct", 1190),
            ],
        )
        self.assertRegex(
            self.command("private-summary", "--year", "2026"), r"SALDO[^\n]*\s119[.,]00 EUR"
        )
        giro = self.reconcile("giro", "--year", "2026")
        self.assertEqual(
            (giro["components"]["income"], giro["components"]["deposits"], giro["movement_eur"]),
            (0, 1190, 1190),
        )

    def test_private_summary_preserves_all_four_signed_components(self):
        for result in (
            self.add_private_deposit(amount="100"),
            self.add_private_withdrawal(amount="20"),
            self.add_expense(private_paid=True, amount="-30"),
            self.add_expense(private_paid=True, amount="5", vendor="Erstattung"),
        ):
            self.assertEqual(result.returncode, 0, result.stderr)
        self.command(
            "add",
            "expense",
            "--private-paid",
            "--amount",
            "-77",
            "--vendor",
            "Offene Rechnung",
            "--invoice-date",
            "2026-01-10",
        )
        summary = self.command("private-summary", "--year", "2026")
        self.assertRegex(summary, r"SALDO[^\n]*\s105[.,]00 EUR")
        for amount, party in (("45", "Kunde"), ("-4", "Korrektur")):
            result = self.add_income(account="privat", amount=amount, source=party)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertCountEqual(
            [(r["type"], r["source"], float(r["amount_eur"])) for r in self.private_rows()],
            [
                ("deposit", "direct", 100),
                ("withdrawal", "direct", 20),
                ("deposit", "expense:1", 30),
                ("deposit", "expense:2", -5),
                ("withdrawal", "income:1", 45),
                ("withdrawal", "income:2", -4),
            ],
        )
        summary = self.command("private-summary", "--year", "2026")
        for label, total in (
            ("GESAMT Privateinlagen", 125),
            ("GESAMT Privatentnahmen", 61),
            ("SALDO", 64),
        ):
            self.assertRegex(summary, rf"{label}[^\n]*\s{total}[.,]00 EUR")

    def test_income_csv_reimport_retains_negative_correction_and_classification(self):
        self.write_config('[accounts]\nprivate=["extern"]\n')
        added = self.add_income(account="extern", amount="-19", source="Korrektur", category=None)
        self.assertEqual(added.returncode, 0, added.stderr)
        original = self.private_rows()
        self.assertEqual(
            [(r["source"], float(r["amount_eur"])) for r in original], [("income:1", -19)]
        )
        out = self.root / "export"
        self.command("export", "--year", "2026", "--format", "csv", "--output", str(out))
        path = out / "EÜR_2026_Einnahmen.csv"
        with path.open(encoding="utf-8-sig", newline="") as stream:
            [row] = csv.DictReader(stream)
        self.assertEqual((row["is_private_received"], row["private_classification"]), ("1", "auto"))
        args = ["import", "--file", str(path), "--format", "csv"]
        self.write_config('[accounts]\nprivate=["anderes"]\n')
        audit = self.count("audit_log")
        self.command(*args)
        self.assertEqual(self.private_rows(), original)
        self.assertEqual(
            (self.count("income"), self.count("expenses"), self.count("audit_log")), (1, 0, audit)
        )
        self.db_path = self.root / "andere.db"
        self.command("init", "--create")
        audit = self.count("audit_log")
        self.assertNotEqual(self.run_cli(args).returncode, 0)
        self.assertEqual(
            (self.count("income"), self.count("expenses"), self.count("audit_log")), (0, 0, audit)
        )
        self.write_config('[accounts]\nprivate=["extern"]\n')
        self.command(*args)
        self.assertEqual(self.private_rows(), original)
        self.assertEqual((self.count("income"), self.count("expenses")), (1, 0))

    def test_payment_state_reconcile_and_decision_history(self):
        self.write_config('[accounts]\nprivate=["extern"]\n')
        self.command(
            "add",
            "income",
            "--source",
            "Auftrag",
            "--invoice-date",
            "2025-12-31",
            "--account",
            "extern",
            "--amount",
            "700",
            "--reasoning",
            "Kundenleistung auf Privatkonto",
        )
        self.assertEqual(self.private_rows("2025"), [])
        self.command(
            "update",
            "income",
            "1",
            "--payment-date",
            "2026-01-02",
            "--reasoning",
            "Gutschrift laut Kontoauszug",
        )
        self.assertEqual([r["source"] for r in self.private_rows()], ["income:1"])
        self.write_config('[accounts]\nprivate=["anderes"]\n')

        def explain():
            return json.loads(self.command("explain", "income", "1", "--json"))

        before = explain()
        self.command("reconcile", "private", "--year", "2026", "--dry-run")
        self.assertEqual(explain(), before)
        self.assertEqual([r["source"] for r in self.private_rows()], ["income:1"])
        self.command("reconcile", "private", "--year", "2026")
        after = explain()
        self.assertEqual(
            (
                after["booking"]["is_private_received"],
                after["booking"]["private_classification"],
                after["status"],
            ),
            (0, "none", "stale"),
        )
        self.assertEqual(len(after["audit_history"]), len(before["audit_history"]) + 1)
        self.command("reconcile", "private", "--year", "2026")
        self.assertEqual(explain(), after)
        self.write_config('[accounts]\nprivate=["extern"]\n')
        self.command("update", "income", "1", "--account", "extern")
        self.command("update", "income", "1", "--clear-payment-date")
        self.assertEqual(self.private_rows(), [])
        self.command("undo", "--force")
        self.assertEqual([r["source"] for r in self.private_rows()], ["income:1"])

    def test_forwarding_guard_boundaries_and_mixed_batch_order(self):
        private = {
            "type": "income",
            "party": "Kunde",
            "date": "2026-03-01",
            "amount_eur": 100,
            "account": "privat",
        }
        bank = {**private, "party": "Anderer Auftrag", "account": "giro", "date": "2026-03-08"}
        initial = self.count("audit_log")
        for batch in ((bank, private), (private, bank)):
            failure = self.import_rows(*batch, check=False)
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn("private-deposit", failure.stderr)
            self.assertEqual((self.count("income"), self.count("audit_log")), (0, initial))
        self.import_rows(private)
        for day in ("2026-03-01", "2026-03-08"):
            failure = self.import_rows({**bank, "date": day}, check=False)
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn("private-deposit", failure.stderr)
        approved = self.import_rows(bank, flags=["--allow-duplicate"])
        self.assertIn("private-deposit", approved.stdout + approved.stderr)
        self.import_rows(bank)
        self.import_rows({**bank, "date": "2026-03-09", "party": "Außerhalb"})
        self.import_rows({**bank, "amount_eur": 40, "party": "Teilbetrag"})
        self.assertEqual((self.count("income"), self.count("private_transfers")), (4, 0))

    def test_upgrade_011_preserves_evidence_and_does_not_classify_from_config(self):
        self.db_path = self.root / "legacy011.db"
        self.write_config('[accounts]\nprivate=["altes-konto"]\n')
        fixture = Path(__file__).parent / "fixtures" / "schema_011.sql"
        with closing(sqlite3.connect(self.db_path)) as db:
            db.executescript(fixture.read_text(encoding="utf-8"))
            db.execute("""INSERT INTO income(uuid,source,payment_date,account,amount_eur,hash,reasoning,decision_status,decision_status_reasons)
                       VALUES('i-alt','Erstattung','2025-12-31','altes-konto',-42,'alter-hash','Geprüft','current','[]')""")
            db.execute("""INSERT INTO private_transfers(uuid,date,type,description,amount_eur,hash)
                       VALUES('p-alt','2025-12-31','deposit','Privat',42,'p-hash')""")
            db.execute("""INSERT INTO audit_log(table_name,record_id,record_uuid,action,new_data)
                       VALUES('income',1,'i-alt','INSERT','{"reasoning":"Geprüft"}')""")
            db.commit()
            old_audit = db.execute("SELECT * FROM audit_log").fetchall()
        plan = json.loads(self.command("init", "--dry-run", "--json"))
        self.assertEqual(
            [m["id"] for m in plan["pending_migrations"]],
            ["012_account_movements", "013_vehicle_use_fields", "014_commute_allowance_fields"],
        )
        self.command("init")
        self.command("init")
        with closing(sqlite3.connect(self.db_path)) as db:
            row = db.execute(
                "SELECT uuid,hash,account,amount_eur,reasoning,decision_status,is_private_received,private_classification FROM income"
            ).fetchone()
            self.assertEqual(
                row, ("i-alt", "alter-hash", "altes-konto", -42, "Geprüft", "current", 0, "none")
            )
            self.assertEqual(
                db.execute("SELECT uuid,account FROM private_transfers").fetchall(),
                [("p-alt", None)],
            )
            self.assertEqual(db.execute("SELECT * FROM audit_log").fetchall(), old_audit)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM internal_transfers").fetchone()[0], 0)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE income SET is_private_received=1 WHERE id=1")
