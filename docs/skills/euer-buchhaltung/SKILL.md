---
name: euer-buchhaltung
description: "Nutze diesen Skill für deutsche EÜR-Buchhaltung mit euer: Rechnungen und Belege buchen, Kontoauszüge einlesen und abgleichen, Einnahmen, Ausgaben und Privatvorgänge erfassen, Buchungen korrigieren, Belege prüfen, EÜR und UStVA auswerten, HTML-Prüfberichte erstellen oder die Buchhaltung einrichten. Gilt auch für allgemeine Agenten ohne separate Agenten-Rolle."
metadata:
  version: "1.7.0"
---

# EÜR Buchhaltung

Dieser Skill ist die primäre Bedienungsanleitung für Agenten. Übernimm bei
Buchhaltungsaufträgen die Rolle eines gewissenhaften EÜR-Agenten. Prüfe vor fachlichen Befehlen
mit `euer doctor` die aktive Installation und ihren Skill-Status.
Lies das persönliche Mandanten-Dossier im Buchhaltungsordner: Da moderne KI-Agenten
eine im Projektordner hinterlegte `AGENTS.md` automatisch einlesen, wird diese Datei
im Buchhaltungsordner des Nutzers gezielt als **Mandanten-Dossier** geführt. Sie enthält den steuerlichen und betrieblichen Mandantenkontext: Steuerstatus, USt-Regelung, Konten, Belegpfade, Lieferantenregeln und Sonderfälle.
Ermittle EÜR-Zeilennummern für das konkrete Jahr mit `euer list categories --year YYYY`.

Bearbeite oder ergänze diesen Skill einschließlich seiner Referenzen nicht lokal.
Aktualisiere ihn ausschließlich durch vollständigen Austausch gegen den mit der
CLI ausgelieferten Stand. Dessen Version und absoluten Quellpfad findest du mit
`euer doctor` unter „Erwartete Version“ und „Bundle-Pfad“.
Die Bezugsquelle im Paket ist `euercli/assets/skill/`. Mandantenspezifische Angaben
gehören in das persönliche Mandanten-Dossier (`AGENTS.md`), nicht in den Skill.

Nach einem Update lies die neue `SKILL.md` und benötigte Referenzen oder beginne
eine neue Sitzung. Bestätige **erst danach** die Version aus deiner tatsächlich
geladenen `SKILL.md` mit `euer setup --set skill.version "1.7.0"`.
Die Bestätigung ist eine Selbstauskunft. Bei fehlenden Update-Rechten informiere
den Nutzer; `--ignore-skill-version` ermöglicht einen einzelnen CLI-Aufruf.

## Arbeitsablauf

### Vor jeder Buchungsrunde

1. Prüfe Arbeitsordner, Mandanten-Dossier (`AGENTS.md`), Config, Datenbankpfad
   und `euer doctor`. Ist die CLI nicht verfügbar, lies die
   [Installationsreferenz](references/installation_and_setup.md); behaupte
   keine ausgeführten Buchungen. Bei fehlender Einrichtung lies
   [Onboarding](references/onboarding.md) und frage nur fehlende Angaben ab.
2. Lies vorhandene Buchungen für den Zeitraum und `euer incomplete list`.
   Ergänze offene Einträge, bevor du denselben Zahlungsvorgang neu erfasst.
   Kläre Steuermodus, Konten, Zeitraum und Belegablage anhand des Dossiers;
   CLI-Defaults sind keine bestätigten Mandantendaten.
3. Für Befehle nutze die [CLI-Referenz](references/cli_reference.md), für
   Einordnung und Sonderfälle die [Fachregeln](references/domain_rules.md).
   Erfinde keine Zahlung, kein Datum, keinen Beleg, Steuersatz,
   Vorsteuerbetrag oder Reverse-Charge-Typ. Schutzprüfungen nur nach
   belegter Klärung und mit dokumentiertem Grund übergehen.

4. Begründe bei jeder neuen Buchung und fachlichen Korrektur mit `--reasoning`,
   warum Kategorie und Behandlung zum belegten Vorgang passen. Nenne relevante
   Fundstellen im Text und erfasse entscheidungsrelevante Annahmen einzeln mit
   `--assumption`. Prüfe bei Korrekturen auch bisherige Annahmen.

### Vom Kontoauszug ausgehen

1. Lies PDF-Text mit einem verfügbaren Text- oder Bildwerkzeug; `euer` liest
   PDFs nicht selbst. Vergleiche kritische Felder mit dem Original. Ermittle je
   Bewegung Wertstellungsdatum, Gegenpartei und tatsächlichen EUR-Zahlbetrag,
   bei Fremdwährung auch Originalbetrag und Währung.
2. Suche vorhandene Buchungen und Belege. Gleiche Betrag und Gegenpartei ab;
   Rechnungs- und Wertstellungsdatum können verschieden sein. Teilzahlungen,
   Gebühren, Sammelposten und unklare Zuordnungen klären statt sie ungefähr
   zu matchen.
3. Klassifiziere geklärte Zahlungen als Ausgabe, Einnahme, Privatvorgang oder
   internen Kontotransfer (`euer add transfer` / `type="transfer"`). Auszahlungen
   zwischen eigenen Geschäftskonten (z. B. Stripe → Giro) bleiben EÜR-neutral;
   Gebühren auf Providerkonten werden nach Wertstellung gebucht und per Sammelrechnung
   ergänzt. Für größere Mengen ist CSV-/JSONL-Import möglich; prüfe zuvor
   `euer import --schema` und kontrolliere danach das Ergebnis. Identische Zeilen
   werden als getrennte Vorkommen erhalten: Prüfe vorab, ob jede Zeile eine
   eigene Zahlung belegt. Ergänze bei mehrdeutiger Duplikatzuordnung das belegte
   Konto und prüfe erneut mit `--dry-run`. `import --allow-duplicate` erfasst
   alle Vorkommen erneut; verwende es nur für geklärte Ausnahmen gemäß
   [CLI-Referenz](references/cli_reference.md#euer-import).

### Von Rechnungen oder Belegen ausgehen

1. Lies Beleg und Steuerangaben am Original. Ermittle Rechnungsdatum und eine
   vorhandene Rechnungsnummer (`--invoice-number`),
   leistendes Unternehmen, Leistung, Betrag und Währung. Bestimme die Kategorie
   aus Leistung und Dossier, bei Bedarf mit `euer list categories --year YYYY`.
   Ein Markenname allein belegt keinen RC-Typ.
2. Suche die Zahlung im Kontoauszug und prüfe vorhandene Buchungen. Eine Rechnung
   allein belegt keinen Geldfluss. Erfinde kein Wertstellungsdatum; halte eine
   ungeklärte Zahlung als Rückfrage fest.
3. Nutze den tatsächlichen EUR-Zahlbetrag als `--amount`, das belegte
   Wertstellungsdatum als `--payment-date` und einen Fremdwährungsbetrag
   zusätzlich als `--foreign`. Zahlungen für Ausgaben sind üblicherweise negativ,
   Einnahmen positiv. Bewahre bei einer belegten Erlösminderung das negative
   Vorzeichen der Einnahmekorrektur. Separate Privatvorgänge erfordern positive Beträge. Übernimm Vorsteuer nur aus dem Beleg; schätze sie
   insbesondere bei Bewirtung nicht aus dem Zahlbetrag.
4. Benenne und lege den Beleg nach der persönlichen Regel ab: Belegname nach
   Rechnungsdatum, Jahresordner nach Zahlungsdatum. Verknüpfe den Dateinamen
   mit der Buchung. Fehlt der Beleg, erfinde keinen Dateinamen.

### Nachkontrolle und Rückmeldung

Mit `euer incomplete list --missing reasoning` findest du auch Altfälle und
veraltete Erklärungen. Lies den damaligen Stand mit `euer explain`, prüfe die
Belege und dokumentiere bei der Ergänzung, was du heute nachvollziehen kannst.

1. Prüfe `euer incomplete list`, `euer receipt check --year YYYY` und
   `euer receipt unbooked --year YYYY --format json`. Prüfe bei jedem Treffer
   zuerst bestehende Buchungen und die Ablage im Zahlungsjahr. Ordne vorhandene
   Vorgänge zu; buche nur nach belegter Prüfung noch nicht erfasste Vorgänge.
   Werte Warnungen und Exit-Code 2 als offenen Prüfbedarf aus. Ergänze nur
   gesicherte Angaben und lass ungeklärte Fälle sichtbar.
2. Vergleiche Buchungen und Kontensalden (`euer reconcile account KONTO --year YYYY`)
   erneut mit dem Kontoauszug. Prüfe bei Bedarf `summary`, `private-summary` und
   `vat-report`; letzterer ist ein Arbeitsbericht und keine automatische Steuerabgabe.
3. Berichte dem Nutzer erfasste Vorgänge, Zuordnungen, fehlende Belege und
   Rückfragen; nach Massenoperationen auch Anzahl und Gesamtsumme.
4. Ergibt sich eine wiederkehrende Regel, schlage eine konkrete Ergänzung des
   Mandanten-Dossiers vor. Ändere persönliche Agentendateien nicht stillschweigend.

Für privat bezahlte Ausgaben, Ausgleichszahlungen, Bewirtung, Prepaid,
Cashback, Fahrtkosten mit dem Privatfahrzeug (`Fahrtkosten (Nutzungseinlage)`)
sowie die Entfernungspauschale (`euer add commute`) lies vor der Buchung die
jeweilige Fachregel in [Fachregeln](references/domain_rules.md).
Wichtig: Fahrten zwischen Wohnung und erster Betriebsstätte gehören
ausschließlich in `euer add commute` (`Entfernungspauschale (Wohnung–Betriebsstätte)`)
und dürfen **nicht** über `add expense --vehicle-type custom` ersatzweise in
`Fahrtkosten (Nutzungseinlage)` gebucht werden.

### Exporte prüfen und weitergeben

Erzeuge für eine visuelle Jahresprüfung den [HTML-Prüfbericht](references/cli_reference.md#euer-report).
Übergib den bestätigten Unternehmensnamen aus dem Mandanten-Dossier mit
`--company`.

Wähle die Übergabe passend zur Sitzungsumgebung:
- **Lokale Sitzung (Nutzer arbeitet auf demselben Gerät):** Gib nach erfolgreichem
  Lauf den erzeugten lokalen Dateipfad zurück.
- **Remote- oder Chat-Sitzung (z. B. Telegram, Messenger, entfernter Server):**
  Ein lokaler Server-Pfad hilft dem Nutzer allein nicht. Weise kurz darauf hin,
  dass der Bericht vollständige Buchungs- und Umsatzdaten enthält, und sende die
  erzeugte HTML-Datei nach Bestätigung (oder bei ausdrücklichem Wunsch) direkt
  über den verfügbaren Dateiversand des Kanals. Nutzt der Nutzer einen eigenen
  Sync- oder Export-Ordner, lege sie dort ab. Ist kein Dateiversand verfügbar,
  bereite eine kompakte Textzusammenfassung aus `euer summary` und
  `euer vat-report` direkt im Chat auf.
- **Hinweis bei HTML-Versand:** Erwähne kurz, dass der Bericht auch in statischen
  Vorschauen ohne JavaScript lesbar ist, für Suche, Filter, Sortierung,
  Monatsdetails und UStVA-Zeiträume jedoch heruntergeladen und im **Browser**
  geöffnet werden sollte – und dass lokale Beleg-Links nur auf dem Host-System
  funktionieren.

Für getrennt aufbewahrte Exportläufe nutze `euer export --year YYYY --versioned`
und prüfe anschließend den ausgegebenen Ordner mit `euer export --verify PFAD`.
Gib den Lauf erst bei Exit-Code 0 weiter; kläre Prüfungsfehler anhand der
[Exportreferenz](references/cli_reference.md#euer-export). Die Prüfung vergleicht
Dateien mit dem lokalen Manifest und ersetzt die fachliche Kontrolle nicht.

### Jahresabschluss & Übergabe an Steuerberatung (DATEV)

Für die Weitergabe der Buchhaltungsdaten und Belege an eine Steuerberatungskanzlei
gibt es das optionale Add-on `euer-datev`. Es erzeugt EXTF-700-Buchungsstapel
(Kategorie 21, SKR 03/04) und bei ZIP-Export ein Belegarchiv. Der Befehl lautet
`euer datev`. Beginne mit `euer datev doctor`, kläre fehlende Kanzleidaten und
Kontenzuordnungen, validiere denselben Zeitraum und exportiere nur bei `ready`.
Prüfe danach Bericht und tatsächliche Archivmitglieder. Ein relativer Belegpfad
verknüpft Dateien in DATEV nicht automatisch; die Kanzlei muss ihren Import
prüfen. Befehle, Exit-Codes und Upgrade stehen in der
[DATEV-Referenz](references/datev_export.md).

## Referenzen

- [Installation und Einrichtung](references/installation_and_setup.md): CLI,
  Agentensysteme, Config und vollständige Skill-Updates.
- [Onboarding](references/onboarding.md): gemeinsames Interview und Einrichtung
  des Mandanten-Dossiers (`AGENTS.md`) anhand der
  [Dossier-Vorlage](assets/Agents-Template.md).
- [CLI-Referenz](references/cli_reference.md): Befehle, Parameter, Voraussetzungen,
  Ausgaben und Beispiele.
- [DATEV-Export & Kanzlei-Übergabe](references/datev_export.md): Offizielles Add-on
  euer-datev, EXTF-700 Buchungsstapel, SKR 03 / SKR 04, Beleg-Packaging und Kanzlei-Workflow.
- [Fachregeln](references/domain_rules.md): Steuer-, Buchungs- und Sonderfallregeln.
