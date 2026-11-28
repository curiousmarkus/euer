import json
import sqlite3
from contextlib import closing

from tests.cli_test_base import BaseCLITestCase


class TransferLifecycleTest(BaseCLITestCase):
    def setUp(self):
        super().setUp()
        result = self.add_expense(account="stripe")
        self.assertEqual(result.returncode, 0, result.stderr)

    def transfer(self):
        self.run_cli(
            [
                "add",
                "transfer",
                "--from",
                "stripe",
                "--to",
                "giro",
                "--date",
                "2026-01-16",
                "--amount",
                "40",
                "--fee-expense-id",
                "1",
            ],
            check=True,
        )

    def rows(self, query):
        with closing(sqlite3.connect(self.db_path)) as db:
            return db.execute(query).fetchall()

    def refused(self, *args):
        before = self.rows("SELECT count(*) FROM audit_log")
        result = self.run_cli(list(args))
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.rows("SELECT count(*) FROM audit_log"), before)

    def test_reconcile_cannot_make_active_fee_private(self):
        self.transfer()
        self.write_config('[accounts]\nprivate=["stripe"]\n')
        for flags in (["--dry-run"], []):
            self.refused("reconcile", "private", *flags)
        self.assertEqual(self.rows("SELECT is_private_paid FROM expenses"), [(0,)])

    def test_undo_checks_config_before_reactivating_transfer(self):
        self.transfer()
        self.run_cli(["delete", "transfer", "1", "--force"], check=True)
        self.write_config('[accounts]\nprivate=["giro"]\n')
        self.refused("undo", "--force")
        self.assertTrue(self.rows("SELECT deleted_at FROM internal_transfers")[0][0])

    def test_undo_of_fee_restore_cannot_hide_active_fee(self):
        self.run_cli(["delete", "expense", "1", "--force"], check=True)
        self.run_cli(["restore", "1", "--table", "expenses"], check=True)
        audit_id = self.rows("SELECT max(id) FROM audit_log")[0][0]
        self.transfer()
        self.refused("undo", "--id", str(audit_id), "--force")
        self.assertEqual(self.rows("SELECT deleted_at FROM expenses"), [(None,)])

    def test_purge_audits_detachment_from_deleted_transfer(self):
        self.transfer()
        self.run_cli(["delete", "transfer", "1", "--force"], check=True)
        self.run_cli(["delete", "expense", "1", "--force", "--purge"], check=True)
        action, old, new = self.rows(
            "SELECT action,old_data,new_data FROM audit_log WHERE table_name='internal_transfers' ORDER BY id DESC LIMIT 1"
        )[0]
        self.assertEqual(
            (action, json.loads(old)["fee_expense_id"], json.loads(new)["fee_expense_id"]),
            ("UPDATE", 1, None),
        )

    def test_transfer_and_balances_reject_unrepresentable_amounts(self):
        for amount in ("1e30", "10.00000000000000000001", "100000000000000.01"):
            with self.subTest(amount=amount):
                self.refused(
                    "add",
                    "transfer",
                    "--from",
                    "stripe",
                    "--to",
                    "bank",
                    "--date",
                    "2026-01-15",
                    "--amount",
                    amount,
                )
                self.refused(
                    "reconcile",
                    "account",
                    "bank",
                    "--year",
                    "2026",
                    "--opening-balance",
                    amount,
                    "--closing-balance",
                    "0",
                )
