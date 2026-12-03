# User Journey: Von der Installation bis zum Jahresabschluss

Du installierst `euer`, richtest deinen KI-Buchhalter einmal ein und übergibst ihm
anschließend Rechnungen und Kontoauszüge. Der Agent erfasst und vervollständigt die
Buchungen, hält Rückfragen fest und erstellt Auswertungen. Du lieferst die Unterlagen,
klärst unklare Vorgänge, prüfst die Ergebnisse und überträgst die Werte selbst nach
ELSTER. Die Berichte unterstützen dich dabei mit jahresbezogenen EÜR-Zeilennummern
für mitgelieferte Formularjahre beziehungsweise
UStVA-Kennzahlen; Exporte machen die zugrunde liegenden Buchungen kontrollierbar.

Diese Journey beschreibt den vorhandenen Funktionsumfang. Die Beispieljahre und
Zeiträume ersetzt du durch deine eigenen. Alle CLI-Befehle nach der Installation
kann auch dein lokal arbeitender Agent ausführen.

## Der Ablauf auf einen Blick

```mermaid
flowchart TD
    A["User: euer und vollständigen Skill einrichten"] --> B{"Agent: Einrichtung vollständig?"}
    B -->|Nein| C["Onboarding-Referenz laden; nur fehlende Angaben erfragen"]
    C --> D["Dossier und technische Einrichtung ergänzen"]
    B -->|Ja| E
    D --> E["Agent: bisherigen Stand und offene Punkte prüfen"]
    E --> F{"Neue Unterlagen?"}
    F -->|Rechnung| G["Agent: Beleg lesen und vorhandene Buchung suchen"]
    G --> H{"Zahlung nachgewiesen?"}
    H -->|Ja| I["Buchung mit Zahlungsdatum erfassen oder ergänzen"]
    H -->|Nein| J["Rechnung ohne Zahlungsdatum erfassen; Rückfrage festhalten"]
    I --> K["User: zum Monatsabgleich Kontoauszüge bereitstellen"]
    J --> K
    F -->|Kontoauszug| L["Agent: Transaktionen auslesen und abgleichen"]
    K --> L
    L --> M["Vorhandene Buchungen ergänzen; neue Vorgänge erfassen"]
    M --> N{"Fehlende Belege oder Unklarheiten?"}
    N -->|Ja| O["User: Unterlagen nachreichen und Rückfragen klären"]
    O --> M
    N -->|Nein oder offene Punkte dokumentiert| P["Agent: Finanzüberblick mit Datenstand und offenen Punkten"]
    P --> Q{"UStVA für den Zeitraum erforderlich?"}
    Q -->|Ja| R["Agent: UStVA-Arbeitsbericht und Diagnose erstellen"]
    R --> S["User: prüfen, Werte anhand der Kennzahlen in ELSTER übertragen und abgeben"]
    Q -->|Nein| T{"Jahresabschluss anstehend?"}
    S --> T
    T -->|Nein| E
    T -->|Ja| U["Agent + User: Jahresbestand und Sonderfälle prüfen"]
    U --> V["Agent: EÜR-Auswertung, Privatübersicht und Exporte"]
    V --> W["User: Exporte prüfen, EÜR-Werte anhand der Zeilen in ELSTER übertragen und abgeben"]
    W --> X["Unterlagen und Daten sichern; im neuen Jahr weiterarbeiten"]
    X --> E
```

## 1. Installieren und den Arbeitsplatz vorbereiten

**Dein Ziel:** Dein KI-Agent ist der primäre Nutzer der CLI. Er kann im Terminal
`euer` aufrufen, um Buchungen zu erfassen und abzugleichen sowie offene Fälle
für deine Prüfung sichtbar zu machen.

Installiere gemäß [User Guide](skills/euer-buchhaltung/references/installation_and_setup.md#installation), beispielsweise mit
`pipx install euer` oder auf macOS/Linux mit `brew install curiousmarkus/euer/euer`.
Für Excel-Exporte gibt es bei pipx das Extra `pipx install "euer[xlsx]"`.
Prüfe die Installation mit `euer --version` und `euer --help`.

Lege einen eigenen Buchhaltungsordner fest. Hier liegen später deine persönliche
`AGENTS.md`, die Projekt-Config `.euer/config.toml` und standardmäßig die Datenbank
`euer.db`. Da moderne KI-Agenten eine im Projektordner hinterlegte `AGENTS.md`
automatisch berücksichtigen, fungiert diese Datei im Buchhaltungsordner als dein
**persönliches Mandanten-Dossier** (ohne Coding-Anweisungen). Das ist dein Arbeitsordner,
vollständig unabhängig vom Quellcode-Repository und dessen Entwickler-`AGENTS.md`.

Du brauchst außerdem eine KI-Anwendung mit Terminal- und Dateizugriff. Ein normaler
LLM-Chat reicht für das Interview; für das tatsächliche Buchen muss der Agent die
CLI ausführen und die Unterlagen lesen können. `euer` speichert die Buchhaltungsdaten
lokal. Welche Inhalte deine KI-Anwendung an einen Modellanbieter sendet, hängt von
dieser Anwendung ab.

## 2. Das Onboarding-Interview durchführen

Installiere den vollständigen [Buchhaltungs-Skill](skills/euer-buchhaltung/SKILL.md)
**einschließlich `references/`** in deiner KI-Anwendung (Einbindung siehe Schritt 3).
Starte den Agenten im Buchhaltungsordner und sage:

> Richte meine Buchhaltung mit euer ein. Prüfe zuerst, was schon vorhanden ist.

Der Agent prüft Mandanten-Dossier, Datenbank und Config. Fehlt etwas, lädt er den
[Onboarding-Leitfaden](skills/euer-buchhaltung/references/onboarding.md) und fragt
nur die fehlenden Angaben ab. Bei vollständiger Einrichtung kann er direkt buchen.
Das Interview klärt nach Bedarf:

1. Mandant, Geschäftsform, EÜR-Nutzung und Beginn der Buchhaltung.
2. Umsatzsteuerstatus und weitere steuerliche Rahmenbedingungen.
3. Belegablage, Dateinamen, Exportordner und PDF-Werkzeug.
4. Geschäftliche und private Konten, private Auslagen und gemischte Nutzung.
5. Wiederkehrende Zuordnungen, optionale Buchungskonten, Monatsabgleich und Sicherung.

Der Agent fasst die Angaben zusammen, klärt offene Entscheidungen und erstellt oder
ergänzt deine persönliche **`AGENTS.md` als Mandanten-Dossier** anhand der
[Vorlage im Skill](skills/euer-buchhaltung/assets/Agents-Template.md). Bei einem lokalen
Einrichtungsauftrag übernimmt er auch die passenden Setup-Schritte. Bestehende
Dateien und individuelle Regeln bleiben erhalten. Er prüft den tatsächlichen Stand;
eine beliebige vorhandene `AGENTS.md` oder ein gesetztes Status-Flag genügt nicht.

**Optionaler Weg ohne lokalen Agenten:** Verwende den
[Onboarding-Prompt](templates/onboarding-prompt.md) in einem separaten LLM-Chat.
Dieser nutzt denselben Leitfaden und liefert Dossier plus Setup-Befehle. Speichere
und führe diese anschließend lokal aus. Der Chat kann ohne Zugriff auf deinen
Rechner die technische Einrichtung nicht prüfen.

**Ergebnis:** Ein Mandanten-Dossier und eine geprüfte lokale Einrichtung – oder,
beim separaten Chat, vorbereitete Dateien und Befehle mit noch offener lokaler Prüfung.

## 3. Den KI-Buchhalter startklar machen

Richte den vollständigen Skill ein. Das persönliche Dossier entsteht beim
Onboarding oder wird aus vorhandenen Angaben ergänzt:

| Bestandteil | Aufgabe |
|---|---|
| Persönliche `AGENTS.md` | Mandanten-Dossier: Konten, Pfade, steuerliche Stammdaten und Arbeitsregeln (keine Coding-Anweisungen) |
| [Skill euer-buchhaltung](skills/euer-buchhaltung/SKILL.md) inklusive `references/` | Rolle, Grundregeln, Beleg- und Kontoauszugsablauf, CLI-Bedienung |
| [accountant-role.md](templates/accountant-role.md) (optional) | Kurzer Einstieg für eigens konfigurierte Buchhaltungsagenten |

Die Art der Einbindung hängt von deiner KI-Anwendung ab. Die Installation des
Python-Pakets richtet diese Agenten-Dateien nicht automatisch ein. Stelle sicher,
dass der Agent Skill und Referenzen sowie ein vorhandenes Dossier tatsächlich lesen kann.
Prüfe mit `euer doctor` erwartete Skill-Version und Bundle-Pfad. Lade den
vollständig kopierten Skill neu und bestätige erst dann seine Version mit
`euer setup --set skill.version "1.1.1"`. Danach können Fachbefehle laufen.
Bei einer Ersteinrichtung entsteht das Dossier erst im Interview. Für Rechnungen und Kontoauszüge
braucht er zusätzlich PDF-Textextraktion, etwa `markitdown`, und bei Scans eine
OCR- oder Bildlesefunktion. Diese Verarbeitung übernimmt der Agent außerhalb von `euer`.

Falls noch nicht vom Agenten erledigt, führe im Buchhaltungsordner bei einer neuen DB
`euer init --create`, bei einer vorhandenen DB `euer init`
und die Setup-Befehle aus dem Interview aus; alternativ führt `euer setup`
interaktiv durch die Konfiguration. Danach prüft
der Agent:

```bash
euer config show
euer list categories
euer list ledger-accounts
euer incomplete list
```

Die Config liegt unter macOS/Linux in `~/.config/euer/config.toml`, unter Windows
in `%APPDATA%\euer\config.toml`. Sie ist nicht automatisch auf den Arbeitsordner
beschränkt. Der DB-Pfad steht zusätzlich pro Buchhaltungsordner in
`.euer/config.toml`; ohne diese Datei gilt `./euer.db`. Bei einer DB außerhalb des
Ordners verbindet der Agent sie mit
`euer --db "/pfad/zur/euer.db" init --save-db-path` dauerhaft. Ein bloßes `--db`
gilt nur für den aktuellen Aufruf. Ist eine konfigurierte DB verschwunden, darf
der Agent nicht stillschweigend eine neue anlegen; er klärt den neuen Pfad oder
einen ausdrücklichen Neuanlageauftrag.

**Erster Auftrag:**

> Lies mein Mandanten-Dossier und den euer-Skill samt Buchungsablauf. Prüfe
> Datenbankpfad, Konfiguration, Belegablage und vorhandene Buchungen. Sage mir,
> welche Unterlagen für den Einstieg noch fehlen.

Bei einem Einstieg mitten im Jahr gehört dazu der Abgleich mit den bisherigen
Buchungen. Schon erfasste Belege und Zahlungen dürfen nicht erneut angelegt werden.
Vereinbare außerdem eine Sicherung von Datenbank, globaler und Projekt-Config,
Dossier und Belegdateien.

## 4. Die erste Rechnung übergeben

> Erfasse diese Rechnung. Prüfe zuerst, ob sie schon gebucht ist. Wenn der
> Zahlungsnachweis fehlt, halte das offen und sage mir, was du noch brauchst.

Der Agent begründet die Zuordnung bei der Erfassung mit `--reasoning` und hält
entscheidungsrelevante Annahmen mit `--assumption` fest. Bei einer späteren
Korrektur zeigt etwa `euer explain expense 42` den ursprünglichen Nachweis.
`euer incomplete list --missing reasoning-only` findet Fälle, bei denen allein
die Erklärung fehlt oder aktualisiert werden muss.

Der Agent prüft zuerst vorhandene und unvollständige Buchungen. Dann liest er
Lieferant, Rechnungsdatum, eine vorhandene Rechnungsnummer, Betrag, Währung,
Leistungsbeschreibung und Steuerangaben aus dem Beleg. Er ordnet die Kategorie zu
und prüft gegebenenfalls Reverse Charge, private Zahlung oder einen
betrieblichen Anteil. Unklare Angaben fragt er nach.

**Rechnung vorhanden, Zahlung noch nicht nachgewiesen:** Eine Erfassung mit
`invoice_date` ohne `payment_date` ist möglich. Sie bleibt unvollständig und fließt
noch nicht in `summary` oder `vat-report` ein. Mindestens eines der beiden Daten
muss vorhanden sein. Bei Fremdwährung ohne belastbaren EUR-Betrag bleibt die
Erfassung als Rückfrage offen; der Agent erfindet keinen Umrechnungskurs.

Beispiel für eine inländische Ausgabe bei Regelbesteuerung:

```bash
euer add expense --invoice-date 2026-09-18 --vendor "Beispiel Hosting GmbH" \
  --category "Laufende EDV-Kosten" --amount -119.00 --vat 19.00 \
  --receipt "2026-09-18_Beispiel-Hosting.pdf" --invoice-number "BH-2026-0918"
```

Ist die Zahlung nachgewiesen, trägt der Agent das Zahlungsdatum und bei Ausgaben
die Konto-Kennung ein. `euer` verwendet `payment_date` für seine zeitlichen
Auswertungen; der Agenten-Workflow entnimmt dieses Datum dem Kontoauszug.
Das Rechnungsdatum bleibt separat erhalten.

Der Agent legt den Beleg nach deinen Regeln ab und verknüpft ihn über seinen
Dateinamen. Im Standardlayout lautet der Pfad
`<Beleg-Root>/<Zahlungsjahr>/Ausgaben/<Dateiname>`, für Einnahmen entsprechend
`Einnahmen`. Ohne Zahlungsdatum ist die Jahreszuordnung vorläufig;
`receipt unbooked --year YYYY` gleicht solche Referenzen im gewählten Scan-Jahr
ab und gibt eine Warnung aus. Erfolgt die Zahlung im Folgejahr, muss der Agent auch die
Belegablage prüfen und gegebenenfalls ins Zahlungsjahr verschieben.

**Dein Ergebnis:** Eine Rückmeldung mit Buchungs-ID, Betrag, Kategorie, Belegpfad
und Zahlungsstatus sowie einer konkreten Liste fehlender Angaben.

## 5. Im Alltag Belege und Einnahmen sammeln

Du kannst einzelne Rechnungen oder ganze Stapel übergeben. Auch deine
Ausgangsrechnungen gehören dazu: Der Agent erfasst sie als Einnahmen und ergänzt
den Zahlungseingang später. Eine Rechnung allein belegt noch keinen Zahlungseingang.

| Situation | Vorgehen des Agenten |
|---|---|
| Zahlung und Rechnung vorhanden | Vorhandene Buchung ergänzen oder neue vollständige Buchung anlegen |
| Zahlung vorhanden, Rechnung fehlt | Zahlung erfassen, Beleg und weitere fehlende Angaben anfordern |
| Rechnung vorhanden, Zahlung fehlt | Ohne Zahlungsdatum erfassen, Zahlungsstatus offenhalten |
| Betriebsausgabe privat bezahlt | Privates Konto bzw. `--private-paid` verwenden; Sacheinlage berücksichtigen |
| Privateinlage oder Privatentnahme | Als eigenen Privatvorgang erfassen, getrennt von Betriebseinnahmen/-ausgaben |
| Geschäftlicher Bewirtungsbeleg | Gesamten Zahlbetrag inklusive Trinkgeld erfassen; belegte abziehbare Vorsteuer und Prüfstatus festhalten (siehe unten) |
| Fremdwährung | Tatsächlichen EUR-Zahlbetrag verwenden, Originalbetrag zusätzlich dokumentieren |
| Teilzahlung, Sammelzahlung, Erstattung oder unklare Zuordnung | Sachverhalt klären und Aufteilung dokumentieren; keinen ungeprüften Standardfall unterstellen |
| Betriebliche Fahrt mit Privatfahrzeug | Einzelfahrt mit `euer add expense` (`--km`, `--route`, `--purpose`) als `Fahrtkosten (Nutzungseinlage)` erfassen |
| Entfernungspauschale (Wohnung – erste Betriebsstätte, 2026) | Periodenbezogen mit `euer add commute --km ... --days ... --mode ... --route ...` erfassen |

Korrekturen erfolgen über `euer update`; versehentliche Änderungen, Neuanlagen oder
Löschungen können mit `euer undo` atomar zurückgenommen werden. Gelöschte Einträge
landen im Papierkorb (`euer trash list`) und können mit `euer restore <ID>`
wiederhergestellt werden. Plausibilitätsprüfungen schützen vor Tippfehlern
(Beträge über 5.000 € erfordern `--force`), unplausiblen Zukunftszahlungen und
verdächtigen Duplikaten (gleicher Betrag im Zeitfenster von ±2 Tagen).
Wiederkehrende Regeln, die sich aus deinen Korrekturen ergeben, kann der
Agent zur Ergänzung deiner persönlichen `AGENTS.md` vorschlagen.

### Einen geschäftlichen Bewirtungsbeleg übergeben

> Erfasse diesen Bewirtungsbeleg samt Zahlungs- und Trinkgeldnachweis. Prüfe,
> ob er schon gebucht ist und ob Angaben zur Bewirtung oder Vorsteuer fehlen.

Du stellst die Rechnung, den Zahlungsnachweis und die Angaben zu Anlass und
Teilnehmern bereit; gegebenenfalls auch den Trinkgeldnachweis. Der Agent prüft,
ob der Vorgang in die Kategorie `Bewirtungsaufwendungen` gehört. Eine Bewirtung
nur eigener Arbeitnehmer fällt nicht unter diesen Workflow.

Beispiel bei Regelbesteuerung: Bezahlt wurden insgesamt 129,00 EUR, darin sind
10,00 EUR freiwilliges Trinkgeld enthalten. Die Rechnung weist 19,00 EUR
abziehbare Vorsteuer aus. Der Agent übernimmt den tatsächlichen Vorsteuerbetrag
vom geprüften Beleg; er rechnet ihn nicht pauschal aus dem Zahlbetrag zurück.

```bash
euer add expense --invoice-date 2026-09-18 --payment-date 2026-09-18 \
  --vendor "Beispielrestaurant" --category "Bewirtungsaufwendungen" \
  --amount -129.00 --vat 19.00 --tip 10.00 --account g-geschaeftskonto \
  --receipt "2026-09-18_Beispielrestaurant.pdf"
```

Das Konto ersetzt du durch deine eigene Konto-Kennung. `--tip` beschreibt einen
bereits im Zahlbetrag enthaltenen Anteil. Der Agent legt weder eine zweite
Trinkgeldbuchung noch eigene 70-%-/30-%-Buchungen an. `summary` berechnet aus
110,00 EUR Kostenbasis 77,00 EUR abziehbaren und 33,00 EUR nicht abziehbaren
Aufwand. Die 19,00 EUR Vorsteuer erscheinen zusätzlich als eigene EÜR-Ausgabe;
die gesamte Ausgabenwirkung beträgt hier 96,00 EUR. Ohne Vorsteuerabzug im
Kleinunternehmermodus sind es 90,30 EUR abziehbar und 38,70 EUR nicht abziehbar.

Fehlt bei Regelbesteuerung die belegte Vorsteuerbehandlung, lässt der Agent `--vat`
weg: Die Buchung erhält `needs_review`. `--vat 0` ist nur für einen geprüften
fehlenden Vorsteuerabzug gedacht. Nach der Klärung ergänzt er die bestehende
Buchung, beispielsweise mit `euer update expense <ID> --vat 19.00 --tip 10.00`.
`euer incomplete list` und die erneute Jahresauswertung zeigen den Folgestand.
Ein gespeicherter Vorsteuerstatus ersetzt nicht die fachliche Belegprüfung.

Bewirtungs-Erstattungen und Bewirtung mit Reverse Charge sind derzeit nicht
unterstützt. Der Agent hält sie zur gesonderten Klärung offen. Weitere Antworten
stehen in den [Bewirtungsregeln](skills/euer-buchhaltung/references/domain_rules.md#bewirtung).

## 6. Zum Monatswechsel die Konten abgleichen

**Dein Beitrag:** Stelle die vollständigen Kontoauszüge des vergangenen Monats
bereit, außerdem relevante Kreditkarten-/Zahlungsdienstleister-Abrechnungen und
Nachweise über privat bezahlte Betriebsausgaben. Reiche fehlende Rechnungen nach.
Ein Monatswechsel startet in `euer` keinen automatischen Abruf oder Agentenlauf;
du stößt den Abgleich an oder richtest dafür außerhalb der CLI eine Erinnerung ein.

> Gleiche September 2026 mit diesen Kontoauszügen ab. Ergänze vorhandene
> Buchungen, erfasse fehlende Vorgänge und liste alle ungeklärten Differenzen auf.
> Berücksichtige auch offene Rechnungen aus früheren Monaten.

Der Agent arbeitet den Zeitraum in dieser Reihenfolge durch:

1. Bisherigen Stand und `euer incomplete list` prüfen, einschließlich älterer Fälle.
2. Auszüge auslesen: Zeitraum, Konto, Transaktionen, Zahlungsdaten und EUR-Beträge.
3. Jede Bewegung bestehenden Buchungen und Belegen zuordnen. Betrag, Gegenpartei
   und Referenzen prüfen; ein ähnlicher Betrag allein genügt nicht.
4. Bereits erfasste Rechnungen per `update` vervollständigen. Beispielsweise wird
   die ID aus Schritt 4 mit `euer update expense <ID> --payment-date 2026-09-21
   --account g-geschaeftskonto` ergänzt.
5. Fehlende Vorgänge per `add` oder normalisiertem CSV-/JSONL-Import erfassen.
   Bank-PDFs und beliebige Bank-CSV-Dateien sind kein direktes Importformat:
   Der Agent muss sie zuerst in das Schema aus `euer import --schema` überführen.
6. Mit `euer reconcile account giro --year 2026 --month 9 --opening-balance 1000 --closing-balance 1048` die Salden des Auszugs prüfen. Stripe-Guthaben gesondert abgleichen.
   Private Bewegungen und Umbuchungen gesondert zuordnen. Insbesondere dürfen
   Kreditkartenabrechnung und zugehörige Kontobelastung keine doppelten Kosten erzeugen.
7. Vollständigkeit und Belegpfade prüfen, Rückfragen stellen und nach deinen
   Antworten erneut abgleichen.

```bash
euer list expenses --year 2026 --month 9 --full
euer list income --year 2026 --month 9 --full
euer incomplete list
euer receipt check --year 2026
euer receipt unbooked --year 2026 --format json
```

Der Import hat einen Duplikatschutz, ersetzt aber nicht den fachlichen Abgleich
mit einer schon angelegten Rechnung. Vorhandene Buchungen werden pro Vorkommen
zugeordnet; zusätzliche identische Zeilen in einer Datei werden angelegt.
Der Agent muss daher vorab prüfen, ob sie getrennte Zahlungen belegen.
Fehlt das Zahlungskonto auch nach Anwendung des Defaults und passen mehrere
Altbuchungen mit unterschiedlichen Kontoangaben, bricht der Import ab. Der Agent
ergänzt das belegte Konto und prüft erneut mit `--dry-run`.
`--allow-duplicate` erfasst alle Vorkommen erneut und ist nur für ausdrücklich
geklärte Ausnahmen vorgesehen; fachliche Fehler und Kontokonflikte bleiben gesperrt.
Die [CLI-Referenz](skills/euer-buchhaltung/references/cli_reference.md#euer-import)
beschreibt Zuordnung, Wiederimport und Rollback.
Auch eine leere Incomplete-Liste beweist
nicht, dass jede Kontobewegung erfasst wurde. Der Agent sollte deshalb berichten,
welche Konten und Zeiträume vollständig abgeglichen sind und welche noch fehlen.
Treffer aus `receipt unbooked` sind zunächst Dateien ohne Zuordnung: Der Agent
prüft vorhandene Buchungen und das Zahlungsjahr, bevor er einen neuen Vorgang
erfasst. Warnungen und ein Exit-Code 2 halten den Belegabgleich offen.

**Ergebnis:** Der Monatsbestand ist abgeglichen oder ausdrücklich vorläufig.
Offene Punkte nennen jeweils Vorgang/Buchungs-ID, fehlende Information und deinen
nächsten Schritt. Das ist ein Arbeitsstand, keine technische Periodensperre.

## 7. Den aktuellen Finanzüberblick erhalten

> Zeige mir Einnahmen, Ausgaben und Ergebnis für September sowie den bisherigen
> Jahresstand. Nenne unbezahlte Rechnungen, fehlende Belege und den Stand des Abgleichs.

`euer summary --year 2026` liefert die Jahresauswertung nach Kategorien mit
Gewinn/Verlust und Steuerinformationen. Bei ungeprüften Bewirtungen werden
vorläufige Teilwerte und ein unvollständiger Zwischensaldo ausgewiesen; der Agent
darf diesen nicht als abschließenden Gewinn darstellen. Eine Monatsoption gibt es für `summary`
nicht. Für Monatszahlen nutzt der Agent die gefilterten Listen oder lesende
Abfragen über `euer query` und benennt die Berechnungsgrundlage.

Ein nützlicher Bericht enthält:

- Einnahmen, Ausgaben und Ergebnis für den gewünschten Zeitraum und das Jahr.
- Unbezahlte bzw. noch nicht als bezahlt nachgewiesene Rechnungen separat.
- Privateinlagen und -entnahmen bei Bedarf über `private-summary`.
- Steuerinformationen und gegebenenfalls den UStVA-Arbeitsbericht.
- Datenstand je Konto, offene Fragen und noch nicht erfasste Unterlagen.

Das Buchungsergebnis ist kein Kontostand und kein frei verfügbares Guthaben.
Für eine Liquiditätsübersicht braucht der Agent zusätzlich belegte Kontostände
und bekannte künftige Zahlungen. Fehlende Zahlungsdaten werden in den genannten
Jahres- und UStVA-Auswertungen ausgeschlossen; andere fehlende Angaben können
weiterhin zu unvollständigen oder fachlich falschen Ergebnissen führen.

## 8. Falls erforderlich: UStVA vorbereiten und abgeben

Nach dem Abgleich des für dich geltenden Voranmeldungszeitraums erstellt der Agent
einen Arbeitsbericht, beispielsweise monatlich **oder** quartalsweise:

```bash
euer vat-report --year 2026 --month 9
euer vat-report --year 2026 --quarter 3 --format csv --output exports/2026-Q3
```

Der Bericht enthält ELSTER-Kennzahlen, Zahllast/Erstattung und Warnungen. Beim
CSV-Export entsteht zusätzlich eine Diagnose-Datei; XLSX ist optional verfügbar.
Bei Bewirtungen wird die belegte abziehbare Vorsteuer nicht auf 70 % gekürzt.
Ein Diagnosehinweis zu `needs_review` bleibt auch dann zu klären, wenn schon ein
vorläufiger Vorsteuerbetrag im Bericht enthalten ist.
Der Agent klärt fehlende Steuerklassifikationen und ausgeschlossene Buchungen,
bevor du die Werte verwendest. Kleinunternehmer sollten Umsatzsteuerthemen nicht
pauschal überspringen: Auch sie können etwa bei Reverse Charge betroffen sein.
Maßgeblich sind die [ELSTER-Hinweise zur UStVA 2026](https://www.elster.de/eportal/helpGlobal?themaGlobal=help_ustva_2026).

**Wichtige Produktgrenze:** `vat-report` ordnet ausschließlich nach Zahlungsdatum
zu. Daraus folgt keine automatische Eignung für jede umsatzsteuerliche
Periodenzuordnung. Insbesondere Soll-/Istbesteuerung, Zeitpunkt des Vorsteuerabzugs
und Reverse-Charge-Sachverhalte müssen anhand deiner Situation geprüft werden;
die [ELSTER-Anleitung](https://www.elster.de/eportal/helpGlobal?themaGlobal=help_ustva_2026)
beschreibt die jeweiligen Anforderungen.

Du prüfst den Bericht und seine Diagnose. Nutze bei Bedarf zusätzlich den
Buchungsexport als CSV oder Excel, um Einzelbuchungen mit Belegen und Kontoauszügen
abzugleichen. Anschließend kopierst du die geprüften Werte anhand der angegebenen
Kennzahlen in die passenden ELSTER-Felder, prüfst die Eingaben und sendest die
Voranmeldung ab. Gegebenenfalls veranlasst du die Zahlung.

`euer` übermittelt keine Anmeldung und
führt keine Überweisung aus. UStVA und EÜR sind grundsätzlich elektronisch zu
übermitteln; ein lokaler Export ist noch keine Abgabe.
Siehe [ELSTER: Rechtliches](https://www.elster.de/eportal/infoseite/rechtliches).
Bewahre das Übermittlungsprotokoll auf. Tatsächliche Steuerzahlungen oder
Erstattungen werden beim späteren Kontoabgleich ebenfalls erfasst.

## 9. Zum Jahreswechsel die EÜR prüfen und in ELSTER übertragen

Der Jahresabschluss beginnt mit dem letzten Monatsabgleich. Du stellst zusätzlich
die Unterlagen rund um den Jahreswechsel bereit, damit ausstehende Zahlungen und
jahresübergreifende Fälle geklärt werden können.

> Bereite die EÜR 2026 vor. Prüfe alle Konten und Belege, zeige offene Fälle und
> jahresübergreifende Zahlungen. Erstelle anschließend die Jahresauswertung und
> Exporte und nenne, was vor der Steuererklärung noch geprüft werden muss.

Der Agent prüft den Jahresbestand einschließlich Privatvorgängen und gleicht
Steuerzahlungen/-erstattungen ab. Anlagegüter, Abschreibungen, gemischte Nutzung
und andere Sonderfälle werden gesondert geklärt. Die CLI kategorisiert und summiert
Buchungen; dadurch ist noch nicht jede steuerliche Abschlusskorrektur erledigt.

Die Jahresauswertungen von `euer` folgen dem Zahlungsdatum. Für regelmäßig
wiederkehrende Zahlungen rund um den Jahreswechsel sieht
[§ 11 EStG](https://www.gesetze-im-internet.de/estg/__11.html) Ausnahmen vor.
Diese werden nicht automatisch durch den Jahresfilter gelöst und gehören in die
fachliche Prüfung. Das tatsächliche Zahlungsdatum sollte dafür nicht verfälscht werden.

```bash
euer incomplete list
euer receipt check --year 2026
euer receipt unbooked --year 2026 --format json
euer summary --year 2026 --include-private
euer private-summary --year 2026
euer report --year 2026 --company "Beispielunternehmen"
euer export --year 2026 --format csv --versioned
```

Öffne den Pfad, den `euer report` ausgibt, lokal im Browser. Im Jahresüberblick
kannst du Monatswerte direkt am Diagramm abrufen und Buchungen anhand ihrer IDs
finden. Den ELSTER-Abschnitt klappst du für die Formularwerte auf.

Über die Spalte `Buchungs-ID` findest du in CSV und Excel die Buchungen wieder,
auf die sich dein Agent bezieht, etwa „Ausgabe #57“ in der Ausgabendatei.

`--versioned` legt einen dedizierten, zeitgestempelten Ordner mit `manifest.json`
an, der die SHA-256-Prüfsummen der Exportdateien sowie den DB-Snapshot-Hash
festhält und versehentliches Überschreiben verhindert. Mit
`euer export --verify PFAD` kann die Dateiunversehrtheit später auch ohne die
ursprüngliche Datenbank kontrolliert werden. PFAD ist der ausgegebene Exportordner
oder seine `manifest.json`; vor einer Weitergabe muss die Prüfung erfolgreich sein.

Auch beim Jahresabschluss ist ein leerer `receipt unbooked`-Scan nur ein
Zuordnungscheck der berücksichtigten Dateien, kein Nachweis für vollständige
oder fachlich richtige Buchungen.

Bei Bedarf kommt `euer vat-report --year 2026` als jährliche Kontrollauswertung
hinzu. Es ersetzt weder die Umsatzsteuer-Jahreserklärung noch die einzelnen UStVA.
Vor dem Abschluss klärt der Agent insbesondere alle Bewirtungen mit
`needs_review`, gleicht Zahlbetrag, Trinkgeld und Vorsteuer mit dem Beleg ab und
kontrolliert die getrennten abziehbaren/nicht abziehbaren Beträge. Der 30-%-Anteil
wird nicht zusätzlich als Privatentnahme gebucht.

Auch Kategorie-/Zeilenzuordnungen müssen zum Formularjahr passen:
`euer list categories --year 2026` zeigt die mitgelieferte Zuordnung. Für unbekannte
Jahre gibt die CLI keine Zeilennummern vor; der Agent kennzeichnet den fehlenden
Formularabgleich. Neue Zuordnungen kommen derzeit über ein Paketupdate, nicht
über einen automatischen Online-Abruf. Die 2026-Zuordnung ist anhand der
BMF-Unterlagen hinterlegt; dies ist keine Bestätigung einer geprüften Live-Maske
in Mein ELSTER. Prüfe dort stets Formularjahr, Feldbezeichnung und Teilfeld.

**Du erhältst:** Jahresauswertung mit verfügbaren EÜR-Zeilennummern, Buchungsexporte,
Privatübersicht, Belegbestand und eine Liste verbleibender Abschlussfragen.
Damit erledigst du den Abschluss selbst:

1. Prüfe die Auswertung und kläre offene Punkte mit deinem Agenten. Nutze den
   CSV-/Excel-Export, um die Einzelbuchungen und Kategoriezuordnungen mit deinen
   Unterlagen abzugleichen. Nach Korrekturen lässt du die Berichte neu erstellen.
2. Öffne die Anlage EÜR für das passende Jahr in ELSTER. Übertrage die geprüften
   Werte per Copy-and-paste anhand der im Bericht angegebenen Zeilennummern in die
   entsprechenden Felder; gleiche dabei auch die Feldbezeichnungen ab. Fehlt die
   Jahreszuordnung, muss die Zuordnung anhand der amtlichen Jahresunterlagen
   zuerst geprüft werden. Abziehbare und nicht abziehbare Bewirtung sind getrennte
   Teilfelder derselben Zeile.
3. Ergänze weitere erforderliche Angaben, prüfe die Eingaben und die
   ELSTER-Prüfmeldungen und sende die Erklärung ab. Bewahre das Übermittlungsprotokoll auf.

Die Berichte und Exporte liefern die Grundlage; Prüfung und Abgabe erledigst du
direkt in ELSTER. Weitere erforderliche Jahreserklärungen bearbeitest du ebenfalls dort.

Im neuen Jahr arbeitest du mit derselben Datenbank weiter; ein jährliches Löschen
oder Zurücksetzen ist nicht nötig. Neue Belege kommen in die passenden
Jahresordner. Für Exporte setzt du einen konkreten Jahrespfad: `exports.directory`
unterstützt keinen `{year}`-Platzhalter.

### Optional: DATEV-Paket für eine Kanzlei vorbereiten

Wenn du mit einer Kanzlei arbeitest, kann der Agent das optionale Add-on
`euer-datev` verwenden. Nach `euer datev doctor --year 2026 --format json`
klärt ihr fehlende Kanzleidaten, Konten und Belegpfade. Der Agent validiert
den gewünschten Zeitraum mit `euer datev validate --year 2026 --format json`.
Nur bei `ready` erzeugt er regulär das ZIP und prüft Bericht, CSV und
Archivmitglieder. Fehlende Belege können mit `--allow-incomplete` nur in
einem ausdrücklich markierten Teilpaket mit Exit 2 übergeben werden.
Relative `Beleglink`-Pfade dienen der manuellen Zuordnung; die Kanzlei prüft
Import und Belegverknüpfung in ihrem DATEV-System. Die vollständigen Optionen
und Upgrade-Hinweise stehen in der [DATEV-Referenz](skills/euer-buchhaltung/references/datev_export.md).

## 10. Sichern, aktualisieren und Regeln pflegen

Sichere regelmäßig die Datenbank sowie Belege, Kontoauszüge, Config, persönliche
`AGENTS.md` und Abgabeprotokolle. Eine einfache Dateikopie der Datenbank sollte nur
bei beendeten Schreibzugriffen erfolgen; bei laufendem Zugriff ist eine konsistente
SQLite-Sicherung erforderlich. CSV-/XLSX-Exporte ersetzen kein vollständiges Backup.

Vor Updates liest du die [Release Notes](RELEASE_NOTES.md). Nach dem Paketupdate
führst du im richtigen Buchhaltungsordner `euer init` für eventuelle Migrationen
und anschließend die dort beschriebenen Prüfungen aus. Den Skill ersetzt der
Agent vollständig durch den Stand der aktiven CLI und lädt ihn neu. Rollen- und
Agenten-Vorlagen werden bei Bedarf anhand eines Diffs geprüft. Dein persönliches
Mandanten-Dossier wird bei Tool- oder Skill-Updates niemals automatisch ersetzt.
Der Block „Agenten-Dateien“ in den Release Notes nennt pro Release den
Handlungsbedarf für Skill, Rolle, Agentenkonfiguration und Dossier. Der
[Upgrade-Ablauf](skills/euer-buchhaltung/references/installation_and_setup.md#agenten-dateien-aktualisieren) beschreibt die
Skill-Bestätigung und den Schutz persönlicher Dateien.
Bei Homebrew kann der Tap dem PyPI-Release zeitversetzt folgen (geplant innerhalb
von sechs Stunden); `brew info euer` und `euer --version` zeigen angebotene und
gestartete Version. Für den Wechsel von pipx/`euercli` zu Homebrew siehe den
[Upgrade-Leitfaden](skills/euer-buchhaltung/references/installation_and_setup.md#von-pipx-zu-homebrew-wechseln).

Beim Bewirtungs-Upgrade bleiben historische Beträge und Vorsteuerwerte erhalten;
`euer init` markiert bisherige Bewirtungen ohne Einzelstatus als `needs_review`.
Der Agent prüft diese am jeweiligen Beleg und berücksichtigt den damaligen
Vorsteuerabzug. Ein späterer Wechsel des globalen Steuermodus entscheidet nicht
über die Behandlung alter Buchungen. Anschließend erstellt er betroffene Berichte
und Exporte neu.

`euer init` führt anstehende Schema-Migrationen transparent und
transaktionssicher aus: Vorab wird automatisch eine konsistente WAL-Sicherung
erstellt (`~/.config/euer/backups/`), anstehende Migrationen und betroffene
Datensätze werden im Preflight-Report angezeigt (auch via `--dry-run`).

## Vorhandene Funktionen und offene Erweiterungen

| Heute nutzbar | Aufgabe des Agenten oder noch offen |
|---|---|
| Lokale Buchungen, Updates und Audit-Log | PDF/OCR-Auslesen und fachliche Zuordnung übernimmt der Agent |
| Soft-Delete, Papierkorb (`trash`) und Undo | `euer undo` nimmt Fehloperationen zurück; versehentliche Löschungen landen im Papierkorb |
| Plausibilitätsprüfungen & Guardrails | Betragsschwelle (> 5.000 €), unscharfe Duplikaterkennung, USt-Konsistenz |
| CSV-/JSONL-Import | Bankformate müssen zuerst normalisiert werden; kein automatischer Bankabruf |
| `incomplete list` und `receipt check` | Erfassen fehlende Felder bzw. fehlende Dateien zu Buchungen; kein vollständiger Kontoabgleich |
| Belegpfade zu vorhandenen Buchungen prüfen | Nicht eingebuchte Dateien erkennen: [Spec 017](../specs/017-nicht-eingebuchte-belege.md), offen |
| Terminalauswertungen, CSV-/XLSX-Exporte und [HTML-Prüfbericht](../specs/014-html-pruefbericht.md) | Kollisionsschutz vor Dateiverlust |
| Sichere Migrationen mit SQLite-Backup | Automatisches Online-Backup und Preflight-Reporting in `euer init` |
| UStVA-Arbeitsbericht und EÜR-Zusammenfassung | Fachliche Abschlussprüfung, Fristenorganisation und ELSTER-Abgabe erfolgen außerhalb der CLI |

## Grundlage dieser Journey

Der Ablauf wurde mit dem [Onboarding-Prompt](templates/onboarding-prompt.md),
dem [Agenten-Template](templates/accountant-role.md), dem
[Buchhaltungs-Skill](skills/euer-buchhaltung/SKILL.md) und dem
[CLI-Referenz](skills/euer-buchhaltung/references/cli_reference.md) abgeglichen. Die technischen Grenzen wurden im
[CLI-Parser](../euercli/cli.py), in der
[Jahresauswertung](../euercli/commands/summary.py), der
[Belegprüfung](../euercli/commands/receipt.py) und dem
[UStVA-Service](../euercli/services/vat_report.py) geprüft.
Die verlinkten amtlichen Quellen ergänzen die Hinweise zu Abgabe und steuerlichen
Grenzen; Recherche-Stand: 23. September 2026.
