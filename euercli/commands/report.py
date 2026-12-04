"""Erzeugt einen eigenständigen HTML-Prüfbericht nach dem Prinzip Progressive Enhancement.

Architektur- und Wartungshinweis (Python-Vorrendern vs. report.js)
------------------------------------------------------------------
Dieses Modul ist die **einzige Quelle der Wahrheit** für das Grundlayout der
Berichtsseite (Header, Hero, Monatsdiagramm, Kategorien, UStVA/Privat,
ELSTER-Anlage EÜR, Prüfpunkte, statische Buchungsliste und Footer). Dadurch
bleibt die HTML-Datei auch in Vorschauen ohne JavaScript (z. B. iOS Quick Look,
Messenger-Dateivorschauen oder strenge Browser-Sandboxen) vollständig lesbar.

``euercli/assets/report/report.js`` baut dieses Grundlayout **nicht** neu auf,
sondern erweitert („hydriert“) das hier erzeugte DOM um Interaktivität:
- schaltet ``<html class="no-js">`` auf ``js`` um (steuert ``.js-only`` / ``.no-js-only``),
- aktiviert Monats-Popups auf ``.month-chart`` / ``[data-chart-month]`` / ``#month-popup``,
- rendert UStVA-Einzelzeiträume bei Änderung von ``#elster-period`` in ``#elster-vat``,
- installiert Filter/Suche/Sortierung (``#query``, ``#month``, ``#type``, ``#status``,
  ``#category``, ``#account``, ``#ledger``, ``#rc``, ``#sort``, ``#reset``, ``#matches``)
  und ersetzt ``#screen-rows`` (paginiert) sowie ``#print-rows`` (gefilterter Druck),
- bedient Pagination (``#page-back``, ``#page-label``, ``#page-next``) und
  Sprungbuttons (``data-category``, ``data-kind``, ``data-status`` -> ``#buchungen``).

Geteilte Darstellungslogik (bei Änderungen synchron halten):
- Buchungszeilen und Detail-Fakten: ``_render_static_booking_row()`` in dieser Datei
  und ``rowMarkup()`` in ``euercli/assets/report/report.js``.
- UStVA-Kennzahlentabelle: ``_render_vat_table()`` in dieser Datei und
  ``renderVatPeriod()`` in ``euercli/assets/report/report.js``.
"""

import base64
import hashlib
import json
import math
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from dataclasses import asdict
from datetime import datetime
from html import escape as html_escape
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

MONTH_NAMES = (
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
)

SHORT_MONTHS = (
    "Jan",
    "Feb",
    "Mär",
    "Apr",
    "Mai",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Okt",
    "Nov",
    "Dez",
)

# Synchron halten mit `types` und `rcLabels` in euercli/assets/report/report.js.
ENTRY_TYPE_LABELS = {
    "expense": "Ausgabe",
    "income": "Einnahme",
    "deposit": "Privateinlage",
    "withdrawal": "Privatentnahme",
}

RC_LABELS = {
    "eu": "EU",
    "third_country": "Drittland",
    "unclassified": "Typ offen",
}


def _esc(value: object) -> str:
    """Escapet beliebige Werte sicher für HTML-Text und HTML-Attribute."""
    return html_escape("" if value is None else str(value), quote=True)


def _format_eur(amount: float | int | None) -> str:
    """Formatiert EUR-Beträge im deutschen Format (z. B. ``1.234,56 €``) ohne OS-Locale."""
    if amount is None:
        return "—"
    normalized = 0.0 if abs(float(amount)) < 0.005 else float(amount)
    formatted = f"{normalized:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{formatted}\u00a0€"


def _format_cents(cents: int | None) -> str:
    """Formatiert Cent-Beträge als deutsche EUR-Angabe."""
    if cents is None:
        return "—"
    return _format_eur(cents / 100)


def _format_whole_eur(amount: int | float | None) -> str:
    """Formatiert ganze EUR-Beträge für UStVA-Bemessungsgrundlagen (z. B. ``1.200 €``)."""
    if amount is None:
        return "—"
    rounded = round(amount)
    if rounded == 0:
        rounded = 0
    return f"{rounded:,}".replace(",", ".") + "\u00a0€"


def _format_compact(amount_eur: float) -> str:
    """Formatiert kompakte Y-Achsenwerte im Monatsdiagramm (z. B. ``1,5 Tsd.``)."""
    if amount_eur == 0:
        return "0"
    sign = "-" if amount_eur < 0 else ""
    abs_val = abs(amount_eur)

    def _trim(val: float) -> str:
        text = f"{val:.1f}".rstrip("0").rstrip(".")
        return text.replace(".", ",")

    if abs_val >= 999_950:
        return f"{sign}{_trim(abs_val / 1_000_000)}\u00a0Mio."
    if abs_val >= 1_000:
        return f"{sign}{_trim(abs_val / 1_000)}\u00a0Tsd."
    return f"{sign}{_trim(abs_val)}"


def _format_date(value: str | None) -> str:
    """Formatiert ISO-Datum ``YYYY-MM-DD`` nach ``DD.MM.YYYY``."""
    if not value:
        return "—"
    return ".".join(reversed(value.split("-")))


def _short_id(row: dict) -> str:
    return f"{ENTRY_TYPE_LABELS.get(row['kind'], row['kind'])} #{row['id']}"


def _is_http_url(url: str | None) -> bool:
    return bool(url and (url.startswith("https://") or url.startswith("http://")))


def _render_month_chart(months: list[dict], *, month_now: int) -> str:
    """Rendert das Monats-Balkendiagramm inkl. Hooks für ``installMonthPopover()`` in report.js."""
    heights = [value for month in months for value in (month["income"], -month["expense"])]
    max_val = max(0, *heights)
    min_val = min(0, *heights)
    desired_step = max(100, max_val - min_val) / 4
    magnitude = 10 ** math.floor(math.log10(desired_step))
    step = next(n for n in (1, 2, 2.5, 5, 10) if n * magnitude >= desired_step) * magnitude
    bottom = math.floor(min_val / step) * step
    top = max(bottom + step, math.ceil(max_val / step) * step)
    span = top - bottom

    def position(value: float) -> float:
        return (top - value) / span * 100

    tick_count = round(span / step) + 1
    ticks = [top - index * step for index in range(tick_count)]
    axis = "".join(
        f'<span style="top:{position(tick):g}%">{_esc(_format_compact(tick / 100))}</span>'
        for tick in ticks
    )
    grid = "".join(f'<i style="top:{position(tick):g}%"></i>' for tick in ticks)

    def bar(value: float, css_class: str) -> str:
        bar_top = position(max(0.0, value))
        bar_height = abs(value) / span * 100
        return f'<i class="{css_class}" style="top:{bar_top:g}%;height:{bar_height:g}%"></i>'

    buttons = []
    for index, month in enumerate(months):
        suffix = "" if month["count"] else " · keine Buchungen"
        title = (
            f"{MONTH_NAMES[index]} · Einnahmen {_format_cents(month['income'])} · "
            f"Ausgaben {_format_cents(-month['expense'])}{suffix}"
        )
        current_cls = " is-current" if index + 1 == month_now else ""
        # Contract mit report.js: data-chart-month="1..12" aktiviert das Monats-Popup.
        # Das title-Attribut liefert auch ohne JavaScript einen nativen Hover-Hinweis.
        buttons.append(
            f'<button type="button" class="month{current_cls}" data-chart-month="{index + 1}" '
            f'aria-pressed="false" aria-label="{_esc(title)}" title="{_esc(title)}">'
            f'<span class="bars" aria-hidden="true">'
            f"{bar(month['income'], 'income')}{bar(-month['expense'], 'expense')}"
            f'</span><span class="month-label">{SHORT_MONTHS[index]}</span></button>'
        )

    return (
        '<figure class="month-chart" aria-label="Erfasste Einnahmen und Ausgaben pro Monat in Euro">'
        f'<div class="chart-scroll"><div class="columns"><div class="axis">{axis}</div>'
        f'<div class="plot-area"><div class="gridlines">{grid}</div>'
        f'<div class="months">{"".join(buttons)}</div></div></div></div>'
        '<div class="month-popup" id="month-popup" hidden></div></figure>'
    )


def _render_category_chart(
    categories: dict[str, tuple[int, int]], *, kind: str, max_count: int = 5
) -> str:
    sorted_items = sorted(categories.items(), key=lambda item: abs(item[1][0]), reverse=True)
    if not sorted_items:
        return (
            '<div class="category-list"><p class="muted small">Keine erfassten Beträge.</p></div>'
        )
    max_amount = max(1, *(abs(item[1][0]) for item in sorted_items))

    def render_item(name: str, amount: int, count: int) -> str:
        display_amount = -amount if kind == "expense" else amount
        width = 100 * abs(amount) / max_amount
        count_label = f"{count} {'Buchung' if count == 1 else 'Buchungen'}"
        # Contract mit report.js: data-category + data-kind filtern beim Klick die Buchungsliste.
        return (
            f'<button type="button" class="category" data-category="{_esc(name)}" '
            f'data-kind="{_esc(kind)}" title="{_esc(count_label)}">'
            f'<span class="category-title"><span>{_esc(name)}</span>'
            f"<strong>{_esc(_format_cents(display_amount))}</strong></span>"
            f'<span class="track" aria-hidden="true">'
            f'<i class="{_esc(kind)}" style="width:{width:g}%"></i></span></button>'
        )

    visible = "".join(
        render_item(name, amount, count) for name, (amount, count) in sorted_items[:max_count]
    )
    overflow = ""
    if len(sorted_items) > max_count:
        extra = "".join(
            render_item(name, amount, count) for name, (amount, count) in sorted_items[max_count:]
        )
        overflow = (
            f'<details class="tax-details"><summary>Weitere Kategorien ({len(sorted_items) - max_count})'
            f"</summary>{extra}</details>"
        )
    return f'<div class="category-list">{visible}{overflow}</div>'


def _render_vat_table(lines: list[dict]) -> str:
    """Rendert die UStVA-Kennzahlentabelle (synchron halten mit ``renderVatPeriod()`` in report.js)."""
    filtered = [line for line in lines if line["id"] == "83" or line["amount"] or line["basis"]]
    if not filtered:
        body = '<tr><td colspan="4" class="muted">Keine erfassten UStVA-Werte.</td></tr>'
    else:
        body = "".join(
            f"<tr><td>{_esc(line['id'])}</td><td>{_esc(line['name'])}</td>"
            f'<td class="money">{_esc(_format_whole_eur(line["basis"]))}</td>'
            f'<td class="money">{_esc(_format_eur(line["amount"]))}</td></tr>'
            for line in filtered
        )
    return (
        '<div class="table-scroll"><table class="elster-table"><thead><tr>'
        '<th>KZ</th><th>Formularfeld</th><th class="money">Bemessungsgrundlage</th>'
        f'<th class="money">Steuer</th></tr></thead><tbody>{body}</tbody></table></div>'
    )


def _render_elster_section(data: dict) -> str:
    """Rendert den ELSTER-Bereich inkl. statischem UStVA-Fallback (``.no-js-only``)."""
    year = data["year"]
    eur_values = data["eurValues"]
    if eur_values:
        fields = "".join(
            f"<tr><td>{_esc('—' if row['line'] is None else row['line'])}</td>"
            f"<td>{_esc('—' if row['kz'] is None else row['kz'])}</td>"
            f"<td>{_esc(row['name'])}</td>"
            f'<td class="money">{_esc(_format_eur(row["amount"]))}</td></tr>'
            for row in eur_values
        )
    else:
        fields = '<tr><td colspan="4" class="muted">Keine erfassten Beträge.</td></tr>'

    partial_note = (
        '<p class="note">Bewirtungsprüfung offen. Die EÜR-Werte sind vorläufig.</p>'
        if data["summary"]["partial"]
        else ""
    )
    quarter_options = "".join(
        f'<option value="q{quarter}">Quartal {quarter}</option>' for quarter in range(1, 5)
    )
    month_options = "".join(
        f'<option value="m{index + 1}">{name}</option>' for index, name in enumerate(MONTH_NAMES)
    )

    sources = []
    if _is_http_url(data["eurSource"]):
        sources.append(
            f'<a href="{_esc(data["eurSource"])}" target="_blank" rel="noopener noreferrer">'
            "Amtlicher EÜR-Vordruck</a>"
        )
    if year == 2026:
        sources.append(
            '<a href="https://www.elster.de/eportal/helpGlobal?themaGlobal=help_ustva_2026" '
            'target="_blank" rel="noopener noreferrer">ELSTER-Hilfe zur UStVA</a>'
        )
    sources_html = " · ".join(sources)

    vat_warnings = data["vatWarnings"]
    static_vat_note = (
        f'<p class="small muted">{vat_warnings} '
        f"{'UStVA-Hinweis' if vat_warnings == 1 else 'UStVA-Hinweise'} im Berichtsjahr.</p>"
        if vat_warnings
        else ""
    )

    return (
        '<section class="block" id="elster"><details class="elster-details">'
        '<summary><span><span class="elster-heading">ELSTER-Werte</span>'
        "<small>Anlage EÜR und Umsatzsteuer-Voranmeldung</small></span>"
        '<i class="chevron" aria-hidden="true"></i></summary>'
        f'<div class="elster-content"><section class="elster-section"><h3>Anlage EÜR {year}</h3>'
        '<p class="small muted">Beträge aus den erfassten Buchungen. Geprüfte Formularzuordnungen '
        f"sind mit Zeile und verfügbarer Kennzahl angegeben.</p>{partial_note}"
        '<div class="table-scroll"><table class="elster-table"><thead><tr>'
        '<th>Zeile</th><th>KZ</th><th>Formularfeld</th><th class="money">Betrag</th>'
        f"</tr></thead><tbody>{fields}</tbody></table></div></section>"
        # Interaktive Zeitraumwahl (nur bei aktivem JavaScript sichtbar; Contract: #elster-period, #elster-vat).
        f'<section class="elster-section js-only"><div class="headline"><div>'
        f"<h3>Umsatzsteuer-Voranmeldung {year}</h3>"
        "<p>Werte für den gewählten Anmeldezeitraum.</p></div>"
        '<select id="elster-period" aria-label="Voranmeldungszeitraum">'
        f'<option value="">Zeitraum auswählen</option><optgroup label="Quartale">{quarter_options}'
        f'</optgroup><optgroup label="Monate">{month_options}</optgroup></select></div>'
        '<div id="elster-vat" aria-live="polite"></div></section>'
        # Statischer Fallback ohne JavaScript: zeigt die vollständige UStVA-Jahresübersicht.
        f'<section class="elster-section no-js-only">'
        f"<h3>Umsatzsteuer-Voranmeldung {year} (Jahresübersicht)</h3>"
        '<p class="small muted">Statische Jahreswerte. Für einzelne Quartale oder Monate '
        f"diese Datei im Browser öffnen.</p>{static_vat_note}{_render_vat_table(data['vat'])}</section>"
        f'<p class="small muted elster-sources">{sources_html}</p></div></details></section>'
    )


def _render_static_booking_row(row: dict) -> str:
    """Rendert eine statische Buchungszeile inkl. nativ aufklappbarer Details (``<details>``).

    Hinweis für Änderungen:
    Spaltenstruktur und die 11 Detail-Fakten müssen synchron mit ``rowMarkup()`` in
    ``euercli/assets/report/report.js`` bleiben. Bei aktivem JavaScript ersetzt
    ``updateRows()`` den Inhalt von ``#screen-rows`` durch die paginierte, interaktive
    Variante mit Vollbreiten-Detailzeile.
    """
    link = row.get("link")
    if link and str(link).startswith("file:///"):
        receipt_html = (
            f'<a href="{_esc(link)}" target="_blank" rel="noopener noreferrer">'
            f"{_esc(row.get('receipt'))}</a><span>{_esc(row.get('receiptPath'))}</span>"
        )
    else:
        receipt_html = _esc(row.get("receipt") or "—")

    vat_rate = row.get("vatRate")
    facts = (
        ("Wertstellung", _esc(_format_date(row.get("paid")))),
        ("Rechnungsdatum", _esc(_format_date(row.get("invoice")))),
        ("Beleg", receipt_html),
        ("Zahlungskonto", _esc(row.get("account") or "—")),
        ("Buchungskonto", _esc(row.get("ledger") or "—")),
        ("EÜR-Zeile", _esc("—" if row.get("line") is None else row.get("line"))),
        ("Umsatzsteuer", _esc(_format_eur(row.get("vatOut")))),
        ("Vorsteuer", _esc(_format_eur(row.get("vatIn")))),
        ("USt-Klassifikation", _esc("—" if row.get("vatCode") is None else row.get("vatCode"))),
        ("Steuersatz", "—" if vat_rate is None else f"{_esc(vat_rate)} %"),
        ("Reverse Charge", _esc(RC_LABELS.get(row.get("rc"), "—"))),
    )
    facts_html = "".join(f"<div><span>{label}</span>{value}</div>" for label, value in facts)
    warnings = row.get("warnings") or []
    warnings_detail = (
        f'<p class="small"><strong>Prüfung</strong> · {_esc(" · ".join(warnings))}</p>'
        if warnings
        else ""
    )
    vat_details = "".join(
        f'<p class="small muted">{_esc(item)}</p>' for item in (row.get("vatDetails") or [])
    )
    notes_html = (
        f'<p class="small"><strong>Notiz</strong> · {_esc(row["notes"])}</p>'
        if row.get("notes")
        else ""
    )

    private_badge = (
        '<br><span class="private-label">Privatkonto</span>'
        if row.get("private") and row.get("kind") in ("expense", "income")
        else ""
    )
    if warnings:
        extra_warnings = f" +{len(warnings) - 1}" if len(warnings) > 1 else ""
        warning_cell = f'<span class="badge">{_esc(warnings[0])}{extra_warnings}</span>'
    else:
        warning_cell = '<span class="muted">—</span>'

    return (
        f'<tr><td class="date">{_esc(_format_date(row.get("day")))}<br>'
        f'<span class="small muted">{_esc(_short_id(row))}</span></td>'
        f'<td><details class="row-details"><summary>{_esc(row.get("party"))}</summary>'
        f'<div class="detail-content"><div class="detail-grid">{facts_html}</div>'
        f"{warnings_detail}{vat_details}{notes_html}</div></details>{private_badge}</td>"
        f"<td>{_esc(row.get('category') or '—')}</td>"
        f"<td>{warning_cell}</td>"
        f'<td class="money">{_esc(_format_cents(row.get("amount")))}</td></tr>'
    )


def _render_report_body(data: dict, *, logo_data_uri: str) -> str:
    """Rendert die vollständige Berichtsseite als statisches HTML (Single Source of Truth)."""
    year = data["year"]
    company_html = f'<p class="company">{_esc(data["company"])}</p>' if data["company"] else ""
    summary_label = "Vorläufiges EÜR-Ergebnis" if data["summary"]["partial"] else "EÜR-Ergebnis"

    vat_result = next((row for row in data["vat"] if row["id"] == "83"), None)
    if vat_result is not None and vat_result["amount"] is not None:
        vat_lead_value = _format_eur(abs(vat_result["amount"]))
        vat_lead_label = "Erstattung" if vat_result["amount"] < 0 else "Zahllast"
    else:
        vat_lead_value = "—"
        vat_lead_label = ""
    vat_warning_button = (
        '<p class="small js-only"><button class="jump" type="button" data-status="UStVA-Hinweis">'
        "Buchungen mit UStVA-Hinweis</button></p>"
        if data["vatWarnings"]
        else ""
    )

    private_data = data["private"]
    flagged_count = sum(1 for row in data["entries"] if row["warnings"])
    flagged_label = f"{flagged_count} {'Buchung mit Hinweis' if flagged_count == 1 else 'Buchungen mit Hinweis'}"
    flagged_links = (
        '<button class="jump js-only" type="button" data-status="open">Zur gefilterten Buchungsliste</button>'
        '<a class="jump no-js-only" href="#buchungen">Zur Buchungsliste</a>'
        if flagged_count
        else ""
    )

    # Sortierung analog `sorters.newest` in report.js (neueste Buchungen zuerst).
    sorted_entries = sorted(
        data["entries"],
        key=lambda row: (row["day"] or "", row["id"]),
        reverse=True,
    )
    if sorted_entries:
        static_rows = "".join(_render_static_booking_row(row) for row in sorted_entries)
    else:
        static_rows = '<tr><td colspan="5" class="muted">Keine Buchungen erfasst.</td></tr>'

    entry_count = len(data["entries"])
    static_count_label = f"{entry_count} {'Vorgang' if entry_count == 1 else 'Vorgänge'}"

    return (
        '<div class="a">'
        '<header class="top wrap"><span class="site-brand">'
        f'<img src="{_esc(logo_data_uri)}" alt="" width="32" height="32"><b>euer</b></span></header>'
        '<header class="hero"><div class="wrap hero-grid"><div>'
        f'<span class="kicker">Jahresüberblick</span><h1>EÜR {year}</h1>{company_html}'
        f'<p class="header-meta">Januar–Dezember {year} · {_esc(data["mode"])}</p></div>'
        f'<div class="accounting-result"><span class="small muted">{summary_label}</span>'
        f"<strong>{_esc(_format_eur(data['summary']['result']))}</strong>"
        '<div class="substats">'
        f"<div><span>Einnahmen laut EÜR</span><strong>{_esc(_format_eur(data['summary']['income']))}</strong></div>"
        f"<div><span>Ausgaben laut EÜR</span><strong>{_esc(_format_eur(data['summary']['expense']))}</strong></div>"
        "</div></div></div></header>"
        '<main class="wrap">'
        '<section class="block"><div class="headline"><div>'
        "<h2>Monatliche Buchungsbeträge</h2><p>Nach Wertstellungsdatum · EUR</p></div>"
        '<div class="legend"><span><i class="income"></i>Einnahmen</span>'
        f'<span><i class="expense"></i>Ausgaben</span></div></div>'
        f"{_render_month_chart(data['months'], month_now=data['monthNow'])}</section>"
        '<section class="block" id="kategorien">'
        '<div class="headline"><div><h2>Kategorien</h2><p>Erfasste Beträge nach Kategorie</p></div></div>'
        '<div class="amounts-grid">'
        f"<div><h3>Ausgaben</h3>{_render_category_chart(data['categories']['expense'], kind='expense')}</div>"
        f"<div><h3>Einnahmen</h3>{_render_category_chart(data['categories']['income'], kind='income')}</div>"
        "</div></section>"
        '<section class="block taxgrid" id="steuern"><div><h2>UStVA</h2>'
        f'<p class="small muted">Jahresübersicht {year}</p>'
        f'<div class="taxlead"><strong>{_esc(vat_lead_value)}</strong>'
        f'<span class="muted small">{_esc(vat_lead_label)}</span></div>{vat_warning_button}</div>'
        '<div><h3>Privatvorgänge</h3><div class="ruled">'
        f"<div>Privateinlagen <strong>{_esc(_format_eur(private_data['deposits_total']))}</strong></div>"
        f"<div><span>Davon privat bezahlte Ausgaben</span><strong>{_esc(_format_eur(private_data['deposits_private_paid']))}</strong></div>"
        f"<div>Privatentnahmen <strong>{_esc(_format_eur(private_data['withdrawals_total']))}</strong></div>"
        "</div>"
        '<p class="muted small js-only" style="margin-top:8px">'
        '<button type="button" class="jump" data-kind="private">Privatvorgänge anzeigen</button></p>'
        "</div></section>"
        f"{_render_elster_section(data)}"
        f'<section class="block"><h3>Offene Prüfpunkte</h3>'
        f'<p class="muted small">{_esc(flagged_label)}</p>{flagged_links}</section>'
        # Buchungssektion: Filter/Pagination sind `.js-only`, die Tabelle selbst ist statisch vollständig.
        '<section class="block" id="buchungen" tabindex="-1">'
        '<div class="headline"><div><h2>Buchungen</h2></div></div>'
        '<p class="preview-note no-js-only">'
        "Statische Vorschau ohne JavaScript: Alle Buchungen sind vollständig aufgeführt und lassen "
        "sich über den Namen aufklappen. Für Suche, Filter, Sortierung, Monatsdetails und "
        "UStVA-Zeiträume diese Datei im Browser öffnen.</p>"
        '<div class="toolbar js-only">'
        '<label>Suche<input id="query" type="search" placeholder="Name, Beleg oder #57"></label>'
        '<label>Monat<select id="month"></select></label>'
        '<label>Typ<select id="type"></select></label>'
        '<label>Prüfhinweis<select id="status"></select></label>'
        '<label>Kategorie<select id="category"></select></label>'
        '<label>Sortieren<select id="sort"></select></label></div>'
        '<details class="extra-filters js-only"><summary>Weitere Filter</summary><div class="toolbar">'
        '<label>Zahlungskonto<select id="account"></select></label>'
        '<label>Buchungskonto<select id="ledger"></select></label>'
        '<label>Reverse Charge<select id="rc"></select></label></div></details>'
        '<div class="table-meta">'
        f'<span id="matches" aria-live="polite">{_esc(static_count_label)}</span>'
        '<button type="button" class="jump js-only" id="reset">Filter zurücksetzen</button></div>'
        '<div class="table-scroll"><table class="bookings"><thead><tr>'
        '<th>Datum / ID</th><th>Buchung</th><th>Kategorie</th><th>Prüfung</th><th class="money">Betrag</th>'
        f'</tr></thead><tbody class="screen-list" id="screen-rows">{static_rows}</tbody>'
        '<tbody class="print-list" id="print-rows"></tbody></table></div>'
        '<div class="pagination js-only">'
        '<button type="button" id="page-back" aria-label="Vorherige Buchungsseite">←</button>'
        '<span id="page-label" class="small"></span>'
        '<button type="button" id="page-next" aria-label="Nächste Buchungsseite">→</button></div>'
        "</section>"
        f"<footer>Erzeugt am {_esc(data['made'])}</footer></main></div>"
    )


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
    logo_data_uri = "data:image/svg+xml;base64," + logo
    body = _render_report_body(data, logo_data_uri=logo_data_uri)
    script = assets.joinpath("report.js").read_text(encoding="utf-8")
    script_hash = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode("ascii")
    template = Template(assets.joinpath("report.html").read_text(encoding="utf-8"))
    return template.substitute(
        year=report_year,
        styles=assets.joinpath("report.css").read_text(encoding="utf-8"),
        body=body,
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
