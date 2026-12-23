# haushaltsdaten

Kommunale Haushaltspläne (PDF, CSV, XML) in eine CSV umwandeln, die Summen nachrechnen und jeden
Betrag auf der PDF-Seite nachprüfen. Gedacht für Journalistinnen, Ratsmitglieder und alle, die mit
den Zahlen ihrer Stadt arbeiten wollen, ohne sie abzutippen.

Jeder Betrag trägt Bereich (Ebene, Nummer, Name), Zeile, Jahr, Datei und Seite. Was nicht sicher
gelesen oder zugeordnet werden kann, wird gemeldet, nicht geraten.

## Schnellstart

Python 3.10 oder neuer, im Projektordner (die Profile liegen in `profile/`, daher `-e`):

```
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[ansicht]"      # Linux/macOS: .venv/bin/python
haushaltsdaten profile
haushaltsdaten einlesen testdaten/dortmund/haushaltsplan-2025_2026.pdf --profil dortmund_pdf --ausgabe ausgabe/dortmund
haushaltsdaten ansicht ausgabe/dortmund
```

`einlesen` schreibt `haushaltsdaten.csv`, `pruefbericht.json` und bei PDF `fundstellen.json`
(Position jedes Betrags). Exit-Code 0: alles in Ordnung; 1: Abweichung, Lesefehler oder
Zuordnungsfehler; 2: Bedienfehler.

`ansicht` öffnet einen Server, der nur auf `127.0.0.1` hört (Standard-Port 8765, `--port`). Die Adresse
steht in der Ausgabe. Links Bereiche mit Suche, in der Mitte Zeilen mal Jahre, rechts die PDF-Seite;
ein Klick auf einen Betrag markiert die Stelle. Liegt die PDF nicht mehr am alten Ort: `--pdf DATEI`.
Eine Korrektur braucht eine Begründung und landet in `korrekturen.json`; `haushaltsdaten.csv` bleibt
unverändert, `haushaltsdaten_korrigiert.csv` nennt in der Spalte `korrigiert` den Originalwert.

Unter Windows geht es auch ohne Kommandozeile: `starten.bat` doppelklicken und eine Stadt wählen. Beim
ersten Mal wird der Plan eingelesen (etwa eine Minute), danach öffnet sich die Ansicht im Browser. Die
PDF-Dateien müssen in `testdaten/` liegen, die Adressen stehen in `testdaten/QUELLEN.md`.

## Geprüfte Kommunen

Vollständige Läufe mit den Dateien aus `testdaten/`, Stand 2026-12-23.

| Profil | Quelle | Beträge | Regeln geprüft | Abweichungen | Lesefehler | Zuordnungsfehler | ungeprüfte Beträge |
|---|---|---:|---:|---:|---:|---:|---:|
| dortmund_pdf | Haushaltsplan 2025/2026 | 20.006 | 5.796 | 0 | 0 | 0 | 0 |
| duisburg_pdf | Haushaltsplan 2025/2026 | 13.566 | 3.878 | 0 | 0 | 0 | 364 |
| aachen_pdf | Haushaltsplan 2026, Band I | 62.778 | 22.800 | 0 | 0 | 0 | 0 |
| duesseldorf_pdf | Teilergebnispläne, Entwurf 2026 | 39.498 | 10.896 | 0 | 0 | 0 | 0 |
| koeln_pdf | 1. Veränderungsnachweis 2025/2026 | 231 | 56 | 0 | 0 | 0 | 35 |
| duesseldorf_xml | Entwurf 2026 (XML) | 49.002 | 10.896 | 0 | 0 | 0 | 9.504 |
| dortmund_csv | Gesamtergebnisplan (CSV) | 231 | 63 | 0 | 0 | 0 | 0 |
| aachen_csv | Entwurf 2026 (CSV) | 14.876 | 0 | 0 | 0 | 0 | 14.876 |

"0 Abweichungen" heißt: Die geprüften Summen gehen auf. Ungeprüfte Beträge stehen in keiner
Summenregel.

Gegenprobe Summe der Produktbereiche (Zeilen 10 und 17, alle Jahre) gegen den Gesamtergebnisplan:
Duisburg weicht um höchstens 1 Euro ab (Rundung). In Dortmund zählt der Produktbereich 017
(Stiftungen, Sonderhaushalt) nicht zum Gesamtergebnisplan; ohne ihn sind es höchstens 2 Euro, mit ihm
ist die Differenz genau sein Betrag. **Wer Produktbereiche addiert, lässt 017 weg.**

## Format der CSV

Semikolon, UTF-8 mit BOM, eine Zeile je Betrag.

| Spalte | Bedeutung |
|---|---|
| ags, kommune | Amtlicher Gemeindeschlüssel, Name |
| haushaltsjahr, planjahr | Jahr des Betrags, Jahr des Plans |
| ebene | gesamt, produktbereich, amt, eigenbetrieb, sonderhaushalt, produkt, psp_element, bezirk |
| produkt_nr, produkt_name | Nummer und Name des Bereichs |
| konto, konto_name | Zeilennummer oder Kostenart und ihre Bezeichnung laut Profil |
| konto_name_gedruckt | Bezeichnung im PDF, nur wenn sie abweicht |
| konto_art | ertrag, aufwand, summe |
| art | ergebnis, vorl_ergebnis, ansatz, plan, entwurf |
| betrag | einheitliches Vorzeichen: Erträge positiv, Aufwendungen negativ |
| betrag_gedruckt | Vorzeichen wie im Dokument |
| quelle_datei, quelle_seite, quelle_stelle | Fundort |
| pruefstatus | ok, abweichung, ungeprueft |

Der Schlüssel `ebene`, `produkt_nr`, `konto`, `haushaltsjahr` ist bei PDF-Quellen eindeutig, sonst
meldet der Lauf `doppelter_schluessel`. Dezimalzeichen mit `--dezimal punkt|komma`.

## Neues Profil anlegen

1. Im PDF eine Seite mit Ergebnisplan ansehen: Tabellenkopf (welches Jahr ist Ergebnis, Ansatz,
   Planung?), Kopfzeile des Bereichs, Zeilen ab 27.
2. Ein ähnliches Profil aus `profile/` kopieren, z. B. `dortmund_pdf.yaml`; `name`, `kommune`, `ags`,
   `planjahr` anpassen. `erbt: nrw_ergebnisplan.yaml` liefert die Zeilen 1 bis 26.
3. `spalten`: je Zahlenspalte `jahr` und `art`, genau wie im Tabellenkopf.
4. `vorzeichen`: je Kategorie `gleich` oder `umkehr`, damit Aufwand in `betrag` negativ wird.
5. `quelle.muster`: Text, der nur auf Tabellenseiten steht (z. B. `Teilergebnisplan\s+Ergebnis`).
6. `quelle.kopf`: je Ebene ein Muster mit Gruppe `(?P<nr>...)`; `namen_muster` mit `(?P<name>...)`.
   Zwischen Wort und Nummer `\s*` schreiben.
7. `zeilen` und `summenregeln` ab Zeile 27 ergänzen. Heißen die Zeilen in Teilplänen anders als im
   Gesamtplan, unter `tabellen` je Tabellenart (`muster` auf die Kopfzeile) eigene angeben.
8. Nur bei Bedarf: `abschnitte` (Sonderhaushalte, die Nummern wiederholen), `psp_ebene` und
   `gruppen_muster` (Kostenarten je PSP-Element).
9. Erst wenige Seiten lesen (`--seiten 90-100`), dann in der Ansicht Stichproben anklicken, dann alles.
   `zuordnung_fehlt` heißt: Kein Kopfmuster passt auf diese Seite.

## Grenzen

- Keine gescannten PDFs (keine Texterkennung).
- Gelesen werden Ergebnispläne. Teilfinanzpläne und Investitionsübersichten kommen in den
  Dokumenten vor, werden aber nicht gelesen.
- Lässt ein Plan leere Zeilen weg, bleiben die betroffenen Summen ungeprüft.
- Köln: nur der Ergebnisplan "inkl. VN" (S. 45), nicht die Fassung "vor VN" (S. 11).
- Duisburg S. 101 wiederholt S. 100 wortgleich; sie wird einmal übernommen und im Prüfbericht genannt.
- Keine Rechtsverbindlichkeit: maßgeblich ist allein der beschlossene Haushaltsplan. Summenprüfungen
  finden nicht jeden Fehler; vor einer Veröffentlichung die Zahl auf der Seite ansehen.

## Datenquellen

Offizielle Veröffentlichungen der Städte Düsseldorf, Dortmund, Duisburg, Köln und Aachen; Adressen
und Lizenzen je Datei in [testdaten/QUELLEN.md](testdaten/QUELLEN.md). Für einige PDFs ist die
Lizenz dort als ungeklärt vermerkt: vor einer Weitergabe prüfen.

## Lizenz

GPL-3.0-or-later, siehe [LICENSE](LICENSE).

## KI-Hinweis

Code, Profile, Tests und diese Beschreibung wurden mit Unterstützung eines KI-Systems (Claude)
erstellt. Die Ergebnisse sind durch Tests und Summenregeln geprüft, nicht durch eine vollständige
menschliche Durchsicht.
