# Spec 032: Entfernungspauschale (Wohnung – erste Betriebsstätte)

## Status

Implementiert

## Ziel

Steuerpflichtige mit einer **auswärtigen ersten Betriebsstätte** (z. B.
gemietetes Büro, Praxis, Werkstatt oder fester Coworking-Arbeitsplatz außerhalb
der eigenen Wohnung) sollen die gesetzliche **Entfernungspauschale** ab dem
Veranlagungsjahr **2026** periodisch (z. B. monatlich oder jährlich) über
`euer add commute` erfassen können.

Der Agent hinterlegt dafür lediglich die einfache Entfernung in ganzen
Kilometern, die tatsächlichen Arbeitstage vor Ort, die Art der Fortbewegung
(`private-car` oder `other`) und eine kurze Strecken-Notiz (ohne Zwang zu
vollständigen Straßenadressen). Die Engine berechnet den Eurobetrag
deterministisch, setzt `0,00 EUR` Vorsteuer, berücksichtigt den
4.500-EUR-Jahresdeckel für Nicht-Pkw-Fahrten und ordnet Privat-Pkw-Fahrten den
Privateinlagen zu.

---

## Umfang und Produktgrenze

### Enthalten (Scope)

- **Geltungszeitraum:** Veranlagungsjahr **2026** (einheitlich **0,38 EUR/km** ab
  dem 1. vollen Entfernungskilometer). Spätere Jahre erhalten nach gesetzlicher
  und formularseitiger Prüfung eigene Einträge in der versionierten Satz- und
  Formularzuordnung.
- **Periodische Buchung (`euer add commute`):** Erfassung als Monats-,
  Quartals- oder Jahresbuchung (statt einzelner Tagesbuchungen) auf Basis von
  `einfache Entfernung (ganze km) × Arbeitstage × 0,38 EUR`.
- **Zwei Modi (`commute_mode`):**
  - `private_car`: Eigener oder zur Nutzung überlassener Pkw (**ohne**
    4.500-EUR-Deckel; wird als Nutzungseinlage erfasst).
  - `other`: ÖPNV, Fahrrad, zu Fuß o. Ä. (**mit** 4.500-EUR-Jahresdeckel;
    keine Kfz-Nutzungseinlage).
- **Separate EÜR-Kategorie (`commute_allowance`):** Saubere Trennung von
  `Fahrtkosten (Nutzungseinlage)` für betriebliche Auswärtstätigkeiten (Spec 031).

### Ausdrücklich nicht enthalten (Out of Scope)

- **Jahre vor 2026 (z. B. 2025 mit 20-km-Staffel 0,30/0,38 EUR):** Werden in
  dieser ersten Ausbaustufe ausdrücklich nicht unterstützt und mit
  `ValidationError` abgewiesen.
- **Kfz im Betriebsvermögen (> 50 % betrieblich / gewillkürtes
  Betriebsvermögen):** Keine 0,03-%-Regelung, keine Herausrechnung
  tatsächlicher laufender Kfz-Kosten (Zeile 73 der Anlage EÜR 2026), keine
  Familienheimfahrten bei doppelter Haushaltsführung.
- **Automatische Günstigkeitsprüfung mit ÖPNV-Einzelbelegen:** Der Agent prüft
  im Gespräch/Belegabgleich, dass ÖPNV-Tickets für denselben Arbeitsweg nicht
  doppelt zusätzlich zur Entfernungspauschale gebucht werden.

---

## Rechtliche und steuerliche Grundlage

1. **Gesetzliche Grundlage:**
   - [§ 4 Abs. 5 Satz 1 Nr. 6 EStG](https://www.gesetze-im-internet.de/estg/__4.html)
     i. V. m. § 9 Abs. 1 Satz 3 Nr. 4 EStG und § 9 Abs. 2 EStG.
   - **Satz ab 01.01.2026:** Einheitlich **0,38 EUR** je **vollem Kilometer**
     der einfachen Entfernung (auf ganze km abgerundet) für jeden Arbeitstag, an
     dem die erste Betriebsstätte tatsächlich aufgesucht wird (einmal täglich).
     Maßgeblich ist die kürzeste Straßenverbindung oder eine offensichtlich
     verkehrsgünstigere, regelmäßig genutzte Strecke.
   - **Höchstbetrag:** **4.500,00 EUR** im Kalenderjahr; dieser Deckel entfällt,
     soweit ein eigener oder zur Nutzung überlassener Kraftwagen (`private_car`)
     genutzt wird (§ 9 Abs. 1 Satz 3 Nr. 4 Satz 2 EStG).
   - **ÖPNV-Abgrenzung (§ 9 Abs. 2 Satz 2 EStG):** Durch die
     Entfernungspauschale sind sämtliche Wegeaufwendungen abgegolten;
     tatsächliche ÖPNV-Kosten sind nur insoweit ansetzbar, wie sie die
     Jahresentfernungspauschale übersteigen (keine Doppelabsetzung).
2. **Anlage EÜR 2026 (endgeprüft):**
   - Amtliche Position: *„Mindestens abziehbare Fahrtkosten für Wege zwischen
     Wohnung und erster Betriebsstätte (Entfernungspauschale);
     Familienheimfahrten“* im
     [BMF-Vordruck Anlage EÜR 2026](https://www.bundesfinanzministerium.de/Content/DE/Downloads/BMF_Schreiben/Steuerarten/Einkommensteuer/2026-09-01-anlage-EUER-2026.pdf?__blob=publicationFile&v=4)
     – **Zeile 74** (in `euercli/services/eur.py` als `bmf_verified` geführt).
3. **Umsatzsteuer (§ 15 UStG):**
   - Aus der gesetzlichen Entfernungspauschale besteht nach
     [§ 15 UStG](https://www.gesetze-im-internet.de/ustg_1980/__15.html)
     **kein Vorsteuerabzug** (`vat_input = 0.0`).
4. **Privateinlage & ELSTER-Plausibilität:**
   - Bei `private_car` stellt der nicht aus betrieblichen Konten gezahlte
     Einsatz des Privat-Pkw eine Nutzungseinlage dar (`is_private_paid = 1`),
     sodass die Privateinlagen-Summe (2026 Zeile 108) konsistent bleibt.
   - Bei `other` (Fahrrad, zu Fuß, privat getragenes ÖPNV-Pauschalrecht ohne
     Kfz) entsteht keine Kfz-Nutzungseinlage (`is_private_paid = 0`).

---

## Kategorie, Formularzuordnung und Datenmodell

### 1. Neue Kategorie & `eur.py`

- Neue Seed-Kategorie in `euercli/schema.py` (und additive Ergänzung bei
  Migration für bestehende DBs):
  - Name: `"Entfernungspauschale (Wohnung–Betriebsstätte)"`
  - `type`: `"expense"`
  - `eur_key`: `"commute_allowance"`
- `euercli/services/eur.py`:
  - `CATEGORY_EUR_KEYS` und `CATEGORY_FIELD_KEYS` um `"commute_allowance"`
    erweitern.
  - `FORM_FIELDS[2026]` ergänzt `"commute_allowance"` mit gegen BMF-PDF 2026
    geprüfter Zeilennummer (`bmf_verified`). Für 2025 und ungeprüfte Folgejahre
    wird keine Zeilennummer erfunden.

### 2. Additive Spalten an `expenses`

`expenses` erhält fünf optionale Spalten (für alle anderen Kategorien und
Bestandsdaten `NULL`):

| Spalte | Typ / Constraint | Bedeutung |
|---|---|---|
| `commute_distance_km` | `INTEGER CHECK(commute_distance_km IS NULL OR commute_distance_km > 0)` | Einfache Entfernung in vollen Kilometern |
| `commute_days` | `INTEGER CHECK(commute_days IS NULL OR commute_days > 0)` | Anzahl Arbeitstage an der ersten Betriebsstätte im Zeitraum |
| `commute_rate_per_km` | `REAL CHECK(commute_rate_per_km IS NULL OR commute_rate_per_km > 0)` | Jahresabhängiger Pauschalsatz in EUR (`0.38` für 2026) |
| `commute_mode` | `TEXT CHECK(commute_mode IS NULL OR commute_mode IN ('private_car', 'other'))` | Fortbewegungsart (`private_car` ohne, `other` mit 4.500-EUR-Deckel) |
| `commute_route` | `TEXT` | Kurze Strecken-Notiz (z. B. `"Wohnung – Büro"`) |

- `expenses.amount_eur` bleibt der signierte negative Betrag in EUR.
- `DECISION_FIELDS` in `euercli/services/decisions.py` nimmt alle fünf
  `commute_*`-Spalten auf.

### 3. Migration (`014_commute_allowance_fields`)

- Nächste freie Migration nach Spec 031 (`013_vehicle_use_fields`):
  `014_commute_allowance_fields` (vor Implementierung gegen
  `euercli/migrations.py` prüfen; falls Spec 032 vor Spec 031 umgesetzt wird,
  rückt sie auf `013`).
- Fügt die fünf Spalten additiv an `expenses` an und stellt sicher, dass die
  Kategorie `"Entfernungspauschale (Wohnung–Betriebsstätte)"` mit
  `eur_key = 'commute_allowance'` in `categories` vorhanden ist.
- Wiederholbar/idempotent bei `euer init`; kein Backfill bestehender Buchungen.
- Abstimmung mit `euer-datev`: `reader.py` ergänzt die neue Schema-Version in
  `KNOWN_MIGRATIONS` und `SUPPORTED_SCHEMAS`.

---

## Service Layer und Validierung (`services/commute.py` & `services/expenses.py`)

### 1. Jahres-Satzlogik und Betragsberechnung

- Explizite Satz-Tabelle je Veranlagungsjahr in `services/commute.py`:
  - `COMMUTE_RATES_BY_YEAR = {2026: Decimal("0.38")}`
- Das maßgebliche Jahr wird aus `payment_date` bestimmt (ein fehlendes
  `payment_date` wird bei `commute_allowance` abgewiesen:
  `commute_requires_payment_date`).
- Liegt das Jahr nicht in `COMMUTE_RATES_BY_YEAR` (z. B. `< 2026` oder ein
  noch nicht gepflegtes Folgejahr `> 2026`) → `ValidationError`
  (`commute_unsupported_year`) mit klarem Hinweis auf den unterstützten Stand
  (2026).
- Validierung:
  - `commute_distance_km`: positive Ganzzahl (`int > 0`; Fließkommawerte
    werden abgewiesen mit Hinweis, auf volle km abzurunden).
  - `commute_days`: positive Ganzzahl (`1 <= commute_days <= 366` je Buchung
    sowie Jahressumme je Kalenderjahr `<= 366` mit Fehler
    `commute_year_days_exceeded`; bei Jahressumme `> 250` Warnhinweis).
  - `commute_mode`: `'private_car'` oder `'other'`.
- Berechnung (`Decimal`, `ROUND_HALF_UP`):
  `amount = -(Decimal(commute_distance_km) * rate * Decimal(commute_days)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`
- Ist `amount_eur` nicht übergeben, setzt der Service `float(amount)`. Wird
  `amount_eur` explizit übergeben, muss es centgenau übereinstimmen
  (`commute_amount_mismatch`).

### 2. Kategoriensperre, Steuer und Konto

- `commute_*`-Felder sind ausschließlich für `commute_allowance` zulässig; bei
  anderen Kategorien → `ValidationError`
  (`commute_fields_require_category`).
- Für `commute_allowance` gilt verbindlich:
  - `amount_eur < 0`, `rc_type = "none"`, `vat_input = 0.0`,
    `vat_output = 0.0`, `vat_rate = None`, `vat_code = None`.
  - `--vat > 0`, `--vat-rate > 0` oder `--rc` werden abgewiesen.
  - `default_account` wird nicht still übernommen; betriebliche Bankkonten
    werden abgewiesen (`commute_business_account_not_allowed`).
- **Privateinlage:**
  - `classify_expense_private_paid` erweitert seine Signatur um
    `commute_mode: str | None = None` (oder `eur_key` + `commute_mode`):
    - Bei `commute_allowance` und `commute_mode == "private_car"` →
      `(True, "category_rule")`.
    - Bei `commute_allowance` und `commute_mode == "other"` →
      `(False, "none")` (außer explizit `--private-paid` übergeben).

### 3. Jahresdeckel von 4.500 EUR (`commute_mode == "other"`)

- Einzelbuchungen behalten ihren ungekürzten Periodenbetrag
  `-(km × days × 0,38)` (so bleiben Monatsbuchungen bei späteren Updates oder
  Löschungen unabhängig).
- Bei `create_expense` / `update_expense` warnt der Service, sobald die
  Jahressumme aller aktiven `other`-Buchungen `4.500,00 EUR` übersteigt.
- **`euer summary`** berechnet für `commute_allowance` im Berichtsjahr:
  - Summe der `private_car`-Buchungen: voll abziehbar.
  - Summe der `other`-Buchungen: gedeckelt auf maximal **4.500,00 EUR**; bei
    Überschreitung weist `summary` sowohl den erfassten Betrag als auch die
    gesetzliche Kappung auf `4.500,00 EUR` (inkl. nicht abziehbarem Restbetrag)
    transparent aus und rechnet nur den abziehbaren Teil in `GESAMT Ausgaben`
    und `GEWINN/VERLUST` ein.

---

## Vollständigkeit, Belege und Reports (`incomplete`, `receipt check`, `vat-report`)

1. **`euer incomplete list`:**
   Für `eur_key == "commute_allowance"` sind `invoice_date`, `account` und
   `receipt` **nicht** erforderlich. Geprüft werden stattdessen:
   `payment_date`, `commute_distance_km`, `commute_days`, `commute_rate_per_km`,
   `commute_mode`, `commute_route` (plus `reasoning`).
2. **`euer receipt check`:**
   Buchungen mit vollständigen `commute_*`-Angaben werden nicht als beleglos
   gemeldet. Ein optional gesetztes `receipt_name` wird weiterhin normal
   geprüft.
3. **`euer vat-report`:**
   Durch `vat_input = 0.0` und `vat_code = None` entstehen keine
   `missing_vat_code`-Warnungen.

---

## CLI, Import und Export

### CLI: `euer add commute` (und `add expense` / `update expense`)

Neuer dedizierter CLI-Befehl `euer add commute` (setzt intern auf
`create_expense` mit `category = "Entfernungspauschale (Wohnung–Betriebsstätte)"`
auf):

- `--payment-date` / `--date <YYYY-MM-DD>` (Pflicht)
- `--km <int>` (Pflicht, einfache Entfernung in vollen km)
- `--days <int>` (Pflicht, Arbeitstage im Zeitraum)
- `--mode {private-car,other}` (Pflicht)
- `--route <text>` (Pflicht, kurze Strecken-Notiz, z. B. `"Wohnung – Büro"`)
- `--notes <text>`, `--receipt <name>`, `--reasoning <text>`,
  `--assumption <text>`, `--allow-duplicate`
- `vendor` wird automatisch aus `f"Entfernungspauschale: {route}"` abgeleitet
  (oder optional über `--vendor` überschreibbar).

Beispiel:

```bash
euer add commute \
  --date 2026-11-30 \
  --km 18 \
  --days 19 \
  --mode private-car \
  --route "Wohnung – Büro Innenstadt" \
  --reasoning "19 Arbeitstage im November 2026 an der ersten Betriebsstätte mit Privat-PKW"
```

CLI-Ausgabe:
`Ausgabe #42 hinzugefügt: Entfernungspauschale: Wohnung – Büro Innenstadt -129.96 EUR`
`  Entfernungspauschale: 18 km (einfach) × 19 Tage × 0,38 EUR/km = -129,96 EUR (private-car)`

Für Korrekturen unterstützt `euer update expense <ID>` (sowie ein optionaler
Alias `euer update commute <ID>`) die Flags `--km`, `--days`, `--mode`,
`--route`.

### CSV-/JSONL-Import & Export

- `importers.py` unterstützt für `type = "expense"` mit Kategorie
  `Entfernungspauschale (Wohnung–Betriebsstätte)` die optionalen Felder
  `commute_distance_km`, `commute_days`, `commute_rate_per_km`, `commute_mode`,
  `commute_route`.
- `export` (CSV/XLSX) ergänzt die entsprechenden Spalten in `Ausgaben`.

---

## DATEV-Integration (`euer-datev`)

Im Schwester-Repository `euer-datev` werden abgestimmt umgesetzt:

1. **Schema-Kompatibilität (`reader.py`):** Neue Core-Migration unterstützen
   und `commute_*`-Felder in `RawTransaction` einlesen.
2. **Kontenmapping (`mapping.py` & `validator.py`):**
   - **Keine automatische Buchung auf `4678`/`4680`** (diese SKR03-Konten sind im
     DATEV-Standard statistische Konten für Fahrzeuge im *Betriebsvermögen*).
   - Stattdessen Auflösung über explizites `[[ledger_accounts]]` /
     `[datev.ledger_accounts]` (DATEV-Kontenzweck *„Entfernungspauschale für
     betrieblich genutzte zum Privatvermögen gehörende Fahrzeuge“*). Fehlt ein
     konfiguriertes Konto, gibt `validator.py` eine klare Warnung aus, statt
     still auf ein falsches Kfz-Konto zu buchen.
   - Bei `commute_mode == "private_car"` ist das Gegenkonto über
     `is_private_paid` die Privateinlage (`1890` SKR03 / `2180` SKR04).
   - Bei `commute_mode == "other"` (kein `is_private_paid`, kein Bankkonto)
     kein falsches Fallback auf `1200 Bank` oder `1890`/`2180` Privateinlage und
     kein `MISSING_PAYMENT_ACCOUNT`:
     - Ist `[datev.accounts].commute_other` explizit konfiguriert, wird gegen
       dieses Verrechnungskonto exportiert (inkl. Warnung
       `COMMUTE_OTHER_CAP_EXCEEDED` bei Überschreitung von `4.500,00 EUR/Jahr`).
     - Ist `[datev.accounts].commute_other` nicht konfiguriert, wird der
       Vorgang aus dem EXTF-Stapel ausgeschlossen (`commute_other_direct_eur`)
       und mit `INFO` (`COMMUTE_OTHER_DIRECT_EUR`, inkl. Deckel-Hinweis
       > 4.500 EUR) zur direkten Übernahme in Anlage EÜR Zeile 74 ausgewiesen.
   - `bu_schluessel = BU_EMPTY`, kein `MISSING_RECEIPT`-Warning bei
     vollständigen `commute_*`-Angaben.

---

## Agenten-Skill & Dokumentation

Bei Implementierung zu aktualisieren:

- `docs/skills/euer-buchhaltung/references/domain_rules.md`: Neuer Abschnitt
  **„Entfernungspauschale (Wohnung – erste Betriebsstätte)“**:
  - Prüfung vorab: Liegt überhaupt eine auswärtige *erste Betriebsstätte* vor
    (Abgrenzung zu Homeoffice und Auswärtstätigkeiten nach Spec 031)?
  - Abfrage durch den Agenten: einfache Straßenentfernung (auf volle km
    abgerundet), tatsächliche Arbeitstage vor Ort (ohne Homeoffice/Urlaub/Krank),
    Fortbewegungsart (`private-car` vs. `other`), kurze Strecken-Notiz.
  - Hinweis auf fehlende Doppelabsetzung mit ÖPNV-Tickets (§ 9 Abs. 2 EStG)
    und Geltungsstand (vorerst ab 2026).
- `docs/skills/euer-buchhaltung/references/cli_reference.md`,
  `docs/USER_JOURNEY.md`, `DEVELOPMENT.md`, `docs/RELEASE_NOTES.md`.

---

## Akzeptanzkriterien

1. `euer add commute --date 2026-11-30 --km 18 --days 19 --mode private-car --route "Wohnung – Büro" --reasoning "..."`
   erzeugt eine Ausgabe über `-129.96 EUR` in
   `Entfernungspauschale (Wohnung–Betriebsstätte)` mit `commute_rate_per_km = 0.38`,
   `vat_input = 0.0`, `is_private_paid = 1`, `private_classification = "category_rule"`
   und `account = NULL`.
2. Bei `--mode other` wird `is_private_paid = 0` gesetzt; übersteigt die
   Jahressumme aller `other`-Buchungen `4.500,00 EUR` (z. B. 25 km × 220 Tage ×
   0,38 EUR = 2.090,00 EUR vs. 60 km × 220 Tage × 0,38 EUR = 5.016,00 EUR),
   warnt `add commute` und `euer summary` kappt den abziehbaren Gewinnabzug
   für `other` auf `4.500,00 EUR` bei transparentem Ausweis der Kappung.
3. Ein `payment_date` außerhalb 2026 (z. B. 2025 oder 2027 vor Freigabe) wird
   mit `commute_unsupported_year` abgewiesen; nicht-ganzzahlige km, `--vat > 0`,
   `--rc` oder ein betriebliches `--account` werden ebenfalls abgewiesen.
4. `euer incomplete list` und `euer receipt check` melden eine vollständige
   `commute`-Buchung nicht als unvollständig bzw. beleglos; fehlende
   `commute_*`-Angaben werden gezielt angezeigt.
5. `euer vat-report` erzeugt im Standardmodus keine `missing_vat_code`-Warnung.
6. `euer summary` weist die Position mit der geprüften 2026-Zeile der Anlage
   EÜR aus; `euer private-summary` zählt nur `private_car`-Buchungen (nicht
   `other`) zu den Privateinlagen.
7. `update expense` bzw. `update commute` aktualisiert `commute_*`-Felder
   atomar mit Audit-Eintrag und `DECISION_FIELDS`-Prüfung.
8. Migration `014_commute_allowance_fields` (bzw. `013` bei vorgezogener
   Umsetzung) ist idempotent und belässt Bestandsdaten unverändert.
