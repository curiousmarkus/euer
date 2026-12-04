import json
import re
from hashlib import sha256
from pathlib import Path

from tests.cli_test_base import BaseCLITestCase


class ReviewReportTestCase(BaseCLITestCase):
    def report_payload(self, target: Path) -> tuple[str, dict]:
        html = target.read_text(encoding="utf-8")
        match = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(match)
        return html, json.loads(match[1])

    def strip_scripts(self, html: str) -> str:
        return re.sub(r"<script\b[^>]*>.*?</script>", "", html, flags=re.S)

    def test_report_contains_yearly_and_period_values_without_writing_bookings(self):
        receipts = self.root / "belege"
        receipt = receipts / "2026" / "Ausgaben" / "Rechnung.pdf"
        receipt.parent.mkdir(parents=True)
        receipt.write_bytes(b"%PDF-1.4\n")
        configured_output = self.root / "bericht"
        self.write_config(
            f"[receipts]\nroot = {json.dumps(str(receipts))}\n"
            f"[exports]\ndirectory = {json.dumps(str(configured_output))}\n"
        )
        self.add_expense(
            vendor="Leistung", amount="-100.00", rc="third-country", receipt="Rechnung.pdf"
        ).check_returncode()
        self.add_income(source="Kunde", amount="200.00").check_returncode()
        self.add_private_deposit(
            date="2026-02-01", amount="35.00", description="Einlage"
        ).check_returncode()
        due = self.run_cli(
            [
                "add",
                "expense",
                "--invoice-date",
                "2026-01-19",
                "--vendor",
                "Offene Rechnung",
                "--category",
                "Arbeitsmittel",
                "--amount",
                "-40.00",
            ],
            check=True,
        )
        self.assertIn("Ausgabe #2", due.stdout)
        self.add_expense(vendor="Gelöscht", amount="-7.00").check_returncode()
        self.run_cli(["delete", "expense", "3", "--force"], check=True)

        original_db_hash = sha256(self.db_path.read_bytes()).digest()
        result = self.run_cli(
            ["report", "--year", "2026", "--format", "html", "--company", "Musterfirma"],
            check=True,
        )
        target = configured_output / "Pruefbericht_2026.html"
        html, data = self.report_payload(target)
        reported_target = Path(result.stdout.removeprefix("Prüfbericht erstellt: ").strip())
        self.assertEqual(reported_target.resolve(), target.resolve())
        self.assertEqual(original_db_hash, sha256(self.db_path.read_bytes()).digest())
        self.assertEqual(data["company"], "Musterfirma")
        self.assertEqual(
            data["summary"], {"income": 200, "expense": 100, "result": 100, "partial": False}
        )
        self.assertEqual(data["months"][0], {"income": 20000, "expense": -10000, "count": 3})
        self.assertEqual(
            [row["party"] for row in data["entries"]],
            ["Einlage", "Kunde", "Offene Rechnung", "Leistung"],
        )
        pending = data["entries"][2]
        self.assertIsNone(pending["paid"])
        self.assertIn("Wertstellung fehlt", pending["warnings"])
        self.assertEqual(data["entries"][-1]["link"], receipt.resolve().as_uri())
        self.assertEqual(data["private"]["deposits_total"], 35)
        self.assertIn(
            {"line": 52, "kz": 229, "name": "Arbeitsmittel", "amount": 100.0}, data["eurValues"]
        )
        self.assertIn(
            {"line": 108, "kz": 123, "name": "Privateinlagen", "amount": 35.0}, data["eurValues"]
        )
        periods = {
            key: {row["id"]: row for row in value["lines"]}
            for key, value in data["vatPeriods"].items()
        }
        self.assertEqual(periods["m1"]["84"]["basis"], 100)
        self.assertEqual(periods["m1"]["85"]["amount"], 19)
        self.assertEqual(periods["q1"]["83"]["amount"], 19)
        self.assertEqual(periods["q2"]["83"]["amount"], 0)
        self.assertIn("default-src 'none'", html)
        self.assertIn("script-src 'sha256-", html)
        self.assertIn("data:image/svg+xml;base64,", html)

        # Progressive Enhancement: Das vorgerenderte HTML muss ohne <script> vollständig lesbar sein.
        self.assertIn('<html lang="de" class="no-js">', html)
        static_html = self.strip_scripts(html)
        self.assertIn("EÜR 2026", static_html)
        self.assertIn("Musterfirma", static_html)
        self.assertIn("100,00\u00a0€", static_html)
        self.assertIn("200,00\u00a0€", static_html)
        self.assertIn("35,00\u00a0€", static_html)
        self.assertIn("Arbeitsmittel", static_html)
        self.assertIn("Privateinlagen", static_html)
        self.assertIn("Wertstellung fehlt", static_html)
        self.assertIn('<details class="row-details">', static_html)
        self.assertIn(receipt.resolve().as_uri(), static_html)
        self.assertIn("Statische Vorschau ohne JavaScript", static_html)
        for month_idx in range(1, 13):
            self.assertIn(f'data-chart-month="{month_idx}"', static_html)
        # Alle Buchungen erscheinen im statischen Body in neuester Reihenfolge zuerst.
        positions = [
            static_html.index(name) for name in ("Einlage", "Kunde", "Offene Rechnung", "Leistung")
        ]
        self.assertEqual(positions, sorted(positions))

        # Contract-Prüfung: Jede von report.js referenzierte Element-ID existiert im statischen DOM.
        required_ids = (
            "app",
            "data",
            "month-popup",
            "elster-period",
            "elster-vat",
            "buchungen",
            "query",
            "month",
            "type",
            "status",
            "category",
            "account",
            "ledger",
            "rc",
            "sort",
            "matches",
            "reset",
            "screen-rows",
            "print-rows",
            "page-back",
            "page-label",
            "page-next",
        )
        for element_id in required_ids:
            self.assertIn(
                f'id="{element_id}"', html, f"Fehlende DOM-ID für report.js: #{element_id}"
            )

    def test_report_escapes_text_and_only_replaces_file_with_force(self):
        injection = "</script><script>window.injected=true</script>"
        note_injection = '<img src=x onerror="alert(1)">'
        self.add_expense(vendor=injection, notes=note_injection).check_returncode()
        output = self.root / "one" / "two"
        command = ["report", "--year", "2026", "--output", str(output)]
        self.run_cli([*command, "--company", injection], check=True)

        target = output / "Pruefbericht_2026.html"
        html, payload = self.report_payload(target)
        self.assertNotIn(injection, html)
        self.assertNotIn(note_injection, html)
        static_html = self.strip_scripts(html)
        self.assertIn(
            "&lt;/script&gt;&lt;script&gt;window.injected=true&lt;/script&gt;", static_html
        )
        self.assertIn("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;", static_html)
        self.assertEqual(payload["company"], injection)
        self.assertEqual(payload["entries"][0]["party"], injection)
        result = self.run_cli([*command, "--company", "Neu"])
        self.assertEqual(result.returncode, 1)
        self.assertIn("--force", result.stderr)
        self.assertEqual(target.read_text(encoding="utf-8"), html)
        self.run_cli([*command, "--company", "Neu", "--force"], check=True)
        self.assertEqual(self.report_payload(target)[1]["company"], "Neu")
        self.assertEqual(list(output.iterdir()), [target])

    def test_report_without_data_or_form_mapping(self):
        output = self.root / "exports"
        self.run_cli(["report", "--year", "2027", "--output", str(output)], check=True)
        html, payload = self.report_payload(output / "Pruefbericht_2027.html")
        static_html = self.strip_scripts(html)
        self.assertEqual(payload["company"], "")
        self.assertEqual(payload["entries"], [])
        self.assertEqual(payload["summary"]["result"], 0)
        self.assertIsNone(payload["eurSource"])
        self.assertIn("Keine Buchungen erfasst.", static_html)
        self.assertIn("Keine erfassten Beträge.", static_html)
