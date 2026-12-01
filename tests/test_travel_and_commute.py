"""Tests für Spec 031 (Fahrtkosten Nutzungseinlage) und Spec 032 (Entfernungspauschale)."""

import csv
import io
import json
import sqlite3

from euercli.db import get_db_connection
from euercli.migrations import MIGRATIONS
from euercli.services.commute import resolve_commute_fields
from euercli.services.errors import ValidationError
from euercli.services.expenses import create_expense, update_expense
from tests.cli_test_base import REPO_ROOT, BaseCLITestCase


class TestVehicleUseContribution(BaseCLITestCase):
    """Spec 031: Betriebliche Einzelfahrten mit dem Privatfahrzeug."""

    def test_add_expense_car_default_calculates_amount_and_sets_eigenbeleg(self) -> None:
        receipts_root = self.root / "Belege"
        receipts_root.mkdir()
        self.write_config(f'[receipts]\nroot = "{receipts_root.as_posix()}"\n')

        res = self.run_cli(
            [
                "add",
                "expense",
                "--date",
                "2026-11-10",
                "--km",
                "120",
                "--route",
                "Hamburg – Bremen – Hamburg",
                "--purpose",
                "Kundentermin Acme",
                "--reasoning",
                "Betriebliche Einzelfahrt mit Privat-PKW",
            ],
            check=True,
        )
        self.assertIn("Hamburg – Bremen – Hamburg", res.stdout)
        self.assertIn("Kundentermin Acme", res.stdout)
        self.assertIn("-36,00 EUR", res.stdout)
        self.assertIn("Fahrtkosten:", res.stdout)

        with get_db_connection(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT e.*, c.name AS category_name, c.eur_key
                FROM expenses e
                JOIN categories c ON e.category_id = c.id
                """
            ).fetchone()
            self.assertEqual(row["category_name"], "Fahrtkosten (Nutzungseinlage)")
            self.assertEqual(row["eur_key"], "vehicle_use_contribution")
            self.assertEqual(row["vendor"], "Fahrt: Hamburg – Bremen – Hamburg")
            self.assertEqual(row["amount_eur"], -36.0)
            self.assertEqual(row["trip_distance_km"], 120.0)
            self.assertEqual(row["trip_rate_per_km"], 0.30)
            self.assertEqual(row["trip_vehicle_type"], "car")
            self.assertEqual(row["trip_route"], "Hamburg – Bremen – Hamburg")
            self.assertEqual(row["trip_purpose"], "Kundentermin Acme")
            self.assertEqual(row["is_private_paid"], 1)
            self.assertEqual(row["vat_input"], 0.0)
            self.assertIsNone(row["vat_rate"])
            self.assertEqual(row["rc_type"], "none")
            self.assertIsNone(row["account"])

        # Vollständiger Eigenbeleg darf nicht in incomplete / receipt check erscheinen
        inc = self.run_cli(["incomplete", "list"], check=True)
        self.assertNotIn("#1", inc.stdout)
        self.assertNotIn("Fahrtkosten", inc.stdout)

        rc = self.run_cli(["receipt", "check", "--year", "2026"], check=True)
        self.assertNotIn("Hamburg – Bremen – Hamburg", rc.stdout)

    def test_motorcycle_and_custom_rates_and_validation(self) -> None:
        self.run_cli(
            [
                "add",
                "expense",
                "--date",
                "2026-06-05",
                "--km",
                "50",
                "--vehicle-type",
                "motorcycle",
                "--route",
                "Büro – Kunde – Büro",
                "--purpose",
                "Wartung",
            ],
            check=True,
        )
        custom_res = self.run_cli(
            [
                "add",
                "expense",
                "--date",
                "2026-06-06",
                "--km",
                "100",
                "--vehicle-type",
                "custom",
                "--trip-rate",
                "0.42",
                "--amount",
                "-42.00",
                "--route",
                "Köln – Bonn – Köln",
                "--purpose",
                "Werkstattfahrt Sondervereinbarung",
            ],
            check=True,
        )
        self.assertIn("Fahrtenbuch/Belegsammlung", custom_res.stderr)
        with get_db_connection(self.db_path) as conn:
            rows = conn.execute(
                "SELECT amount_eur, trip_rate_per_km, trip_vehicle_type FROM expenses ORDER BY id"
            ).fetchall()
            self.assertEqual(
                (rows[0]["amount_eur"], rows[0]["trip_rate_per_km"], rows[0]["trip_vehicle_type"]),
                (-10.0, 0.20, "motorcycle"),
            )
            self.assertEqual(
                (rows[1]["amount_eur"], rows[1]["trip_rate_per_km"], rows[1]["trip_vehicle_type"]),
                (-42.0, 0.42, "custom"),
            )

        # Custom ohne --rate schlägt fehl
        bad_no_rate = self.run_cli(
            [
                "add",
                "expense",
                "--date",
                "2026-06-07",
                "--km",
                "10",
                "--vehicle-type",
                "custom",
                "--route",
                "A - B",
                "--purpose",
                "Test",
            ]
        )
        self.assertNotEqual(bad_no_rate.returncode, 0)

        # Abweichendes --amount schlägt fehl
        bad_amount = self.run_cli(
            [
                "add",
                "expense",
                "--date",
                "2026-06-07",
                "--km",
                "10",
                "--amount",
                "-9.00",
                "--route",
                "A - B",
                "--purpose",
                "Test",
            ]
        )
        self.assertNotEqual(bad_amount.returncode, 0)

        # --vat, --rc, Geschäftskonto und --no-private-paid werden abgewiesen
        for extra in (
            ["--vat", "5.00"],
            ["--vat-rate", "19"],
            ["--rc", "eu"],
            ["--account", "girokonto"],
        ):
            res = self.run_cli(
                [
                    "add",
                    "expense",
                    "--date",
                    "2026-06-08",
                    "--km",
                    "10",
                    "--route",
                    "A - B",
                    "--purpose",
                    "Test",
                    *extra,
                ]
            )
            self.assertNotEqual(res.returncode, 0, extra)

    def test_default_account_ignored_and_private_account_allowed(self) -> None:
        self.write_config('[accounts]\ndefault = "girokonto"\nprivate = ["p-giro"]\n')
        self.run_cli(
            [
                "add",
                "expense",
                "--date",
                "2026-07-01",
                "--km",
                "40",
                "--route",
                "Sitz – Notar – Sitz",
                "--purpose",
                "Beurkundung",
            ],
            check=True,
        )
        self.run_cli(
            [
                "add",
                "expense",
                "--date",
                "2026-07-02",
                "--km",
                "20",
                "--route",
                "Sitz – Druckerei – Sitz",
                "--purpose",
                "Probedruck",
                "--account",
                "p-giro",
            ],
            check=True,
        )
        with get_db_connection(self.db_path) as conn:
            rows = conn.execute(
                "SELECT account, is_private_paid FROM expenses ORDER BY id"
            ).fetchall()
            self.assertIsNone(rows[0]["account"])
            self.assertEqual(rows[0]["is_private_paid"], 1)
            self.assertEqual(rows[1]["account"], "p-giro")
            self.assertEqual(rows[1]["is_private_paid"], 1)

    def test_manual_incomplete_record_and_update_expense(self) -> None:
        receipts_root = self.root / "Belege"
        receipts_root.mkdir()
        self.write_config(f'[receipts]\nroot = "{receipts_root.as_posix()}"\n')

        manual_res = self.run_cli(
            [
                "add",
                "expense",
                "--date",
                "2026-08-01",
                "--vendor",
                "Fahrt ohne Details",
                "--category",
                "Fahrtkosten (Nutzungseinlage)",
                "--amount",
                "-15.00",
            ],
            check=True,
        )
        self.assertIn("Eigenbeleg-Angaben", manual_res.stderr)
        inc = self.run_cli(["incomplete", "list"], check=True)
        self.assertIn("Fahrt ohne Details", inc.stdout)
        self.assertIn("trip_distance_km", inc.stdout)
        self.assertIn("trip_route", inc.stdout)

        rc = self.run_cli(["receipt", "check", "--year", "2026"])
        self.assertNotEqual(rc.returncode, 0)
        self.assertIn("Fahrt ohne Details", rc.stdout)

        # Eigenbeleg per update vervollständigen und km ändern
        upd = self.run_cli(
            [
                "update",
                "expense",
                "1",
                "--km",
                "60",
                "--route",
                "Büro – Messe – Büro",
                "--purpose",
                "Messebesuch",
                "--reasoning",
                "Fahrtkosten-Eigenbeleg nacherfasst",
            ],
            check=True,
        )
        self.assertIn("60 km × 0.30 EUR/km", upd.stdout)
        with get_db_connection(self.db_path) as conn:
            self.assertEqual(
                conn.execute("SELECT amount_eur FROM expenses WHERE id = 1").fetchone()[
                    "amount_eur"
                ],
                -18.0,
            )

        inc_after = self.run_cli(["incomplete", "list"], check=True)
        self.assertNotIn("Fahrt ohne Details", inc_after.stdout)

        # update mit --no-private-paid abweisen
        bad_upd = self.run_cli(["update", "expense", "1", "--no-private-paid"])
        self.assertNotEqual(bad_upd.returncode, 0)

    def test_summary_private_summary_vat_report_csv_and_import(self) -> None:
        self.run_cli(
            [
                "add",
                "expense",
                "--date",
                "2026-09-10",
                "--km",
                "100",
                "--route",
                "München – Augsburg – München",
                "--purpose",
                "Kundenworkshop",
            ],
            check=True,
        )
        summary = self.run_cli(["summary", "--year", "2026"], check=True)
        self.assertIn("Fahrtkosten (Nutzungseinlage)", summary.stdout)
        self.assertIn("72", summary.stdout)
        self.assertIn("30.00 EUR", summary.stdout)

        priv = self.run_cli(["private-summary", "--year", "2026"], check=True)
        self.assertIn("30.00 EUR", priv.stdout)

        vat = self.run_cli(["vat-report", "--year", "2026"], check=True)
        self.assertIn("0,00 EUR", vat.stdout)

        csv_list = self.run_cli(
            ["list", "expenses", "--year", "2026", "--format", "csv"], check=True
        )
        rows = self.parse_csv(csv_list.stdout)
        self.assertEqual(rows[0][-1], "Rechnungsnummer")
        self.assertIn("Kilometer", rows[0])
        self.assertIn("Strecke", rows[0])

        # Import mit strukturiertem Eigenbeleg
        csv_file = self.root / "import_trips.csv"
        csv_file.write_text(
            "type,payment_date,party,category,amount_eur,trip_distance_km,trip_rate_per_km,trip_vehicle_type,trip_route,trip_purpose\n"
            "expense,2026-09-15,Steuerberaterfahrt,Fahrtkosten (Nutzungseinlage),-9.00,30,0.30,car,Büro – Kanzlei – Büro,Belegübergabe\n",
            encoding="utf-8",
        )
        imp = self.run_cli(["import", "--file", str(csv_file), "--format", "csv"], check=True)
        self.assertIn("1", imp.stdout)


class TestCommuteAllowance(BaseCLITestCase):
    """Spec 032: Entfernungspauschale (Wohnung – erste Betriebsstätte)."""

    def test_add_and_update_commute_private_car_and_other(self) -> None:
        receipts_root = self.root / "Belege"
        receipts_root.mkdir()
        self.write_config(f'[receipts]\nroot = "{receipts_root.as_posix()}"\n')

        res1 = self.run_cli(
            [
                "add",
                "commute",
                "--date",
                "2026-11-30",
                "--km",
                "18",
                "--days",
                "19",
                "--mode",
                "private-car",
                "--route",
                "Wohnung – Büro Innenstadt",
                "--reasoning",
                "19 Arbeitstage im November 2026 mit Privat-PKW",
            ],
            check=True,
        )
        self.assertIn("Entfernungspauschale: Wohnung – Büro Innenstadt", res1.stdout)
        self.assertIn("-129,96 EUR", res1.stdout)
        self.assertIn("0.38 EUR/km", res1.stdout)

        res2 = self.run_cli(
            [
                "add",
                "commute",
                "--date",
                "2026-10-31",
                "--km",
                "25",
                "--days",
                "20",
                "--mode",
                "other",
                "--route",
                "Wohnung – Coworking",
                "--reasoning",
                "20 Arbeitstage ÖPNV im Oktober 2026",
            ],
            check=True,
        )
        self.assertIn("-190,00 EUR", res2.stdout)

        with get_db_connection(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT e.*, c.name AS category_name, c.eur_key
                FROM expenses e
                JOIN categories c ON e.category_id = c.id
                ORDER BY e.id
                """
            ).fetchall()
            self.assertEqual(
                rows[0]["category_name"], "Entfernungspauschale (Wohnung–Betriebsstätte)"
            )
            self.assertEqual(rows[0]["eur_key"], "commute_allowance")
            self.assertEqual(rows[0]["commute_distance_km"], 18)
            self.assertEqual(rows[0]["commute_days"], 19)
            self.assertEqual(rows[0]["commute_rate_per_km"], 0.38)
            self.assertEqual(rows[0]["commute_mode"], "private_car")
            self.assertEqual(rows[0]["is_private_paid"], 1)
            self.assertEqual(rows[0]["private_classification"], "category_rule")

            self.assertEqual(rows[1]["commute_mode"], "other")
            self.assertEqual(rows[1]["is_private_paid"], 0)
            self.assertEqual(rows[1]["private_classification"], "none")
            self.assertIsNone(rows[1]["account"])

        # private_classification bei other + Privatkonto bleibt (False, 'none') ohne explizites --private-paid
        self.write_config(
            f'[accounts]\nprivate = ["p-giro"]\n[receipts]\nroot = "{receipts_root.as_posix()}"\n'
        )
        self.run_cli(
            [
                "update",
                "expense",
                "2",
                "--account",
                "p-giro",
                "--reasoning",
                "ÖPNV-Ticket von Privatkonto gezahlt, bleibt other ohne Kfz-Einlage",
            ],
            check=True,
        )
        with get_db_connection(self.db_path) as conn:
            other_priv_row = conn.execute(
                "SELECT account, is_private_paid, private_classification FROM expenses WHERE id = 2"
            ).fetchone()
            self.assertEqual(other_priv_row["account"], "p-giro")
            self.assertEqual(other_priv_row["is_private_paid"], 0)
            self.assertEqual(other_priv_row["private_classification"], "none")

        # list income bricht bei gemischter Nutzung nicht ab
        self.run_cli(
            ["add", "income", "--date", "2026-10-01", "--source", "Kunde", "--amount", "100.00"],
            check=True,
        )
        self.run_cli(["list", "income", "--year", "2026"], check=True)

        # update commute
        upd = self.run_cli(
            [
                "update",
                "commute",
                "1",
                "--days",
                "20",
                "--reasoning",
                "Korrektur auf 20 Arbeitstage im November 2026",
            ],
            check=True,
        )
        self.assertIn("-136.80 EUR", upd.stdout)

        # Weder incomplete list noch receipt check melden vollständige Pendel-Einträge
        inc = self.run_cli(["incomplete", "list"], check=True)
        self.assertNotIn("Entfernungspauschale: Wohnung", inc.stdout)
        rc = self.run_cli(["receipt", "check", "--year", "2026"])
        self.assertNotIn("Entfernungspauschale: Wohnung", rc.stdout)

        # private-summary zählt nur private-car (136.80 EUR), nicht other (190.00 EUR)
        priv = self.run_cli(["private-summary", "--year", "2026"], check=True)
        self.assertIn("136.80 EUR", priv.stdout)
        self.assertNotIn("190.00 EUR", priv.stdout)

    def test_commute_rejects_pre_2026_and_post_2026_and_bad_inputs(self) -> None:
        for bad_date in ("2025-12-31", "2027-01-15"):
            res = self.run_cli(
                [
                    "add",
                    "commute",
                    "--date",
                    bad_date,
                    "--km",
                    "10",
                    "--days",
                    "10",
                    "--mode",
                    "private-car",
                    "--route",
                    "Wohnung – Büro",
                ]
            )
            self.assertNotEqual(res.returncode, 0, bad_date)

        # 0 km / negative Tage
        for extra in (["--km", "0", "--days", "10"], ["--km", "10", "--days", "0"]):
            res = self.run_cli(
                [
                    "add",
                    "commute",
                    "--date",
                    "2026-05-01",
                    *extra,
                    "--mode",
                    "other",
                    "--route",
                    "Wohnung – Büro",
                ]
            )
            self.assertNotEqual(res.returncode, 0, extra)

        # Sub-Cent-Beträge bei commute abweisen (Spec 032 c4)
        with self.assertRaises(ValidationError) as ctx:
            resolve_commute_fields(
                payment_date="2026-05-01",
                amount_eur=-38.004,
                distance_km=10,
                days=10,
                mode="other",
                route="Wohnung – Büro",
            )
        self.assertEqual(ctx.exception.code, "invalid_commute_cents")

        # Großes Ausgabe-Volumen/Konto über add expense bei Entfernungspauschale abweisen
        for extra in (["--account", "girokonto"], ["--vat", "1.00"], ["--rc", "eu"]):
            res = self.run_cli(
                [
                    "add",
                    "expense",
                    "--date",
                    "2026-05-01",
                    "--vendor",
                    "Entfernungspauschale: Test",
                    "--category",
                    "Entfernungspauschale (Wohnung–Betriebsstätte)",
                    "--amount",
                    "-38.00",
                    *extra,
                ]
            )
            self.assertNotEqual(res.returncode, 0, extra)

        # Jahressummen-Plausibilität commute_days (> 250 Warnung, > 366 Fehler)
        warn_days = self.run_cli(
            [
                "add",
                "commute",
                "--date",
                "2026-06-30",
                "--km",
                "10",
                "--days",
                "200",
                "--mode",
                "private-car",
                "--route",
                "Wohnung – Büro",
            ],
            check=True,
        )
        self.assertEqual(warn_days.returncode, 0)
        warn_days_2 = self.run_cli(
            [
                "add",
                "commute",
                "--date",
                "2026-07-31",
                "--km",
                "10",
                "--days",
                "60",
                "--mode",
                "private-car",
                "--route",
                "Wohnung – Büro",
            ],
            check=True,
        )
        self.assertIn("260 Tage", warn_days_2.stderr)

        err_days = self.run_cli(
            [
                "add",
                "commute",
                "--date",
                "2026-08-31",
                "--km",
                "10",
                "--days",
                "110",
                "--mode",
                "private-car",
                "--route",
                "Wohnung – Büro",
            ]
        )
        self.assertNotEqual(err_days.returncode, 0)
        self.assertIn("366", err_days.stderr)

    def test_commute_4500_eur_annual_cap_for_other_in_summary(self) -> None:
        # 50 km * 250 Tage * 0.38 = 4750.00 EUR (250.00 EUR über 4.500-EUR-Deckel)
        add_other = self.run_cli(
            [
                "add",
                "commute",
                "--date",
                "2026-11-20",
                "--km",
                "50",
                "--days",
                "250",
                "--mode",
                "other",
                "--route",
                "Wohnung – Büro (Bahn)",
            ],
            check=True,
        )
        self.assertIn("4500.00 EUR", add_other.stderr + add_other.stdout)

        # Zusätzliche Privat-PKW-Fahrt bleibt ungedeckelt: 20 km * 10 Tage * 0.38 = 76.00 EUR
        self.run_cli(
            [
                "add",
                "commute",
                "--date",
                "2026-11-21",
                "--km",
                "20",
                "--days",
                "10",
                "--mode",
                "private-car",
                "--route",
                "Wohnung – Büro (PKW)",
            ],
            check=True,
        )

        summary = self.run_cli(["summary", "--year", "2026"], check=True)
        # Zeile 74 wirksamer Ansatz: 4500.00 + 76.00 = 4576.00; Rohbetrag: -4826.00; Überhang: 250.00
        self.assertIn("-4576.00 EUR", summary.stdout)
        self.assertIn("erfasst vor Deckelung", summary.stdout)
        self.assertIn("-4826.00 EUR", summary.stdout)
        self.assertIn("250.00 EUR", summary.stdout)
        self.assertIn("4.500 EUR Deckel", summary.stdout)

    def test_commute_import_and_export(self) -> None:
        csv_file = self.root / "import_commute.csv"
        csv_file.write_text(
            "type,payment_date,party,category,amount_eur,commute_distance_km,commute_days,commute_rate_per_km,commute_mode,commute_route\n"
            "expense,2026-04-30,Entfernungspauschale: Wohnort – Studio,Entfernungspauschale (Wohnung–Betriebsstätte),-76.00,10,20,0.38,private-car,Wohnort – Studio\n",
            encoding="utf-8",
        )
        self.run_cli(["import", "--file", str(csv_file), "--format", "csv"], check=True)

        export_dir = self.root / "out"
        self.run_cli(
            ["export", "--year", "2026", "--format", "csv", "--output", str(export_dir)], check=True
        )
        ausgaben_csv = export_dir / "EÜR_2026_Ausgaben.csv"
        self.assertTrue(ausgaben_csv.exists())
        rows = list(csv.reader(io.StringIO(ausgaben_csv.read_text(encoding="utf-8"))))
        self.assertIn("Entfernung (km)", rows[0])
        self.assertIn("Fortbewegungsart", rows[0])


class TestMigrations013And014(BaseCLITestCase):
    """Prüft nahtloses Upgrade von Schema 011 auf 014 mit bestehenden Nutzungseinlagen."""

    def test_upgrade_from_011_preserves_existing_vehicle_use(self) -> None:
        fixture = REPO_ROOT / "tests" / "fixtures" / "schema_011.sql"
        db_legacy = self.root / "legacy_011.db"
        conn = sqlite3.connect(db_legacy)
        conn.row_factory = sqlite3.Row
        try:
            conn.executescript(fixture.read_text(encoding="utf-8"))
            cat_row = conn.execute(
                "SELECT id FROM categories WHERE eur_key = 'vehicle_use_contribution'"
            ).fetchone()
            if cat_row is None:
                conn.execute(
                    "INSERT INTO categories (uuid, name, eur_line, eur_key, type) "
                    "VALUES ('cat-vehicle-011', 'Fahrtkosten (Nutzungseinlage)', 72, 'vehicle_use_contribution', 'expense')"
                )
                cat_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            else:
                cat_id = cat_row["id"]
            conn.execute(
                """
                INSERT INTO expenses (
                    uuid, payment_date, vendor, category_id, amount_eur, is_private_paid, hash,
                    reasoning, decision_status, decision_status_reasons
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'current', '[]')
                """,
                (
                    "legacy-trip-1",
                    "2026-02-01",
                    "Alte Fahrt",
                    cat_id,
                    -24.0,
                    1,
                    "hash-legacy-1",
                    "Altbuchung",
                ),
            )
            conn.commit()
        finally:
            conn.close()

        self.db_path = db_legacy
        plan = json.loads(self.run_cli(["init", "--dry-run", "--json"], check=True).stdout)
        self.assertEqual(
            [m["id"] for m in plan["pending_migrations"]],
            ["012_account_movements", "013_vehicle_use_fields", "014_commute_allowance_fields"],
        )
        self.run_cli(["init"], check=True)

        conn = sqlite3.connect(db_legacy)
        conn.row_factory = sqlite3.Row
        try:
            plan_after = json.loads(
                self.run_cli(["init", "--dry-run", "--json"], check=True).stdout
            )
            self.assertEqual(plan_after["pending_migrations"], [])
            latest = conn.execute(
                "SELECT version FROM _schema_migrations ORDER BY version DESC LIMIT 1"
            ).fetchone()[0]
            self.assertEqual(latest, MIGRATIONS[-1].id)

            old_row = conn.execute("SELECT * FROM expenses WHERE uuid = 'legacy-trip-1'").fetchone()
            self.assertEqual(old_row["amount_eur"], -24.0)
            self.assertIsNone(old_row["trip_distance_km"])

            commute_cat = conn.execute(
                "SELECT name, eur_line, eur_key FROM categories WHERE eur_key = 'commute_allowance'"
            ).fetchone()
            self.assertIsNotNone(commute_cat)
            self.assertEqual(commute_cat["eur_line"], 74)
        finally:
            conn.close()

    def test_update_commute_other_preserves_manual_private_paid(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            exp = create_expense(
                conn,
                payment_date="2026-06-30",
                commute_distance_km=15,
                commute_days=10,
                commute_mode="other",
                commute_route="Wohnung – Büro",
                private_paid=True,
                reasoning="Manuell als privat markiert",
            )
            self.assertTrue(exp.is_private_paid)
            self.assertEqual(exp.private_classification, "manual")

            updated = update_expense(
                conn,
                record_id=exp.id,
                commute_days=12,
                tax_mode="standard",
                audit_user="test",
                reasoning="Korrektur auf 12 Arbeitstage",
            )
            self.assertTrue(updated.is_private_paid)
            self.assertEqual(updated.private_classification, "manual")
            self.assertAlmostEqual(updated.amount_eur, -68.40, places=2)

            cleared = update_expense(
                conn,
                record_id=exp.id,
                private_paid=False,
                tax_mode="standard",
                audit_user="test",
                reasoning="Manuelle Privatmarkierung aufgehoben",
            )
            self.assertFalse(cleared.is_private_paid)
            self.assertEqual(cleared.private_classification, "none")
        finally:
            conn.close()

    def test_default_vendor_is_trimmed_for_long_routes(self):
        long_route = "München Hauptbahnhof – " + ("Zwischenstopp – " * 12) + "Hamburg"
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            trip = create_expense(
                conn,
                payment_date="2026-07-10",
                trip_distance_km=100.0,
                trip_route=long_route,
                trip_purpose="Kundentermin",
                reasoning="Dienstfahrt mit langer Streckenbeschreibung",
            )
            self.assertLessEqual(len(trip.vendor), 120)
            self.assertTrue(trip.vendor.startswith("Fahrt: "))
            self.assertTrue(trip.vendor.endswith("…"))

            commute = create_expense(
                conn,
                payment_date="2026-07-31",
                commute_distance_km=10,
                commute_days=5,
                commute_mode="private_car",
                commute_route=long_route,
                reasoning="Pendelstrecke mit langer Beschreibung",
            )
            self.assertLessEqual(len(commute.vendor), 120)
            self.assertTrue(commute.vendor.startswith("Entfernungspauschale: "))
            self.assertTrue(commute.vendor.endswith("…"))
        finally:
            conn.close()
