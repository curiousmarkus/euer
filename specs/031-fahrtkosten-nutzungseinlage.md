# Spec 031: Fahrtkosten mit Privatfahrzeug (Nutzungseinlage)

## Status

Implementiert

## Ziel

Einzelne betriebliche Auswärtstätigkeiten (Dienstreisen) mit einem **nicht zum
Betriebsvermögen gehörenden Fahrzeug** sollen in `euer` (und kompatibel in
`euer-datev`) ohne Workarounds, falsche Vorsteuer-Warnungen oder künstliche
Beleg-/Bankkonto-Pflichten buchbar sein.

Der Agent erfasst jede Fahrt als einzelne Buchung in der bestehenden Kategorie
`Fahrtkosten (Nutzungseinlage)` (`vehicle_use_contribution`). Die Engine
berechnet oder prüft den Eurobetrag deterministisch, erzwingt `0,00 EUR`
Vorsteuer, speichert die gesetzlich nötigen Eigenbeleg-Angaben direkt an der
Buchung und hält die spiegelbildliche Erfassung als Privateinlage konsistent.

---

## Umfang und Produktgrenze

### Enthalten (Scope)

- **Einzelbuchungen** betrieblicher Auswärtstätigkeiten (Kundenbesuche,
  Termine, betriebliche Besorgungsfahrten) mit einem privaten Fahrzeug
  (≤ 50 % betriebliche Nutzung, nicht ins Betriebsvermögen eingelegt,
  R 4.2 EStR).
- **Kilometerpauschalen und individueller Kilometersatz:**
  - `car` (Pkw / Kraftwagen): **0,30 EUR/km** (Standard)
  - `motorcycle` (andere motorbetriebene Fahrzeuge wie Motorrad, Moped,
    S-Pedelec > 25 km/h): **0,20 EUR/km**
  - `custom`: individuell ermittelter Kilometersatz (z. B. bei Nachweis
    tatsächlicher Kosten per Fahrtenbuch)
- **Strukturierter Eigenbeleg an `expenses`:** Datum, konkrete Strecke/Ziel,
  betrieblicher Anlass, gefahrene Kilometer (Hin- und Rückweg), Fahrzeugtyp
  und Kilometersatz.
- **Saubere Integration** in `add`, `update`, `list`, `show`, `incomplete`,
  `receipt check`, `vat-report`, `summary`, `private-summary`, `import`,
  `export`, Audit/Decisions und `euer-datev`.

### Ausdrücklich nicht enthalten (Out of Scope)

- **Entfernungspauschale (Wohnung ↔ erste Betriebsstätte, § 4 Abs. 5 Satz 1
  Nr. 6 EStG i. V. m. § 9 Abs. 1 Satz 3 Nr. 4 EStG, ab 2026: 0,38 EUR/km ab
  dem 1. km):** Separate EÜR-Zeilen (2025: 72/73; 2026: 73/74), einfache
  Entfernung statt gefahrener km. **Backlog-Notiz** in `DEVELOPMENT.md`.
- **Sammelbuchungen / Monats-Fahrtenlisten:** Der Agent bucht mehrere Fahrten
  zunächst jeweils als eigene Einzelbuchungen. Eine optionale Sammelbuchung
  mit angehängtem Fahrtenliste-PDF kann bei Bedarf später ergänzt werden.
- **Fahrzeuge im Betriebsvermögen (> 50 % betriebliche Nutzung bzw.
  gewillkürtes Betriebsvermögen):** Keine 1-%-Regelung, keine laufenden
  Kfz-Kosten-Aufteilung, keine Fahrtenbuch-Gesamtkostenrechnung.
- **Reisenebenkosten & andere Verkehrsmittel:** Parkgebühren, Maut, Bahn,
  ÖPNV, Flug und Hotel bleiben in `Übernachtungs- und Reisenebenkosten`
  (`travel_accommodation`). Fahrrad / Pedelec ≤ 25 km/h hat nach BRKG keinen
  pauschalen Kilometersatz.

---

## Rechtliche und steuerliche Grundlage

1. **Betriebliche Auswärtstätigkeiten mit Privatfahrzeug:**
   - [§ 4 Abs. 4 EStG](https://www.gesetze-im-internet.de/estg/__4.html),
     R 4.12 EStR i. V. m. § 9 Abs. 1 Satz 3 Nr. 4a EStG und § 5 Abs. 1–2 BRKG.
   - Ansatz je tatsächlich gefahrenem Kilometer (Hin- und Rückweg):
     **0,30 EUR/km** für Pkw (§ 5 Abs. 2 BRKG), **0,20 EUR/km** für andere
     motorbetriebene Fahrzeuge (§ 5 Abs. 1 BRKG) oder nachgewiesener
     individueller Kilometersatz.
   - Sämtliche laufenden Fahrzeugkosten (Treibstoff, Versicherung, Steuer,
     Wartung, AfA) sind mit der Pauschale abgegolten.
2. **Anlage EÜR & spiegelbildliche Einlage (ELSTER-Plausibilität):**
   - Amtliche Position *„Fahrtkosten für nicht zum Betriebsvermögen gehörende
     Fahrzeuge (Nutzungseinlage)“* (Kennzahl 147):
     [Anlage EÜR 2025](https://www.bundesfinanzministerium.de/Content/DE/Downloads/BMF_Schreiben/Steuerarten/Einkommensteuer/2025-08-29-anlage-EUER-2025.pdf?__blob=publicationFile&v=2)
     **Zeile 71**,
     [Anlage EÜR 2026](https://www.bundesfinanzministerium.de/Content/DE/Downloads/BMF_Schreiben/Steuerarten/Einkommensteuer/2026-09-01-anlage-EUER-2026.pdf?__blob=publicationFile&v=4)
     **Zeile 72**.
   - Spiegelbildliche Erfassung als Privateinlage (§ 4 Abs. 1, Abs. 4a EStG;
     2025 Zeile 107 / 2026 Zeile 108) bleibt zwingend, da ELSTER die Abgabe
     abweist, sobald die Nutzungseinlage-Fahrtkosten die erklärten Einlagen
     übersteigen ([ELSTER-Hilfe Anlage EÜR](https://www.elster.de/eportal/helpGlobal?themaGlobal=help_euer_ufa_77_2025)).
     Dies erfolgt bereits über `is_private_paid = 1` (`category_rule`).
3. **Umsatzsteuer (§ 15 UStG):**
   - Aus Kilometerpauschalen (und reinen Nutzungseinlagen ohne Rechnung nach
     § 14 UStG) ist nach
     [§ 15 UStG](https://www.gesetze-im-internet.de/ustg_1980/__15.html)
     **keine Vorsteuer abziehbar** (`vat_input = 0.0`).
4. **Aufzeichnungspflichten (Eigenbeleg / GoBD):**
   - Erforderlich ist eine zeitnahe Dokumentation je Fahrt mit **Datum**,
     **konkretem Ziel/Strecke** (Name/Ort, keine Pauschalangaben),
     **betrieblichem Anlass** und **gefahrenen Kilometern**.

---

## Datenmodell und Migration (`013_vehicle_use_fields`)

### Additive Spalten an `expenses`

`expenses` erhält fünf optionale Spalten (für alle Bestandsdaten und andere
Kategorien `NULL`):

| Spalte | Typ / Constraint | Bedeutung |
|---|---|---|
| `trip_distance_km` | `REAL CHECK(trip_distance_km IS NULL OR trip_distance_km > 0)` | Gefahrene Kilometer (gesamt, inkl. Hin-/Rückfahrt) |
| `trip_rate_per_km` | `REAL CHECK(trip_rate_per_km IS NULL OR trip_rate_per_km > 0)` | Angesetzter Kilometersatz in EUR (z. B. `0.30`, `0.20`) |
| `trip_vehicle_type` | `TEXT CHECK(trip_vehicle_type IS NULL OR trip_vehicle_type IN ('car', 'motorcycle', 'custom'))` | Fahrzeugtyp bzw. Pauschalenart |
| `trip_route` | `TEXT` | Konkrete Strecke / Start und Ziel |
| `trip_purpose` | `TEXT` | Konkreter betrieblicher Anlass |

- `expenses.amount_eur` bleibt weiterhin der signierte (negative) Gesamtbetrag
  in EUR, damit `summary`, `private-summary`, `export` und `euer-datev`
  durchgängig ohne Sonderabfragen rechnen können.
- `DECISION_FIELDS` in `euercli/services/decisions.py` nimmt alle fünf Spalten
  auf, sodass nachträgliche fachliche Änderungen ohne neue Begründung
  `decision_status = 'stale'` setzen.

### Migration `013_vehicle_use_fields`

- Additive Migration auf `expenses` in `euercli/migrations.py` und synchron in
  `euercli/schema.py`.
- Wiederholbar/idempotent bei `euer init`; kein Backfill bestehender Daten
  (bestehende `Fahrtkosten (Nutzungseinlage)`-Buchungen bleiben betragsmäßig
  unverändert und behalten `NULL` in den neuen Spalten).
- Abstimmung mit `euer-datev`: `reader.py` ergänzt `SCHEMA_013 =
  "013_vehicle_use_fields"` in `KNOWN_MIGRATIONS` und `SUPPORTED_SCHEMAS`.

---

## Service Layer und Validierung (`services/vehicle_use.py` & `services/expenses.py`)

Die gesamte Fachlogik liegt in einem kleinen, CLI-unabhängigen Modul
`euercli/services/vehicle_use.py` (analog zu `services/entertainment.py`) und
wird von `create_expense`, `update_expense` und `importers.py` verwendet.

### 1. Betragsberechnung und Abgleich

- Pauschalsätze (`Decimal`):
  - `car` → `Decimal("0.30")`
  - `motorcycle` → `Decimal("0.20")`
  - `custom` → expliziter `trip_rate_per_km > 0` erforderlich.
- Ist `trip_vehicle_type` auf `car` oder `motorcycle` gesetzt und wird ein
  abweichender `trip_rate_per_km` übergeben → `ValidationError`
  (`vehicle_rate_type_mismatch`) mit Hinweis auf `--vehicle-type custom`.
- Wird `trip_distance_km` übergeben, gilt als Standard-Fahrzeugtyp `car`
  (sofern `trip_vehicle_type` nicht gesetzt ist).
- Berechnung in Cent (`ROUND_HALF_UP`):
  `expected_amount = -(Decimal(km) * Decimal(rate)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`
- Ist `amount_eur` beim Anlegen nicht angegeben, aber `trip_distance_km`
  vorhanden, setzt der Service `amount_eur = float(expected_amount)`.
- Werden sowohl `trip_distance_km` als auch `amount_eur` übergeben, prüft der
  Service auf Cent-Übereinstimmung (`abs(Decimal(amount_eur) - expected_amount)
  == 0`). Bei Abweichung → `ValidationError` (`vehicle_use_amount_mismatch`).
- Für jede Buchung in `Fahrtkosten (Nutzungseinlage)` gilt: `amount_eur < 0`
  (positive Beträge/Erstattungen werden abgewiesen:
  `invalid_vehicle_use_sign`).
- Warnhinweise (`warnings_out`):
  - Bei `trip_vehicle_type == "custom"` weist der Service auf die Pflicht zum
    Einzelnachweis der tatsächlichen Fahrzeuggesamtkosten (Fahrtenbuch/Belegsammlung)
    und das Verbot der Zweckentfremdung für die Entfernungspauschale hin.
  - Fehlt ein vollständiger strukturierter Eigenbeleg (`--km`, `--route`,
    `--purpose`), warnt der Service direkt bei Anlage/Aktualisierung, sodass
    die fehlenden Felder zeitnah ergänzt werden können.

### 2. Kategoriensperre und Steuer-Guardrails

- `trip_*`-Felder sind ausschließlich für die Kategorie
  `Fahrtkosten (Nutzungseinlage)` (`vehicle_use_contribution`) zulässig; bei
  jeder anderen Kategorie → `ValidationError`
  (`vehicle_use_fields_require_category`).
- Für `vehicle_use_contribution` gilt verbindlich (sowohl im `small_business`-
  als auch im `standard`-Modus):
  - `rc_type` muss `"none"` sein (`--rc` wird mit `ValidationError`
    abgewiesen: `unsupported_vehicle_use_reverse_charge`).
  - `vat_input` wird automatisch auf `0.0` gesetzt, `vat_output = 0.0`,
    `vat_rate = None`, `vat_code = None`.
  - Explizites `--vat > 0` oder `--vat-rate > 0` (7 oder 19) wird mit
    `ValidationError` (`vehicle_use_vat_not_allowed`) abgewiesen.
  - `--vat 0` oder `--vat-rate 0` bleibt als kompatible Null-Bestätigung
    zulässig.
  - Durch `vat_input = 0.0` entfällt im `vat-report` im Standardmodus die
    bisherige falsche Warnung `missing_vat_code`.

### 3. Zahlungskonto, Datum und Privateinlage

- Bei `vehicle_use_contribution` fließt kein Geld von einem betrieblichen
  Bankkonto ab:
  - `default_account` aus `[accounts].default` darf **nicht** still auf diese
    Buchungen angewendet werden, sofern es sich um ein betriebliches Konto
    handelt; ohne explizite Angabe bleibt `account = None` (bzw. unverändert,
    wenn explizit ein konfiguriertes Privatkonto oder `privat` übergeben
    wird).
  - Die Angabe eines nicht-privaten Bankkontos (z. B. `--account giro`) wird
    bei `vehicle_use_contribution` mit `ValidationError`
    (`vehicle_use_business_account_not_allowed`) abgewiesen, damit
    Bankkontenabgleiche (`reconcile account`) sauber bleiben.
- `is_private_paid` wird weiterhin über `category_rule` auf `True` gesetzt
  (`private_classification = "category_rule"`).
- `--payment-date` (oder `--date`) repräsentiert das Fahrtdatum für die
  EÜR-Zuordnung. `invoice_date` bleibt optional und muss nicht gesetzt sein.

### 4. Duplikatprüfung

- `compute_hash()` bleibt für bestehende Datensätze unverändert.
- Bei mehreren Fahrten am selben Tag mit gleicher Distanz (gleicher
  Eurobetrag) schützt die bestehende `vendor`-Unterscheidung (z. B.
  `Fahrt: München – Augsburg`) bzw. `--allow-duplicate` bei gleichen
  Strecken am selben Tag (z. B. zwei getrennte Fahrten zum selben Kunden,
  mit Begründung dokumentiert).

---

## Vollständigkeit, Belege und Reports (`incomplete`, `receipt check`, `vat-report`)

1. **`euer incomplete list` (`euercli/commands/incomplete.py`):**
   Für `eur_key == "vehicle_use_contribution"` gelten eigene Regeln statt der
   Standard-Ausgabenpflichten:
   - `invoice_date` ist **nicht** erforderlich.
   - `account` ist **nicht** erforderlich.
   - `receipt` (externe Datei) ist **nicht** erforderlich.
   - Pflichtangaben als strukturierter Eigenbeleg sind stattdessen:
     `payment_date`, `trip_distance_km`, `trip_rate_per_km`, `trip_route`,
     `trip_purpose` (sowie `reasoning` nach bestehender Entscheidungslogik).
   - Fehlt eines der `trip_*`-Felder (z. B. bei Altbuchungen oder unvollständig
     erfassten Fahrten), erscheint der jeweilige Feldname in `Fehlende Felder`.
2. **`euer receipt check` (`euercli/commands/receipt.py`):**
   - Buchungen in `Fahrtkosten (Nutzungseinlage)` ohne `receipt_name` werden
     nicht als fehlender Beleg gemeldet, **wenn** alle vier Eigenbeleg-Felder
     (`trip_distance_km`, `trip_rate_per_km`, `trip_route`, `trip_purpose`)
     vorhanden sind.
   - Ist optional ein `receipt_name` hinterlegt (z. B. Fahrten-PDF), wird
     dessen physische Existenz normal geprüft.
3. **`euer vat-report` (`euercli/services/vat_report.py`):**
   - Da `vat_input == 0.0` und `vat_code is None`, werden diese Buchungen im
     `vat-report` sauber ohne `missing_vat_code`-Warnung übersprungen.

---

## CLI, Import und Export

### CLI (`add expense` & `update expense`)

Neue optionale Flags:

- `--km <float>`: Gefahrene Kilometer (gesamt)
- `--vehicle-type {car,motorcycle,custom}`: Fahrzeugtyp (Default `car`, wenn
  `--km` übergeben wird)
- `--trip-rate <float>`: Kilometersatz in EUR (Pflicht bei `custom`, sonst
  Abgleich mit `0.30`/`0.20`)
- `--route <text>`: Konkrete Strecke / Ziel (z. B. `"München – Augsburg – München"`)
- `--purpose <text>`: Betrieblicher Anlass (z. B. `"Kundentermin Firma XY"`)

Komfortverhalten bei `euer add expense`:
- Wenn `--km` angegeben ist und weder `--category` noch `--ledger-account`
  gesetzt wurden, wird automatisch `Fahrtkosten (Nutzungseinlage)` gewählt.
- `--amount` ist optional, sobald `--km` angegeben wird (Betrag wird durch
  den Service berechnet).
- `--vendor` darf entfallen, wenn `--route` angegeben wird; Default ist dann
  `f"Fahrt: {route}"` (auf sinnvolle Länge getrimmt).

Beispiel:

```bash
euer add expense \
  --date 2026-11-10 \
  --km 120 \
  --route "München – Augsburg – München" \
  --purpose "Projektmeeting Kunde XY" \
  --reasoning "Betriebliche Auswärtstätigkeit mit Privat-PKW (Hin- und Rückfahrt)"
```

CLI-Ausgabe ergänzt eine kompakte Zusammenfassungszeile (analog Bewirtung):
`  Fahrtkosten: 120 km × 0,30 EUR/km (car) | Strecke: München – Augsburg – München | Anlass: Projektmeeting Kunde XY`

### CSV-/JSONL-Import (`euercli/importers.py`)

Optionale Spalten/Keys (mit deutschen/englischen Aliasen):
- `trip_distance_km` / `km` / `Kilometer`
- `trip_vehicle_type` / `vehicle_type` / `Fahrzeugtyp`
- `trip_rate_per_km` / `trip_rate` / `Kilometersatz`
- `trip_route` / `route` / `Strecke`
- `trip_purpose` / `purpose` / `Anlass`

### Export (`euercli/commands/export.py`)

- `EÜR_..._Ausgaben.csv` und `EÜR_..._Ausgaben.xlsx` ergänzen die fünf
  optionalen Spalten (`Kilometer`, `Kilometersatz`, `Fahrzeugtyp`, `Strecke`,
  `Anlass`).

---

## DATEV-Integration (`euer-datev`)

Im Schwester-Repository `euer-datev` werden abgestimmt umgesetzt:

1. **Schema-Kompatibilität (`reader.py`):**
   `SCHEMA_013 = "013_vehicle_use_fields"` unterstützen und die neuen
   `trip_*`-Felder in `RawTransaction` einlesen.
2. **Sachkonto-Mapping (`constants.py` & `mapping.py`):**
   - Fallback für `"fahrtkosten (nutzungseinlage)"` in
     `SKR03_EXPENSE_FALLBACKS` (`4673`) und `SKR04_EXPENSE_FALLBACKS` (`6673`)
     ergänzen (weiterhin über `[[ledger_accounts]]` überschreibbar, z. B. auf
     `4595`).
   - Gegenkonto bleibt über `is_private_paid` das Privateinlagen-Konto
     (`1890` SKR03 / `2180` SKR04).
   - `bu_schluessel` zwingend leer (`BU_EMPTY`).
3. **Validierung (`validator.py`):**
   - Für `Fahrtkosten (Nutzungseinlage)` ohne `receipt_name` kein
     `MISSING_RECEIPT`-Warning erzeugen, sofern die strukturierten
     Eigenbeleg-Felder (`trip_distance_km`, `trip_rate_per_km`, `trip_route`,
     `trip_purpose`) vollständig sind.
   - Kein `MISSING_PAYMENT_ACCOUNT`-Warning (da Gegenkonto über
     `is_private_paid` eindeutig Privateinlage ist).

---

## Agenten-Skill & Dokumentation

Bei Implementierung zu aktualisieren:

- **Agenten-Skill & Dokumentation:**
  - `docs/skills/euer-buchhaltung/references/domain_rules.md`: Neuer Abschnitt
    **„Fahrtkosten (Nutzungseinlage mit Privatfahrzeug)“** mit Pflichtfragen
    (Datum, Start/Ziel, Hin-/Rückfahrt, km, Anlass, Fahrzeugtyp), Vorsteuer-0-Regel
    und Abgrenzung zu Betriebsvermögen (> 50 %), ÖPNV/Parken (`Übernachtungs- und
    Reisenebenkosten`) und Entfernungspauschale (out of scope).
  - **Explizites Verbot im Skill:** Wege zwischen Wohnung und erster
    Betriebsstätte (Entfernungspauschale) dürfen **nicht** ersatzweise über
    `--vehicle-type custom` in `Fahrtkosten (Nutzungseinlage)` gebucht werden;
    erkennt der Agent einen regelmäßigen Arbeitsweg zur Betriebsstätte, weist
    er auf die fehlende Unterstützung in `euer` hin, statt falsch in Zeile
    71/72 zu buchen.
- `docs/skills/euer-buchhaltung/references/cli_reference.md`: Neue Flags an
  `add expense` / `update expense` und Import-Spalten.
- `docs/USER_JOURNEY.md`, `DEVELOPMENT.md` (Spec-Tabelle), `docs/RELEASE_NOTES.md`.

---

## Akzeptanzkriterien

1. `euer add expense --date 2026-11-10 --km 120 --route "A – B – A" --purpose "Kundentermin" --reasoning "..."`
   legt ohne `--amount`, `--category`, `--vendor`, `--account`, `--receipt`
   und `--vat` eine gültige Ausgabe über `-36.00 EUR` in
   `Fahrtkosten (Nutzungseinlage)` an, mit `is_private_paid = 1`,
   `private_classification = "category_rule"`, `vat_input = 0.0` und
   `account = NULL` (auch wenn `[accounts].default` konfiguriert ist).
2. `motorcycle` berechnet mit `0.20 EUR/km`; `custom` verlangt expliziten
   `--trip-rate`; Abweichung zwischen `--amount` und `--km × rate` wird
   abgewiesen.
3. Im `standard`- und `small_business`-Steuermodus ist `vat_input = 0.0`;
   `--vat > 0`, `--vat-rate 19`, `--rc eu|third-country`, `amount >= 0` sowie
   nicht-private `--account`-Angaben werden mit klarem `ValidationError`
   abgewiesen.
4. `euer incomplete list` und `euer receipt check` melden eine vollständig
   mit `--km`, `--route`, `--purpose`, `--reasoning` erfasste Fahrt **nicht**
   als unvollständig bzw. beleglos; fehlende `trip_*`-Felder bei
   `Fahrtkosten (Nutzungseinlage)` werden jedoch gezielt als unvollständig
   ausgewiesen.
5. `euer vat-report` erzeugt im Standardmodus keine `missing_vat_code`-Warnung.
6. `euer summary` weist die Summe in Zeile 71 (2025) bzw. Zeile 72 (2026)
   als Betriebsausgabe aus; `euer private-summary` zählt denselben Betrag zu
   den Privateinlagen in Zeile 107 (2025) bzw. Zeile 108 (2026).
7. `update expense` aktualisiert Fahrtdaten konsistent, prüft Betrags- und
   Steuerregeln erneut und markiert veraltete Begründungen gemäß
   `DECISION_FIELDS`.
8. Bestehende `Fahrtkosten (Nutzungseinlage)`-Buchungen bleiben bei Migration
   `013_vehicle_use_fields` unverändert; wiederholtes `euer init` ist
   idempotent.
9. `euer-datev` liest `SCHEMA_013`, mappt `Fahrtkosten (Nutzungseinlage)` auf
   `4673`/`6673` gegen `1890`/`2180` ohne BU-Schlüssel und meldet bei
   vollständigem Eigenbeleg kein `MISSING_RECEIPT` oder `FALLBACK_KONTO_USED`.
