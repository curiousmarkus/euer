"""Erzeugt einen eigenständigen HTML-Prüfbericht."""

import base64
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from dataclasses import asdict
from datetime import datetime
from importlib.resources import files
from pathlib import Path
from string import Template

from ..config import get_export_dir, load_config
from ..constants import DEFAULT_EXPORT_DIR
from ..db import get_db_connection
from ..importers import get_tax_config
from ..services.errors import ValidationError
from ..services.eur import get_eur_field
from ..services.review_report import ReviewEntry, ReviewReport, build_review_report
from ..services.vat_report import VatReport

TAX_MODE_LABELS = {
    "small_business": "Kleinunternehmerregelung",
    "standard": "Regelbesteuerung",
}


def _entry_payload(entry: ReviewEntry) -> dict:
    data = asdict(entry)
    path = data.pop("receipt_path")
    data.update(
        link=path.as_uri() if path else None,
        receiptPath=str(path) if path else None,
        vatIn=data.pop("vat_input"),
        vatOut=data.pop("vat_output"),
        vatRate=data.pop("vat_rate"),
        vatCode=data.pop("vat_code"),
        vatDetails=data.pop("vat_details"),
    )
    return data


def _vat_lines(report: VatReport) -> list[dict]:
    return [
        {
            "id": line.kennzahl,
            "name": line.description,
            "basis": line.basis_eur_rounded,
            "amount": float(line.tax_eur_rounded) if line.tax_eur_rounded is not None else None,
        }
        for line in report.lines
        if line.basis_eur_rounded is not None or line.tax_eur_rounded is not None
    ]


def _eur_values(report: ReviewReport) -> list[dict]:
    values = {}
    for entry in [*report.summary.income, *report.summary.expenses]:
        if entry.form_amount is None:
            continue
        field = entry.field
        key = field.key if field else entry.label
        if key in values:
            values[key]["amount"] += entry.form_amount
        else:
            values[key] = {
                "line": field.line if field else None,
                "kz": field.kennzahl if field else None,
                "name": entry.label + entry.suffix,
                "amount": entry.form_amount,
            }
    for key, total, label in (
        ("private_withdrawals", "withdrawals_total", "Privatentnahmen"),
        ("private_deposits", "deposits_total", "Privateinlagen"),
    ):
        if report.private[total]:
            field = get_eur_field(report.year, key)
            values[key] = {
                "line": field.line if field else None,
                "kz": field.kennzahl if field else None,
                "name": label,
                "amount": report.private[total],
            }

    ordered = sorted(
        values.values(),
        key=lambda row: (row["line"] is None, row["line"] or 0, row["kz"] or 0, row["name"]),
    )
    return [{**row, "amount": round(float(row["amount"]), 2)} for row in ordered]


def render_review_html(report: ReviewReport, *, company: str, generated_at: datetime) -> str:
    """Setzt die mitgelieferte Vorlage mit sicher eingebetteten Berichtsdaten zusammen."""
    report_year = report.year
    field_source = get_eur_field(report_year, "input_vat")
    data = {
        "year": report_year,
        "company": company,
        "made": generated_at.strftime("%d.%m.%Y"),
        "monthNow": generated_at.month if generated_at.year == report_year else 0,
        "mode": TAX_MODE_LABELS[report.tax_mode],
        "entries": [_entry_payload(entry) for entry in report.entries],
        "months": [asdict(month) for month in report.months],
        "categories": {
            kind: {name: (category.amount, category.count) for name, category in categories.items()}
            for kind, categories in report.categories.items()
        },
        "summary": {
            "income": round(float(report.summary.income_total), 2),
            "expense": round(float(-report.summary.expense_total), 2),
            "result": round(float(report.summary.result), 2),
            "partial": bool(report.summary.entertainment and report.summary.entertainment.open_ids),
        },
        "private": report.private,
        "vat": _vat_lines(report.vat),
        "vatWarnings": len(report.vat.warnings),
        "vatPeriods": {
            key: {"lines": _vat_lines(value), "warnings": len(value.warnings)}
            for key, value in report.vat_periods.items()
        },
        "eurValues": _eur_values(report),
        "eurSource": field_source.source if field_source else None,
    }
    # HTML-Parsing darf nie durch eingebettete Buchungstexte beendet werden.
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    assets = files("euercli").joinpath("assets", "report")
    logo = base64.b64encode(assets.joinpath("logo.svg").read_bytes()).decode("ascii")
    script = (
        assets.joinpath("report.js")
        .read_text(encoding="utf-8")
        .replace("__EUER_LOGO__", "data:image/svg+xml;base64," + logo)
    )
    script_hash = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode("ascii")
    template = Template(assets.joinpath("report.html").read_text(encoding="utf-8"))
    return template.substitute(
        year=report_year,
        styles=assets.joinpath("report.css").read_text(encoding="utf-8"),
        payload=payload,
        script=script,
        script_hash=script_hash,
    )


def _write_report(target: Path, html: str, *, force: bool) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    staged = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=target.parent, delete=False
        ) as stream:
            staged = Path(stream.name)
            stream.write(html)
        if force:
            staged.replace(target)
        else:
            # Atomarer Zugriff ohne Ersetzen, auch wenn ein zweiter Export gleichzeitig läuft.
            os.link(staged, target)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def cmd_report(args) -> None:
    """Erzeugt einen lokalen Prüfbericht aus einem nur lesend geöffneten Bestand."""
    db = Path(args.db)
    try:
        config = load_config()
        output = Path(args.output or get_export_dir(config) or DEFAULT_EXPORT_DIR)
        target = output / f"Pruefbericht_{args.year}.html"
        if target.resolve() == db.resolve():
            raise ValidationError("Die Exportdatei darf nicht mit der Datenbank identisch sein.")
        if not args.force and (target.exists() or target.is_symlink()):
            raise FileExistsError(target)
        with closing(get_db_connection(db, read_only=True)) as conn:
            conn.execute("BEGIN")
            report = build_review_report(
                conn, year=args.year, tax_mode=get_tax_config(config), config=config
            )
        html = render_review_html(
            report, company=(args.company or "").strip(), generated_at=datetime.now().astimezone()
        )
        _write_report(target, html, force=args.force)
    except FileExistsError as exc:
        print(
            f"Fehler beim Prüfbericht: Ziel existiert bereits: {exc.filename2 or exc.filename or exc}. "
            "Mit --force ausdrücklich ersetzen.",
            file=sys.stderr,
        )
        sys.exit(1)
    except (OSError, sqlite3.Error, ValueError, ValidationError, RuntimeError) as exc:
        print(f"Fehler beim Prüfbericht: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"Prüfbericht erstellt: {target.resolve()}")
