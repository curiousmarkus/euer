import json
from uuid import uuid4

from tests.cli_test_base import BaseCLITestCase


class AccountImportReviewTest(BaseCLITestCase):
    def import_rows(self, *rows, check=True):
        return self.run_cli(
            ["import", "--file", "-", "--format", "jsonl"],
            input="\n".join(json.dumps(r) for r in rows),
            check=check,
        )

    def test_conflicting_transfer_identity_and_deleted_reference_rollback(self):
        identifier = str(uuid4())
        row = {
            "type": "transfer",
            "source_account": "stripe",
            "target_account": "giro",
            "amount_eur": 50,
            "source_date": "2026-01-01",
            "reference": "stripe-id",
            "uuid": identifier,
        }
        self.import_rows(row)
        for keys in ({"transfer_id": 1, "uuid": str(uuid4())}, {"uuid": str(uuid4())}):
            failure = self.import_rows({**row, **keys, "target_date": "2026-01-02"}, check=False)
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn("#1", failure.stderr)
        self.run_cli(["delete", "transfer", "1", "--force"], check=True)
        failure = self.import_rows({**row, "uuid": str(uuid4())}, check=False)
        self.assertNotEqual(failure.returncode, 0)
        self.assertIn("#1", failure.stderr)
        result = self.run_cli(
            ["query", "SELECT count(*), count(target_date) FROM internal_transfers"], check=True
        )
        self.assertEqual(self.parse_csv(result.stdout)[1], ["1", "0"])

    def test_single_anonymous_opposite_side_requires_identity(self):
        row = {
            "type": "transfer",
            "source_account": "stripe",
            "target_account": "giro",
            "amount_eur": 15,
        }
        self.import_rows({**row, "source_date": "2026-01-31"})
        failure = self.import_rows({**row, "target_date": "2026-02-02"}, check=False)
        self.assertNotEqual(failure.returncode, 0)
        self.assertIn("#1", failure.stderr)
        self.import_rows({**row, "target_date": "2026-02-02", "transfer_id": 1})

    def test_skipped_historical_income_does_not_become_private_batch_candidate(self):
        historical = {
            "type": "income",
            "date": "2026-01-02",
            "party": "Alt",
            "amount_eur": 80,
            "account": "extern",
        }
        self.import_rows(historical)
        self.write_config('[accounts]\nprivate=["extern"]\n')
        self.import_rows(
            {**historical, "party": "Bank", "account": "giro", "date": "2026-01-03"}, historical
        )
        result = self.run_cli(
            ["query", "SELECT COUNT(*), SUM(is_private_received) FROM income"], check=True
        )
        self.assertEqual(self.parse_csv(result.stdout)[1], ["2", "0"])

    def test_private_classifications_remain_outside_bank_balance_after_config_change(self):
        self.write_config('[accounts]\nprivate=["extern"]\n')
        self.import_rows(
            {
                "type": "income",
                "party": "Kunde",
                "amount_eur": 50,
                "date": "2026-01-02",
                "account": "extern",
            },
            {
                "type": "expense",
                "party": "Lieferant",
                "amount_eur": -6,
                "date": "2026-01-02",
                "account": "extern",
            },
        )
        self.write_config('[accounts]\nprivate=["privat"]\n')
        report = json.loads(
            self.run_cli(
                ["reconcile", "account", "extern", "--year", "2026", "--format", "json"], check=True
            ).stdout
        )
        self.assertEqual(
            (
                report["components"]["income"],
                report["components"]["expenses"],
                report["movement_eur"],
            ),
            (0, 0, 0),
        )
