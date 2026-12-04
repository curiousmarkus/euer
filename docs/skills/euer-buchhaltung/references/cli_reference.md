# CLI-Referenz

Alle Core-Befehle der aktiven CLI. Globale Optionen stehen vor dem Befehl;
`--ignore-skill-version` darf auch am Ende stehen. Plugin-Befehle sind hier nicht enthalten.
Für den Ablauf gilt [SKILL.md](../SKILL.md#arbeitsablauf), für die fachliche
Einordnung gelten die [Fachregeln](domain_rules.md). Diese Referenz beschreibt
die CLI-Syntax und Ausgabe, nicht die Buchungsentscheidung.

## Globale Optionen

| Argument | Bedeutung |
|---|---|
| `--version` | Zeigt die installierte Version an |
| `--db` | Pfad zur Datenbank (Standard: ./euer.db oder Projekt-Config) |
| `--config` | Alternative Config für `datev`-Befehle (auch vor `datev` möglich) |
| `--ignore-skill-version` | Umgeht die Skill-Versionssperre für diesen Aufruf |

### euer init

Initialisiert oder aktualisiert die Datenbank

**Syntax:** `euer init [-h] [--create] [--dry-run] [--json] [--save-db-path]`

**Voraussetzung:** Keine Datenbank für Diagnose/Einrichtung erforderlich; Skill-Bestätigung für `init` und interaktives `setup`. `setup --set skill.version` ist ungeblockt.
**Ausgabe:** Migrations- oder Preflight-Bericht; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--create` | Erlaubt die bestätigte Neuanlage einer Datenbank am gewählten Pfad |
| `--dry-run` | Führt Migrationen nur zur Probe aus und zeigt den Plan an, ohne Daten zu verändern |
| `--json` | Gibt den Migrationsbericht oder Dry-Run als JSON aus |
| `--save-db-path` | Speichert den mit --db gewählten Pfad dauerhaft in der Projekt-Config |

**Beispiel:** `euer init --create`

### euer setup

Ersteinrichtung (interaktiv oder --set KEY VALUE)

**Syntax:** `euer setup [-h] [--set KEY VALUE]`

**Voraussetzung:** Keine Datenbank für Diagnose/Einrichtung erforderlich; Skill-Bestätigung für `init` und interaktives `setup`. `setup --set skill.version` ist ungeblockt.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--set` | Setzt einen Config-Wert direkt (z.B. tax.mode small_business) |

**Beispiel:** `euer setup --set skill.version "1.7.0"`

### euer import

Optionale Rechnungsnummern können im CSV-/JSONL-Import als `invoice_number`
oder `Rechnungsnummer` übergeben werden.
Ohne `--allow-duplicate` wird jedes vor Laufbeginn vorhandene aktive Duplikat
höchstens einer Importzeile zugeordnet. Zusätzliche identische Zeilen werden
angelegt: Zwei gleiche BVG-Zahlungen in einer Datei ergeben zwei Ausgaben;
ein Wiederimport derselben Datei überspringt beide vorhandenen Vorkommen.
Prüfe deshalb vor dem Import, ob wiederholte Zeilen getrennte Zahlungen belegen.

Das Zahlungskonto wird normalisiert; fehlt es in der Zeile, gilt der konfigurierte
Default. Ein Treffer auf diesem Konto hat Vorrang vor einem Treffer ohne Konto.
Unterschiedliche bekannte Konten ohne Beleg-/Rechnungsidentität bleiben getrennte
Vorgänge. Ohne effektives Konto führen passende Altbuchungen mit unterschiedlichen
Kontoangaben zum Abbruch mit Kandidaten-IDs. Ergänze das belegte Konto in der Datei.
Historische Buchungen werden dabei nicht ergänzt oder umkontiert.

Verdächtige Duplikate anhand der Rechnungsnummer brechen den gesamten Import
mit Zeilennummer ab. `--allow-duplicate` beziehungsweise `--allow-duplicates`
bestätigt die erneute Erfassung aller Zeilen und umgeht die Duplikatzuordnung
sowie die unscharfe Prüfung. Fachliche Validierung bleibt aktiv, auch für
übersprungene Zeilen. Abweichende bekannte Konten bei identischer Rechnung oder
identischem Beleg bleiben ein Kontokonflikt, auch mit diesem Flag.
Jeder Fehler rollt vorbereitete Buchungen und Audit-Einträge zurück.
`--dry-run` führt dieselben Prüfungen aus und speichert nichts.

CSV und JSONL unterstützen `reasoning` als Freitext. Eine leere CSV-Zelle lässt
die Erklärung offen. JSONL unterstützt zusätzlich `assumptions` als Liste
von Texten zusammen mit einer Begründung. Bei übersprungenen Duplikaten dient
`update` zum Nachtragen. Fehlerhafte Nachweisfelder brechen den gesamten Lauf ab.

Bulk-Import von Transaktionen

**Syntax:** `euer import [-h] [--file FILE] [--format {csv,jsonl}] [--dry-run]
                [--schema] [--allow-duplicate]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Zusammenfassung des Importlaufs (importiert, Duplikate, Fehler); Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--file` | Pfad zur Importdatei (csv|jsonl), '-' für stdin |
| `--format` | Importformat |
| `--dry-run` | Nur prüfen, nichts speichern |
| `--schema` | Zeigt Import-Schema, Beispiele und Alias-Keys |
| `--allow-duplicate`, `--allow-duplicates` | Erfasst alle Vorkommen erneut; Validierung und Kontokonfliktprüfung bleiben aktiv |

**Beispiel:** `euer import --schema`

`euer import --schema` zeigt das aktuelle Importschema und die akzeptierten
Feldnamen. Für CSV/JSONL werden `party`, `amount_eur` und mindestens
`payment_date` oder `invoice_date` benötigt. Ohne `type` wird der Buchungstyp
aus dem Vorzeichen abgeleitet; `date` ist ein Alias für `payment_date`.
Explizit übergebene unbekannte Typen (z. B. `type="transfer"`) brechen den
Import mit Zeilenbezug ab und werden keinesfalls automatisch als Einnahme gebucht.
Exportierte Ausgaben und Einnahmen sind als Importquelle vorgesehen,
`PrivateTransfers` und `Sacheinlagen` nicht. Bankdateien vor dem Import auf
das Schema normalisieren und den Lauf zuerst mit `--dry-run` prüfen.

### euer add

Fügt Transaktion hinzu

**Syntax:** `euer add [-h] {expense,income,private-deposit,private-withdrawal,transfer,commute} ...`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|

**Beispiel:** `euer add --help` zeigt Syntax und Optionen der aktiven Version.

### euer add expense

Ausgabe hinzufügen

**Syntax:** `euer add expense [-h] [--payment-date PAYMENT_DATE]
                     [--invoice-date INVOICE_DATE] --vendor VENDOR
                     [--category CATEGORY] [--ledger-account LEDGER_ACCOUNT]
                     [--amount AMOUNT] [--km DISTANCE_KM]
                     [--vehicle-type {car,motorcycle,custom}]
                     [--trip-rate RATE_PER_KM] [--route ROUTE]
                     [--purpose PURPOSE] [--account ACCOUNT]
                     [--foreign FOREIGN] [--receipt RECEIPT]
                     [--invoice-number INVOICE_NUMBER] [--notes NOTES]
                     [--vat VAT] [--vat-rate {0.0,7.0,19.0}]
                     [--tip ENTERTAINMENT_TIP_EUR]
                     [--entertainment-vat-status {deductible,no_deduction,needs_review}]
                     [--private-paid] [--rc {eu,third-country}] [--force]
                     [--allow-duplicate]
                     [--reasoning TEXT] [--assumption TEXT]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--reasoning` | Fallbezogene Begründung der aktuellen Einordnung |
| `--assumption` | Entscheidungsrelevante Annahme, mehrfach angebbar |
| `--payment-date`, `--date` | Wertstellungsdatum (YYYY-MM-DD) |
| `--invoice-date` | Rechnungsdatum (YYYY-MM-DD) |
| `--vendor` | Lieferant/Zweck (bei `Fahrtkosten (Nutzungseinlage)` optional, wird aus Zweck abgeleitet) |
| `--category` | Kategorie (bei `--km`/`--route`/`--purpose` automatisch `Fahrtkosten (Nutzungseinlage)`) |
| `--ledger-account` | Buchungskonto aus dem Kontenrahmen (setzt Kategorie automatisch) |
| `--amount` | Betrag in EUR (bei Angabe von `--km` und Satz optional, sonst berechnet) |
| `--km` | Gefahrene Kilometer der betrieblichen Einzelfahrt (Nutzungseinlage) |
| `--vehicle-type` | Fahrzeugtyp für Nutzungseinlage: `car` (0,30), `motorcycle` (0,20), `custom` |
| `--trip-rate` | Kilometer-Satz für `--vehicle-type custom` in EUR/km |
| `--route` | Streckenbeschreibung der Einzelfahrt (Eigenbeleg Nutzungseinlage) |
| `--purpose` | Betrieblicher Anlass der Einzelfahrt (Eigenbeleg Nutzungseinlage) |
| `--account` | Bankkonto |
| `--foreign` | Fremdwährungsbetrag |
| `--receipt` | Belegname |
| `--invoice-number` | Optionale Rechnungsnummer |
| `--notes` | Bemerkung |
| `--vat` | Belegter abziehbarer Vorsteuerbetrag in EUR (bei Bewirtung ausdrücklich geprüft) |
| `--vat-rate` | Vorsteuer-Steuersatz (0, 7, 19) |
| `--tip` | Im Zahlbetrag enthaltenes freiwilliges Trinkgeld (nur Bewirtung) |
| `--entertainment-vat-status` | Vorsteuerstatus bzw. Prüfbedarf der Bewirtung |
| `--private-paid` | Markiert Ausgabe als privat bezahlt (Sacheinlage) |
| `--rc` | Reverse-Charge mit Jurisdiktion: eu oder third-country |
| `--force` | Erzwingt Buchung trotz Schwellenwert-Überschreitung oder möglicher Duplikate |
| `--allow-duplicate` | Erlaubt mögliches Duplikat trotz Ähnlichkeit |

**Beispiel:** `euer add expense --date 2026-01-15 --vendor "Hosting" --category "Laufende EDV-Kosten" --amount -10.00`

### euer add income

Einnahme hinzufügen

**Syntax:** `euer add income [-h] [--payment-date PAYMENT_DATE]
                    [--invoice-date INVOICE_DATE] --source SOURCE
                    [--category CATEGORY] [--ledger-account LEDGER_ACCOUNT]
                    --amount AMOUNT [--account ACCOUNT] [--foreign FOREIGN]
                    [--receipt RECEIPT] [--invoice-number INVOICE_NUMBER]
                    [--notes NOTES] [--vat VAT] [--vat-rate {0.0,7.0,19.0}]
                    [--tax-free] [--force] [--allow-duplicate]
                     [--reasoning TEXT] [--assumption TEXT]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--reasoning` | Fallbezogene Begründung der aktuellen Einordnung |
| `--assumption` | Entscheidungsrelevante Annahme, mehrfach angebbar |
| `--payment-date`, `--date` | Wertstellungsdatum (YYYY-MM-DD) |
| `--invoice-date` | Rechnungsdatum (YYYY-MM-DD) |
| `--source` | Quelle/Zweck |
| `--category` | Kategorie |
| `--ledger-account` | Buchungskonto aus dem Kontenrahmen (setzt Kategorie automatisch) |
| `--amount` | Betrag in EUR |
| `--account` | Bankkonto/Zahlungskonto |
| `--foreign` | Fremdwährungsbetrag |
| `--receipt` | Belegname |
| `--invoice-number` | Optionale Rechnungsnummer |
| `--notes` | Bemerkung |
| `--vat` | Umsatzsteuer-Betrag (für Regelb.) |
| `--vat-rate` | USt-Satz für Ausgangsumsätze (0, 7, 19) |
| `--tax-free` | Steuerfreie oder nicht steuerbare Einnahme nach fachlicher Prüfung |
| `--force` | Erzwingt Buchung trotz Schwellenwert-Überschreitung oder möglicher Duplikate |
| `--allow-duplicate` | Erlaubt mögliches Duplikat trotz Ähnlichkeit |

**Beispiel:** `euer add income --date 2026-01-20 --source "Kunde" --amount 150.00`

### euer add private-deposit

Privateinlage hinzufügen

**Syntax:** `euer add private-deposit [-h] --date DATE --amount AMOUNT
                             --description DESCRIPTION [--account ACCOUNT]
                             [--notes NOTES]
                             [--related-expense-id RELATED_EXPENSE_ID]
                     [--reasoning TEXT] [--assumption TEXT]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--reasoning` | Fallbezogene Begründung der aktuellen Einordnung |
| `--assumption` | Entscheidungsrelevante Annahme, mehrfach angebbar |
| `--date` | Datum (YYYY-MM-DD) |
| `--amount` | Betrag in EUR (positiv) |
| `--description` | Beschreibung |
| `--account` | Betriebliches Zielkonto (optional) |
| `--notes` | Bemerkung |
| `--related-expense-id` | Optionale Referenz auf Ausgabe-ID |

**Beispiel:** `euer add private-deposit --help` zeigt Syntax und Optionen der aktiven Version.

### euer add private-withdrawal

Privatentnahme hinzufügen

**Syntax:** `euer add private-withdrawal [-h] --date DATE --amount AMOUNT
                                --description DESCRIPTION [--account ACCOUNT]
                                [--notes NOTES]
                                [--related-expense-id RELATED_EXPENSE_ID]
                     [--reasoning TEXT] [--assumption TEXT]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--reasoning` | Fallbezogene Begründung der aktuellen Einordnung |
| `--assumption` | Entscheidungsrelevante Annahme, mehrfach angebbar |
| `--date` | Datum (YYYY-MM-DD) |
| `--amount` | Betrag in EUR (positiv) |
| `--description` | Beschreibung |
| `--account` | Betriebliches Quellkonto (optional) |
| `--notes` | Bemerkung |
| `--related-expense-id` | Optionale Referenz auf Ausgabe-ID |

**Beispiel:** `euer add private-withdrawal --help` zeigt Syntax und Optionen der aktiven Version.

### euer add transfer

Internen Transfer zwischen Betriebskonten hinzufügen

**Syntax:** `euer add transfer [-h] --from SOURCE_ACCOUNT --to TARGET_ACCOUNT
                        --amount AMOUNT [--date SOURCE_DATE]
                        [--target-date TARGET_DATE] [--reference REFERENCE]
                        [--fee-expense-id FEE_EXPENSE_ID] [--notes NOTES]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--from` | Geschäftliches Quellkonto |
| `--to` | Geschäftliches Zielkonto |
| `--amount` | Überwiesener Nettobetrag in EUR (> 0) |
| `--date`, `--source-date` | Quell-Wertstellungsdatum (YYYY-MM-DD) |
| `--target-date` | Ziel-Wertstellungsdatum (YYYY-MM-DD) |
| `--reference` | Externe Transferreferenz (z. B. Stripe Payout-ID) |
| `--fee-expense-id` | Optionale ID einer verknüpften Auszahlungsgebühr auf dem Quellkonto |
| `--notes` | Bemerkung |

**Beispiel:** `euer add transfer --from stripe --to giro --amount 464.00 --date 2026-02-01 --target-date 2026-02-02 --reference po_123`

### euer add commute

Entfernungspauschale (Wohnung – erste Betriebsstätte) erfassen (aktuell ab 2026 mit 0,38 EUR/km)

**Syntax:** `euer add commute [-h] [--payment-date PAYMENT_DATE] --km DISTANCE_KM
                       --days DAYS --mode {private-car,other} --route ROUTE
                       [--vendor VENDOR] [--notes NOTES] [--receipt RECEIPT]
                       [--force] [--allow-duplicate]
                       [--reasoning TEXT] [--assumption TEXT]`

**Voraussetzung:** Passende Skill-Bestätigung, eine vorhandene Datenbank und Zahlungsdatum im unterstützten Zeitraum (`2026`).
**Ausgabe:** Deutschsprachige Bestätigung mit Berechnungsnachweis; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--reasoning` | Fallbezogene Begründung der aktuellen Einordnung |
| `--assumption` | Entscheidungsrelevante Annahme, mehrfach angebbar |
| `--payment-date`, `--date` | Wertstellungs-/Zeitraumdatum (YYYY-MM-DD, Pflicht) |
| `--km` | Einfache Entfernung in vollen Kilometern (`int > 0`) |
| `--days` | Arbeitstage im Zeitraum (`int > 0`) |
| `--mode` | Verkehrsmittel (`private-car`: Privat-PKW, ungedeckelt, Nutzungseinlage; `other`: ÖPNV/Bahn/Rad, Jahresdeckel 4.500 EUR in `summary`) |
| `--route` | Kurze Streckennotiz (z. B. `"Wohnung – Büro Innenstadt"`) |
| `--vendor` | Optionaler Buchungstext (Standard: `Entfernungspauschale: <route>`) |
| `--notes` | Optionale Bemerkung |
| `--receipt` | Optionaler Belegname |
| `--force` | Erzwingt Buchung trotz Schwellenwert-Überschreitung (> 5.000 EUR) |
| `--allow-duplicate` | Erlaubt mögliches Duplikat trotz Ähnlichkeit |

**Beispiel:** `euer add commute --date 2026-11-30 --km 18 --days 19 --mode private-car --route "Wohnung – Büro Innenstadt" --reasoning "19 Arbeitstage im November 2026 mit Privat-PKW"`

### euer list

Listet Daten

**Syntax:** `euer list [-h] [--trash]
              {expenses,income,categories,ledger-accounts,private-deposits,private-withdrawals,private-transfers} ...`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle oder CSV je nach Option; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--trash` | Gelöschte Einträge (Papierkorb) anzeigen |

**Beispiel:** `euer list --help` zeigt Syntax und Optionen der aktiven Version.

### euer list expenses

Ausgaben anzeigen

**Syntax:** `euer list expenses [-h] [--year YEAR] [--month MONTH]
                       [--category CATEGORY] [--account ACCOUNT]
                       [--format {table,csv}] [--full] [--trash]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle oder CSV je nach Option; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--year` | Jahr filtern (default: aktuelles) |
| `--month` | Monat filtern (1-12) |
| `--category` | Kategorie filtern |
| `--account` | Konto filtern |
| `--format` | Ausgabeformat (`table` oder `csv`) |
| `--full` | Tabellenansicht mit zusätzlichen Spalten (Konto, Beleg, Fremdwährung, Notiz) |
| `--trash` | Nur gelöschte Ausgaben anzeigen |

**Beispiel:** `euer list expenses --year 2026`

### euer list income

Einnahmen anzeigen

**Syntax:** `euer list income [-h] [--year YEAR] [--month MONTH] [--category CATEGORY]
                     [--account ACCOUNT] [--format {table,csv}] [--full] [--trash]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle oder CSV je nach Option; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--year` | Jahr filtern (default: aktuelles) |
| `--month` | Monat filtern (1-12) |
| `--category` | Kategorie filtern |
| `--account` | Konto filtern |
| `--format` | Ausgabeformat (`table` oder `csv`) |
| `--full` | Tabellenansicht mit zusätzlichen Spalten (Konto, Beleg, Fremdwährung, Notiz) |
| `--trash` | Nur gelöschte Einnahmen anzeigen |

**Beispiel:** `euer list income --year 2026`

### euer list categories

Kategorien anzeigen

**Syntax:** `euer list categories [-h] [--type {expense,income}] [--year YEAR]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--type` | Typ filtern |
| `--year` | Geprüftes Formularjahr anzeigen |

**Beispiel:** `euer list categories --year 2026`

### euer list ledger-accounts

Kontenrahmen anzeigen

**Syntax:** `euer list ledger-accounts [-h] [--category CATEGORY]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Textübersicht nach Kategorien; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--category` | Kategorie filtern |

**Beispiel:** `euer list ledger-accounts`

### euer list private-deposits

Privateinlagen anzeigen

**Syntax:** `euer list private-deposits [-h] [--year YEAR] [--format {table,csv}]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle oder CSV je nach Option; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--year` | Jahr filtern |
| `--format` | Ausgabeformat (`table` oder `csv`) |

**Beispiel:** `euer list private-deposits --help` zeigt Syntax und Optionen der aktiven Version.

### euer list private-withdrawals

Privatentnahmen anzeigen

**Syntax:** `euer list private-withdrawals [-h] [--year YEAR] [--format {table,csv}]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle oder CSV je nach Option; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--year` | Jahr filtern |
| `--format` | Ausgabeformat (`table` oder `csv`) |

**Beispiel:** `euer list private-withdrawals --help` zeigt Syntax und Optionen der aktiven Version.

### euer list private-transfers

Privateinlagen und Privatentnahmen anzeigen

**Syntax:** `euer list private-transfers [-h] [--year YEAR] [--format {table,csv}]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle oder CSV je nach Option; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--year` | Jahr filtern |
| `--format` | Ausgabeformat (`table` oder `csv`) |

**Beispiel:** `euer list private-transfers --help` zeigt Syntax und Optionen der aktiven Version.

### euer list transfers

Interne Kontotransfers anzeigen

**Syntax:** `euer list transfers [-h] [--year YEAR] [--month MONTH]
                          [--account ACCOUNT] [--format {table,csv}] [--trash]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle oder CSV (inkl. abgeleitetem `status` `complete`/`pending`); Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--year` | Jahr anhand Quell- oder Ziel-Wertstellung filtern |
| `--month` | Monat anhand Quell- oder Ziel-Wertstellung filtern (1-12) |
| `--account` | Quell- oder Zielkonto filtern |
| `--format` | Ausgabeformat (`table` oder `csv`) |
| `--trash` | Nur gelöschte Transfers anzeigen |

**Beispiel:** `euer list transfers --year 2026 --format csv`

### euer update

Aktualisiert Transaktion

**Syntax:** `euer update [-h] {expense,income,private-transfer,transfer,commute} ...`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|

**Beispiel:** `euer update --help` zeigt Syntax und Optionen der aktiven Version.

### euer update expense

Ausgabe aktualisieren

**Syntax:** `euer update expense [-h] [--payment-date PAYMENT_DATE]
                        [--invoice-date INVOICE_DATE] [--vendor VENDOR]
                        [--category CATEGORY]
                        [--ledger-account LEDGER_ACCOUNT] [--amount AMOUNT]
                        [--km DISTANCE_KM]
                        [--vehicle-type {car,motorcycle,custom}]
                        [--trip-rate RATE_PER_KM] [--route ROUTE]
                        [--purpose PURPOSE] [--days DAYS]
                        [--mode {private-car,other}]
                        [--account ACCOUNT] [--foreign FOREIGN]
                        [--receipt RECEIPT] [--invoice-number INVOICE_NUMBER]
                        [--notes NOTES] [--vat VAT]
                        [--vat-rate {0.0,7.0,19.0}]
                        [--tip ENTERTAINMENT_TIP_EUR]
                        [--entertainment-vat-status {deductible,no_deduction,needs_review}]
                        [--private-paid | --no-private-paid]
                        [--rc {eu,third-country} | --no-rc] [--force]
                        [--allow-duplicate]
                        id
                     [--reasoning TEXT] [--assumption TEXT | --clear-assumptions]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--reasoning` | Fallbezogene Begründung der aktuellen Einordnung |
| `--assumption` | Entscheidungsrelevante Annahme, mehrfach angebbar |
| `--clear-assumptions` | Zusammen mit neuer Begründung alle Annahmen leeren. Angegebene Annahmen ersetzen die bisherige Liste, ohne Annahmenflag gilt sie weiter. |
| `id` | ID der Ausgabe |
| `--payment-date`, `--date` | Neues Wertstellungsdatum |
| `--invoice-date` | Neues Rechnungsdatum |
| `--vendor` | Neuer Lieferant |
| `--category` | Neue Kategorie |
| `--ledger-account` | Neues Buchungskonto aus dem Kontenrahmen |
| `--amount` | Neuer Betrag |
| `--km` | Neue Kilometerzahl (Nutzungseinlage bzw. Entfernungspauschale) |
| `--vehicle-type` | Neuer Fahrzeugtyp (`car`, `motorcycle`, `custom`) |
| `--trip-rate` | Neuer Kilometer-Satz für `--vehicle-type custom` in EUR/km |
| `--route` | Neue Streckenbeschreibung |
| `--purpose` | Neuer betrieblicher Anlass (Nutzungseinlage) |
| `--days` | Neue Arbeitstage (Entfernungspauschale) |
| `--mode` | Neues Verkehrsmittel (`private-car`, `other`) |
| `--account` | Neues Konto |
| `--foreign` | Neuer Fremdwährungsbetrag |
| `--receipt` | Neuer Belegname |
| `--invoice-number` | Neue Rechnungsnummer; leerer Wert entfernt sie |
| `--notes` | Neue Bemerkung |
| `--vat` | Belegter abziehbarer Vorsteuerbetrag in EUR |
| `--vat-rate` | Neuer Vorsteuer-Steuersatz (0, 7, 19) |
| `--tip` | Im Zahlbetrag enthaltenes Trinkgeld (nur Bewirtung) |
| `--entertainment-vat-status` | Vorsteuerstatus bzw. Prüfbedarf der Bewirtung nachpflegen |
| `--private-paid` | Markiert Ausgabe als privat bezahlt (Sacheinlage) |
| `--no-private-paid` | Entfernt Markierung als privat bezahlt |
| `--rc` | Setzt Reverse-Charge mit Jurisdiktion: eu oder third-country |
| `--no-rc` | Entfernt Reverse-Charge und Jurisdiktion |
| `--force` | Erzwingt Änderung trotz Schwellenwert-Überschreitung oder möglicher Duplikate |
| `--allow-duplicate` | Erlaubt mögliches Duplikat trotz Ähnlichkeit |

**Beispiel:** `euer update expense 1 --notes "Beleg geprüft"`

### euer update income

Einnahme aktualisieren

**Syntax:** `euer update income [-h] [--payment-date PAYMENT_DATE]
                       [--invoice-date INVOICE_DATE] [--source SOURCE]
                       [--category CATEGORY] [--ledger-account LEDGER_ACCOUNT]
                       [--amount AMOUNT] [--account ACCOUNT] [--foreign FOREIGN]
                       [--receipt RECEIPT] [--invoice-number INVOICE_NUMBER]
                       [--notes NOTES] [--vat VAT]
                       [--vat-rate {0.0,7.0,19.0}] [--tax-free] [--force]
                       [--allow-duplicate]
                       id
                     [--reasoning TEXT] [--assumption TEXT | --clear-assumptions]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--reasoning` | Fallbezogene Begründung der aktuellen Einordnung |
| `--assumption` | Entscheidungsrelevante Annahme, mehrfach angebbar |
| `--clear-assumptions` | Zusammen mit neuer Begründung alle Annahmen leeren. Angegebene Annahmen ersetzen die bisherige Liste, ohne Annahmenflag gilt sie weiter. |
| `id` | ID der Einnahme |
| `--payment-date`, `--date` | Neues Wertstellungsdatum |
| `--clear-payment-date` | Entfernt das Wertstellungsdatum (Rechnungsdatum muss erhalten bleiben) |
| `--invoice-date` | Neues Rechnungsdatum |
| `--source` | Neue Quelle |
| `--category` | Neue Kategorie |
| `--ledger-account` | Neues Buchungskonto aus dem Kontenrahmen |
| `--amount` | Neuer Betrag |
| `--account` | Neues Zahlungskonto (leer zum Entfernen) |
| `--foreign` | Neuer Fremdwährungsbetrag |
| `--receipt` | Neuer Belegname |
| `--invoice-number` | Neue Rechnungsnummer; leerer Wert entfernt sie |
| `--notes` | Neue Bemerkung |
| `--vat` | Neue Umsatzsteuer |
| `--vat-rate` | Neuer USt-Satz für Ausgangsumsätze (0, 7, 19) |
| `--tax-free` | Setzt die Einnahme auf steuerfrei ohne Vorsteuerabzug |
| `--force` | Erzwingt Änderung trotz Schwellenwert-Überschreitung oder möglicher Duplikate |
| `--allow-duplicate` | Erlaubt mögliches Duplikat trotz Ähnlichkeit |

**Beispiel:** `euer update income --help` zeigt Syntax und Optionen der aktiven Version.

### euer update private-transfer

Privatvorgang aktualisieren

**Syntax:** `euer update private-transfer [-h] [--date DATE] [--amount AMOUNT]
                                 [--description DESCRIPTION]
                                 [--account ACCOUNT | --clear-account]
                                 [--notes NOTES]
                                 [--related-expense-id RELATED_EXPENSE_ID |
                                 --clear-related-expense]
                                 id
                     [--reasoning TEXT] [--assumption TEXT | --clear-assumptions]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--reasoning` | Fallbezogene Begründung der aktuellen Einordnung |
| `--assumption` | Entscheidungsrelevante Annahme, mehrfach angebbar |
| `--clear-assumptions` | Zusammen mit neuer Begründung alle Annahmen leeren. Angegebene Annahmen ersetzen die bisherige Liste, ohne Annahmenflag gilt sie weiter. |
| `id` | ID des Privatvorgangs |
| `--date` | Neues Datum |
| `--amount` | Neuer Betrag |
| `--description` | Neue Beschreibung |
| `--account` | Betriebliches Konto zuordnen |
| `--clear-account` | Betriebliches Konto entfernen |
| `--notes` | Neue Bemerkung |
| `--related-expense-id` | Optionale Referenz auf Ausgabe-ID |
| `--clear-related-expense` | Entfernt die Referenz auf eine Ausgabe |

**Beispiel:** `euer update private-transfer --help` zeigt Syntax und Optionen der aktiven Version.

### euer update transfer

Internen Transfer aktualisieren

**Syntax:** `euer update transfer [-h] [--from SOURCE_ACCOUNT] [--to TARGET_ACCOUNT]
                           [--amount AMOUNT] [--date SOURCE_DATE | --clear-source-date]
                           [--target-date TARGET_DATE | --clear-target-date]
                           [--reference REFERENCE | --clear-reference]
                           [--fee-expense-id FEE_EXPENSE_ID | --clear-fee-expense]
                           [--notes NOTES | --clear-notes] id`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `id` | ID des internen Transfers |
| `--from` | Neues Quellkonto |
| `--to` | Neues Zielkonto |
| `--amount` | Neuer Nettobetrag in EUR (> 0) |
| `--date`, `--source-date` | Neues Quell-Wertstellungsdatum |
| `--clear-source-date` | Entfernt das Quell-Wertstellungsdatum |
| `--target-date` | Neues Ziel-Wertstellungsdatum |
| `--clear-target-date` | Entfernt das Ziel-Wertstellungsdatum |
| `--reference` | Neue externe Transferreferenz |
| `--clear-reference` | Entfernt die Transferreferenz |
| `--fee-expense-id` | Neue verknüpfte Gebührenausgabe |
| `--clear-fee-expense` | Entfernt die Gebührenverknüpfung |
| `--notes` | Neue Bemerkung |
| `--clear-notes` | Entfernt die Bemerkung |

**Beispiel:** `euer update transfer 1 --target-date 2026-02-02`

### euer update commute

Entfernungspauschale-Buchung aktualisieren

**Syntax:** `euer update commute [-h] [--payment-date PAYMENT_DATE] [--km DISTANCE_KM]
                          [--days DAYS] [--mode {private-car,other}]
                          [--route ROUTE] [--vendor VENDOR] [--notes NOTES]
                          [--receipt RECEIPT] [--force] [--allow-duplicate] id
                       [--reasoning TEXT] [--assumption TEXT | --clear-assumptions]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--reasoning` | Fallbezogene Begründung der aktuellen Einordnung |
| `--assumption` | Entscheidungsrelevante Annahme, mehrfach angebbar |
| `--clear-assumptions` | Zusammen mit neuer Begründung alle Annahmen leeren |
| `id` | ID der Ausgabenbuchung |
| `--payment-date`, `--date` | Neues Wertstellungsdatum |
| `--km` | Neue einfache Entfernung (volle km) |
| `--days` | Neue Arbeitstage |
| `--mode` | Neues Verkehrsmittel (`private-car`, `other`) |
| `--route` | Neue Streckennotiz |
| `--vendor` | Neuer Buchungstext |
| `--notes` | Neue Bemerkung |
| `--receipt` | Neuer Belegname |
| `--force` | Erzwingt Änderung trotz Schwellenwert-Überschreitung (> 5.000 EUR) |
| `--allow-duplicate` | Erlaubt mögliches Duplikat trotz Ähnlichkeit |

**Beispiel:** `euer update commute 42 --days 20`

### euer delete

Löscht Transaktion

**Syntax:** `euer delete [-h] {expense,income,private-transfer,transfer} ...`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|

**Beispiel:** `euer delete --help` zeigt Syntax und Optionen der aktiven Version.

### euer delete expense

Ausgabe löschen

**Syntax:** `euer delete expense [-h] [--force] [--purge] id`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `id` | ID der Ausgabe |
| `--force` | Keine Rückfrage |
| `--purge` | Endgültig löschen (Purge statt Papierkorb) |

**Beispiel:** `euer delete expense 1`

### euer delete income

Einnahme löschen

**Syntax:** `euer delete income [-h] [--force] [--purge] id`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `id` | ID der Einnahme |
| `--force` | Keine Rückfrage |
| `--purge` | Endgültig löschen (Purge statt Papierkorb) |

**Beispiel:** `euer delete income --help` zeigt Syntax und Optionen der aktiven Version.

### euer delete private-transfer

Privatvorgang löschen

**Syntax:** `euer delete private-transfer [-h] [--force] [--purge] id`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `id` | ID des Privatvorgangs |
| `--force` | Keine Rückfrage |
| `--purge` | Endgültig löschen (Purge statt Papierkorb) |

**Beispiel:** `euer delete private-transfer --help` zeigt Syntax und Optionen der aktiven Version.

### euer delete transfer

Internen Transfer löschen

**Syntax:** `euer delete transfer [-h] [--force] [--purge] id`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `id` | ID des internen Transfers |
| `--force` | Keine Rückfrage |
| `--purge` | Endgültig löschen (Purge statt Papierkorb) |

**Beispiel:** `euer delete transfer 1 --force`

### euer restore

Stellt gelöschten Datensatz wieder her

**Syntax:** `euer restore [-h] [--table {expenses,income,private_transfers,internal_transfers}] id`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `id` | ID des wiederherzustellenden Eintrags |
| `--table` | Tabelle des Eintrags (optional, wird sonst automatisch ermittelt) |

**Beispiel:** `euer restore 1 --table expenses`

### euer undo

Macht eine Änderung rückgängig

**Syntax:** `euer undo [-h] [--id ID] [--force]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--id` | Spezifische Audit-Log-ID rückgängig machen |
| `--force` | Keine interaktive Bestätigung anfordern |

**Beispiel:** `euer undo`

### euer trash

Verwaltet den Papierkorb

**Syntax:** `euer trash [-h] {list,empty} ...`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle oder Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|

**Beispiel:** `euer trash --help` zeigt Syntax und Optionen der aktiven Version.

### euer trash list

Gelöschte Einträge anzeigen

**Syntax:** `euer trash list [-h]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle gelöschter Einträge; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|

**Beispiel:** `euer trash list`

### euer trash empty

Papierkorb endgültig leeren

**Syntax:** `euer trash empty [-h] [--force]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--force` | Keine Rückfrage |

**Beispiel:** `euer trash empty --help` zeigt Syntax und Optionen der aktiven Version.

### euer export

Exportiert Daten

**Syntax:** `euer export [-h] [--year YEAR] [--format {csv,xlsx}] [--output OUTPUT]
                [--force] [--versioned] [--verify [PFAD]]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung und Exportdateien (CSV oder XLSX); Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--year` | Jahr filtern (ohne Angabe: alle Jahre exportieren) |
| `--format` | Exportformat (`csv` oder `xlsx`) |
| `--output` | Ausgabeverzeichnis (Config `exports.directory` oder `./exports`) |
| `--force` | Bestehende Exportdateien überschreiben |
| `--versioned` | Versionierten Exportlauf mit Manifest in separatem Ordner erstellen |
| `--verify` | Versionierten Exportlauf anhand des Manifests auf Unversehrtheit prüfen |

**Beispiel:** `euer export --year 2026 --versioned`

`--verify PFAD` benötigt weder Datenbank noch Skill-Bestätigung. PFAD bezeichnet
entweder den Exportordner oder seine `manifest.json`. Ohne PFAD wird anhand des
Änderungszeitpunkts der Manifestdatei der zuletzt geschriebene Lauf im
Ausgabeverzeichnis gewählt; für einen bestimmten Lauf immer PFAD angeben.

Ohne `--year` werden alle Jahre exportiert; Standardformat ist CSV, XLSX
benötigt `openpyxl`. Der Export schreibt Ausgaben, Einnahmen, direkte
Privatvorgänge und aus privat bezahlten Ausgaben abgeleitete Sacheinlagen.
Die Ausgaben- und Einnahmendateien enthalten in CSV und XLSX als letzte Spalte
die `Buchungs-ID` aus der Buchungsliste. Zusammen mit dem Dateinamen lässt sich
damit beispielsweise „Ausgabe #57“ zuordnen. Beim CSV-Import erhalten neu
angelegte Buchungen ihre IDs aus der Zieldatenbank.
Vorhandene Zieldateien blockieren den Standardexport; `--force` überschreibt sie
erst nach Prüfung des Zielordners. Gelöschte Buchungen bleiben ausgeschlossen.

Mit `--versioned` wird ein dedizierter, zeitgestempelter Ordner (inklusive
Mikrosekunden, Zeitzone und euer-Version) angelegt, der alle Exportdateien sowie eine
`manifest.json` mit SHA-256-Prüfsummen, DB-Snapshot-Hash und Bytegrößen
enthält. Vorhandene Ordner werden niemals überschrieben; bei Kollision bricht
der Befehl ab, auch mit `--force`. Der Lauf wird atomar veröffentlicht;
unterstützt das Dateisystem kein Verschieben ohne Überschreiben, erfolgt ein
Abbruch ohne abgeschlossenen Lauf. Alle Exportdateien und der gespeicherte
DB-Snapshot-Hash stammen aus demselben lesenden Datenstand, auch bei aktivem WAL.
CSV-`line_count` zählt Textzeilen einschließlich Kopfzeile; mehrzeilige Felder
können mehrere Textzeilen enthalten. XLSX-Dateien erhalten keine Zeilenzahl.
Mit `euer export --verify [PFAD]` kann die technische Unversehrtheit
eines versionierten Exportlaufs nachträglich überprüft werden. Fehlende oder
ungültige Prüfdaten und nicht lesbare Dateien führen zu Exit-Code 1. Die Prüfung
belegt weder steuerliche Richtigkeit noch Vollständigkeit der Buchhaltung;
Dateien und Manifest können gemeinsam geändert oder gelöscht werden. Ein Export ist
weder vollständiges SQLite-Backup noch rechtlich revisionssicheres Archiv.

### euer report

Erzeugt einen eigenständigen HTML-Prüfbericht mit Jahresübersicht, Monatsdiagramm,
ELSTER-Werten, Prüfhinweisen und durchsuchbaren Buchungen. Die HTML-Datei
enthält den für den Bericht gelesenen Datenstand als vorgerendertes statisches
HTML (auch ohne JavaScript in Vorschauen lesbar) und wird beim Öffnen offline
im Browser um Suche, Filter, Sortierung, Monatsdetails und UStVA-Zeiträume erweitert.

**Syntax:** `euer report --year YEAR [--format html] [--output OUTPUT] [--company NAME] [--force]`

**Voraussetzung:** Passende Skill-Bestätigung und eine vorhandene Datenbank.
**Ausgabe:** Pfad zu `Pruefbericht_YYYY.html` bei Exit-Code 0.

| Argument | Bedeutung |
|---|---|
| `--year` | Berichtsjahr |
| `--format` | Ausgabeformat (`html`) |
| `--output` | Zielverzeichnis (Config `exports.directory` oder `./exports`) |
| `--company` | Bestätigter Unternehmensname aus dem Mandanten-Dossier. Eine leere Angabe blendet den Namen aus. |
| `--force` | Bestehende Berichtsdatei ausdrücklich ersetzen |

**Beispiel:** `euer report --year 2026 --company "Beispielunternehmen"`

Der Abschnitt **ELSTER-Werte** zeigt die für das Formularjahr hinterlegten
EÜR-Zeilen und Kennzahlen. Im Browser lassen sich dort Voranmeldungsmonat oder
Quartal für die UStVA-Werte auswählen; ohne JavaScript wird die UStVA-Jahresübersicht
statisch angezeigt. Die Jahresübersicht dient der Kontrolle. Die Beträge beruhen
auf den erfassten Buchungen. Für einen aktualisierten Datenstand den Befehl
erneut ausführen und ein neues Ziel wählen oder `--force` angeben.

**Übergabe in Remote- oder Chat-Sitzungen:** Hat der Nutzer keinen direkten Zugriff
auf das Dateisystem des Servers (z. B. über Telegram oder eine entfernte Sitzung),
weise kurz auf die Sensibilität der enthaltenen Buchungs- und Umsatzdaten hin und
sende die HTML-Datei bei Bestätigung bzw. ausdrücklichem Wunsch über den Dateiversand
des Kanals. Gib dabei kurz mit, dass die Datei für volle Interaktivität heruntergeladen
und im Browser geöffnet werden sollte und lokale Beleg-Links nur auf dem Host-System
funktionieren. Ist kein Dateiversand möglich, bereite die Ergebnisse über `euer summary`
und `euer vat-report` direkt im Chat auf.

### euer summary

Zeigt Zusammenfassung

**Syntax:** `euer summary [-h] [--year YEAR] [--include-private]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** EÜR-Jahreszusammenfassung als formatierter Text; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--year` | Jahr (default: aktuelles) |
| `--include-private` | Zeigt zusätzlich Privateinlagen und Privatentnahmen |

**Beispiel:** `euer summary --year 2026`

Bei `Entfernungspauschale (Wohnung–Betriebsstätte)` (EÜR-Zeile 74 ab 2026) überwacht `summary` für `--mode other` den gesetzlichen Jahresdeckel von `4.500,00 EUR` und weist Rohsumme, nicht abziehbaren Überhang und den wirksamen EÜR-Ansatz separat aus; `private-car` ist ungedeckelt. `Fahrtkosten (Nutzungseinlage)` erscheint in EÜR-Zeile 72 (2026) bzw. 71 (2025).

### euer vat-report

Erzeugt einen ELSTER-nahen USt-Voranmeldungs-Report

**Syntax:** `euer vat-report [-h] --year YEAR [--quarter {1,2,3,4} |
                    --month {1,2,3,4,5,6,7,8,9,10,11,12}]
                    [--format {table,csv,xlsx}] [--output OUTPUT]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** UStVA-Bericht (Tabelle, CSV oder XLSX); Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--year` | Jahr |
| `--quarter` | Quartal |
| `--month` | Monat |
| `--format` | Ausgabeformat |
| `--output` | Ausgabeverzeichnis für CSV/XLSX (Config `exports.directory` oder `./exports`) |

**Beispiel:** `euer vat-report --year 2026 --quarter 1`

Der Arbeitsbericht nutzt nur `payment_date`; Buchungen ohne Wertstellungsdatum
erscheinen in der Diagnose und werden nicht summiert. CSV erzeugt zusätzlich
eine Diagnose-Datei, XLSX ein Sheet `Diagnose`. Er übermittelt nichts an ELSTER.

### euer private-summary

Zeigt ELSTER-Summen für Privatvorgänge

**Syntax:** `euer private-summary [-h] --year YEAR`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Übersicht der Privatvorgänge; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--year` | Jahr |

**Beispiel:** `euer private-summary --year 2026`

### euer reconcile

Abgleich/Fix für persistierte Daten

**Syntax:** `euer reconcile [-h] {private,account} ...`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Deutschsprachige Bestätigung oder Bericht; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|

**Beispiel:** `euer reconcile --help` zeigt Syntax und Optionen der aktiven Version.

### euer reconcile private

Reklassifiziert Sacheinlagen und Privateinnahmen anhand aktueller Config

**Syntax:** `euer reconcile private [-h] [--year YEAR] [--dry-run]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Zusammenfassung der reklassifizierten Sacheinlagen und Privateinnahmen; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--year` | Optionales Jahr (ohne Angabe: alle Jahre) |
| `--dry-run` | Nur geplante Änderungen anzeigen |

**Beispiel:** `euer reconcile private --help` zeigt Syntax und Optionen der aktiven Version.

### euer reconcile account

Prüft Kontobewegungen, offene Transferseiten und Salden eines Betriebskontos

**Syntax:** `euer reconcile account [-h] --year YEAR [--month MONTH]
                             [--opening-balance OPENING_BALANCE]
                             [--closing-balance CLOSING_BALANCE]
                             [--format {table,json}] account`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Komponentenrechnung, offene Transfers (`pending_transfers`), nicht zuordenbare Bewegungen (`unassigned`) und Status (`matched`, `mismatch`, `needs_review`, `movements_only`); Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `account` | Name des Betriebskontos |
| `--year` | Jahr |
| `--month` | Optionaler Monat (1-12) |
| `--opening-balance` | Optionaler Anfangssaldo der Periode in EUR |
| `--closing-balance` | Optionaler tatsächlicher Endsaldo der Periode in EUR |
| `--format` | Ausgabeformat (`table` oder `json`) |

**Beispiel:** `euer reconcile account stripe --year 2026 --month 3 --opening-balance 0 --closing-balance 48 --format json`

### euer query

Führt eine SQL-SELECT-Query aus (nur lesend)

**Syntax:** `euer query [-h] ...`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle der Abfrageergebnisse; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `sql` | SQL-Query (nur SELECT, bitte in Anführungszeichen) |

**Beispiel:** `euer query "SELECT id, vendor FROM expenses LIMIT 5"`

### euer audit

Zeigt Änderungshistorie

**Syntax:** `euer audit [-h] [--table {expenses,income,private_transfers,internal_transfers}] id`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle der Änderungshistorie; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `id` | Datensatz-ID |
| `--table` | Tabelle (default: expenses) |

**Beispiel:** `euer audit 1 --table expenses`

### euer config

Konfiguration verwalten

**Syntax:** `euer config [-h] {show} ...`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Konfigurationsausgabe; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|

**Beispiel:** `euer config --help` zeigt Syntax und Optionen der aktiven Version.

### euer config show

Zeigt aktuelle Konfiguration

**Syntax:** `euer config show [-h]`

**Voraussetzung:** Keine Datenbank für Diagnose/Einrichtung erforderlich; Skill-Bestätigung für `init` und interaktives `setup`. `setup --set skill.version` ist ungeblockt.
**Ausgabe:** Formatierte Konfigurationsübersicht; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|

**Beispiel:** `euer config show`

### euer receipt

Beleg-Verwaltung

**Syntax:** `euer receipt [-h] {check,unbooked,open} ...`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Prüfbericht oder Bestätigung; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|

**Beispiel:** `euer receipt --help` zeigt Syntax und Optionen der aktiven Version.

### euer receipt check

Prüft Transaktionen auf fehlende Belege

**Syntax:** `euer receipt check [-h] [--year YEAR] [--type {expense,income}]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierter Prüfbericht; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--year` | Jahr (default: aktuelles) |
| `--type` | Nur diesen Typ prüfen |

**Beispiel:** `euer receipt check --year 2026`

### euer receipt unbooked

Findet unterstützte Belegdateien (`.pdf`, `.jpg`, `.jpeg`, `.png`, `.tif`, `.tiff`, `.webp`, `.xml`)
im Zahlungsjahr ohne zugeordnete aktive Buchung.
Der Befehl scannt rekursiv die konfigurierten Ausgaben- und Einnahmenordner.
Dateien mit Formaten außerhalb der impliziten Endungssuche (z. B. `.xml`) müssen
mit expliziter Dateiendung per `--receipt` referenziert werden.
Ein Treffer kann bereits gebucht sein, wenn die Belegreferenz fehlt oder falsch ist.
Prüfe deshalb zuerst bestehende Buchungen und die Ablage im Zahlungsjahr; ordne
einen vorhandenen Vorgang per `update ... --receipt ...` zu. Buche nur einen
tatsächlich noch nicht erfassten Vorgang neu.

**Syntax:** `euer receipt unbooked [--year JAHR] [--type {expense,income}] [--format {table,csv,json}]`

`--year` wählt das Ablagejahr (Standard: aktuelles Kalenderjahr), `--type`
begrenzt den Scan auf einen Typordner. `--format` wählt Tabelle, CSV oder JSON;
JSON gibt Zähler, Treffer,
Warnungen, übersprungene Einträge und Fehler strukturiert aus. CSV enthält nur
Treffer; Diagnosen stehen auf stderr. Exit-Code 0 bedeutet vollständiger Scan
ohne Treffer, 1 vollständiger Scan mit Treffern und 2 fehlgeschlagene oder
unvollständige Prüfung. Warnungen, besonders `missing_payment_date`, auswerten.
Ein Scan ohne Treffer beweist weder Vollständigkeit noch fachliche Richtigkeit.

**Beispiel:** `euer receipt unbooked --year 2026 --format json`

### euer receipt open

Öffnet Beleg einer Transaktion

**Syntax:** `euer receipt open [-h] [--table {expenses,income}] id`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Öffnet die Datei im Standardbetrachter; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `id` | Transaktions-ID |
| `--table` | Tabelle (default: expenses) |

**Beispiel:** `euer receipt open 1`

### euer explain

`euer explain expense|income|transfer ID [--json]` zeigt den aktuellen Buchungsstand,
die zugehörige Begründung samt Annahmen und die chronologische Audit-Historie.
Eine fachliche Änderung kann den Nachweis veralten lassen. Ein Wechsel der
Belegreferenz wird zusätzlich ausgewiesen. Eine neue Erklärung erneuert den
Nachweis. Auch identischer Text erhält bei erneuter Bestätigung eine eigene Audit-ID.

| Argument | Bedeutung |
|---|---|
| `kind` | Buchungsart `expense`, `income` oder `transfer` |
| `id` | Numerische Buchungs-ID |
| `--json` | Maschinenlesbarer Stand mit `booking`, `status`, `status_reasons`, `latest_decision`, `history` und `audit_history` |

**Beispiel:** `euer explain expense 42 --json`

### euer incomplete

Unvollständige Buchungen

**Syntax:** `euer incomplete [-h] {list} ...`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle unvollständiger Einträge; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|

**Beispiel:** `euer incomplete --help` zeigt Syntax und Optionen der aktiven Version.

### euer incomplete list

Listet unvollständige Einträge

**Syntax:** `euer incomplete list [-h] [--missing {all,data,reasoning,reasoning-only}] [--type {expense,income,transfer}] [--year YEAR]
                         [--format {table,csv}]`

**Voraussetzung:** Passende Skill-Bestätigung und, außer bei Einrichtung/Diagnose, eine vorhandene Datenbank.
**Ausgabe:** Formatierte Tabelle oder CSV je nach Option; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--missing` | `all` zeigt alle Lücken. `data` findet fehlende Buchungsdaten, `reasoning` fehlende oder veraltete Erklärungen, `reasoning-only` ausschließlich Nachweislücken bei vollständigen Daten. |
| `--type` | Typ filtern |
| `--year` | Jahr filtern |
| `--format` | Ausgabeformat (`table` oder `csv`) |

**Beispiel:** `euer incomplete list --year 2026`

### euer doctor

Umgebungs- und Pre-Flight-Diagnose

**Syntax:** `euer doctor [-h] [--json]`

**Voraussetzung:** Keine Datenbank für Diagnose/Einrichtung erforderlich; Skill-Bestätigung für `init` und interaktives `setup`. `setup --set skill.version` ist ungeblockt.
**Ausgabe:** Diagnosebericht; Fehler auf stderr.

| Argument | Bedeutung |
|---|---|
| `--json` | Maschinenlesbare JSON-Ausgabe |

**Beispiel:** `euer doctor`
