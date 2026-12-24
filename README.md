# haushaltsdaten

Kommunale Haushaltspläne (PDF, CSV, XML) in eine CSV umwandeln, die Summen nachrechnen und jeden
Betrag auf der PDF-Seite nachprüfen. Gedacht für Journalistinnen, Ratsmitglieder und alle, die mit
den Zahlen ihrer Stadt arbeiten wollen, ohne sie abzutippen.

Jeder Betrag trägt Bereich (Ebene, Nummer, Name), Zeile, Jahr, Datei und Seite. Was nicht sicher
gelesen oder zugeordnet werden kann, wird gemeldet, nicht geraten.

![Betrag anklicken, Fundstelle im PDF sehen](docs/bilder/ergebnis.png)

<sub>Beispiel: Teilergebnispläne, Entwurf 2026. Daten: Landeshauptstadt Düsseldorf, [CC BY 3.0 DE](https://creativecommons.org/licenses/by/3.0/de/).</sub>

## Schnellstart

Python 3.10 oder neuer, im Projektordner. Umgebung anlegen und aktivieren (Windows, PowerShell oder
Eingabeaufforderung):

```
python -m venv .venv
.venv\Scripts\activate
python -m pip install -e ".[ansicht]"
```

Linux/macOS: `python3 -m venv .venv`, dann `source .venv/bin/activate` und derselbe `pip`-Befehl.
Verweigert PowerShell das Aktivieren, nimm die Eingabeaufforderung (`cmd`).

Die Haushaltspläne liegen nicht im Repository. Für den ersten Versuch reicht der kleine Kölner Plan
(0,6 MB; unter Linux/macOS `curl` statt `curl.exe`):

```
curl.exe -L --create-dirs -o testdaten/koeln/vn_verwaltung_1_hpl_2025_2026.pdf https://www.stadt-koeln.de/mediaasset/content/pdf20/vn_verwaltung_1_hpl_2025_2026.pdf
haushaltsdaten profile
haushaltsdaten einlesen testdaten/koeln/vn_verwaltung_1_hpl_2025_2026.pdf --profil koeln_pdf --ausgabe ausgabe/koeln
haushaltsdaten ansicht ausgabe/koeln
```

`einlesen` meldet hier **eine Abweichung** (Exit-Code 1): Der Verrechnungssaldo 2023 (Zeile 33) ist im
Plan selbst um 3.000.001 Euro höher als seine Teile. Die übrigen Adressen stehen in
[testdaten/QUELLEN.md](testdaten/QUELLEN.md).

`einlesen` schreibt `haushaltsdaten.csv`, `pruefbericht.json` und bei PDF `fundstellen.json`
(Position jedes Betrags). Exit-Code 0: keine Abweichung gefunden (das heißt nicht, dass alles geprüft
wurde: Zahl der geprüften Regeln und ungeprüften Beträge ansehen); 1: Abweichung, Lesefehler oder
Zuordnungsfehler; 2: Bedienfehler, unlesbare Datei oder nichts übernommen.

### Was gemeldet wird

- Die Jahreszeile im Tabellenkopf (PDF, CSV) bzw. in den Angaben der XML-Datei muss zu `spalten` im
  Profil passen. Seiten mit anderen Jahren, ohne Jahreszeile oder mit einer Einheit wie
  „TEUR“, „in 1000 €“ oder „Mio.“ im Kopf oder unter der Tabelle werden nicht übernommen. Passt keine Seite, bricht das Programm ab.
- Eine Zeile mit bekannter Nummer und Bezeichnung ohne lesbaren Betrag ist ein Lesefehler.
- Seiten ohne lesbaren Text (z. B. eingescannt) und Lücken in der Zeilenfolge stehen als Hinweis in
  der Ausgabe und im Prüfbericht; sie ändern den Exit-Code nicht.

`ansicht` öffnet einen Server, der nur auf `127.0.0.1` hört (Standard-Port 8765, `--port`). Die Adresse
steht in der Ausgabe. Links Bereiche mit Suche, in der Mitte Zeilen mal Jahre, rechts die PDF-Seite;
ein Klick auf einen Betrag markiert die Stelle. `fundstellen.json` merkt sich den Weg zur PDF
nur relativ zum Ausgabeordner. Liegt die PDF auf einem anderen Laufwerk, führt der Weg über den
Benutzerordner oder wurde sie verschoben, gib sie mit `--pdf DATEI` an.
Eine Korrektur braucht eine Begründung und landet in `korrekturen.json`; `haushaltsdaten.csv` bleibt
unverändert, `haushaltsdaten_korrigiert.csv` nennt in der Spalte `korrigiert` den Originalwert.

Unter Windows geht es auch ohne Kommandozeile: `starten.bat` doppelklicken und eine Stadt wählen. Beim
ersten Mal lädt es den Plan von der Seite der Stadt und liest ihn ein (etwa eine Minute), danach öffnet
sich die Ansicht im Browser. Die Adressen stehen in `testdaten/QUELLEN.md`.

## Geprüfte Kommunen

Vollständige Läufe mit den Dateien aus `testdaten/`, Stand 2026-12-23.

| Profil | Quelle | Beträge | Regeln geprüft | Abweichungen | Lesefehler | Zuordnungsfehler | ungeprüfte Beträge |
|---|---|---:|---:|---:|---:|---:|---:|
| dortmund_pdf | Haushaltsplan 2025/2026 | 20.006 | 5.796 | 0 | 0 | 0 | 0 |
| duisburg_pdf | Haushaltsplan 2025/2026 | 13.566 | 3.878 | 0 | 0 | 0 | 364 |
| aachen_pdf | Haushaltsplan 2026, Band I, nur Kostenarten je Vorhaben | 62.778 | 22.800 | 0 | 0 | 0 | 0 |
| duesseldorf_pdf | Teilergebnispläne, Entwurf 2026 | 39.498 | 10.896 | 0 | 0 | 0 | 0 |
| koeln_pdf | 1. Veränderungsnachweis 2025/2026 | 231 | 63 | 1 | 0 | 0 | 0 |
| duesseldorf_xml | Entwurf 2026 (XML) | 49.002 | 10.896 | 0 | 0 | 0 | 9.504 |
| dortmund_csv | Gesamtergebnisplan (CSV) | 231 | 63 | 0 | 0 | 0 | 0 |
| aachen_csv | Entwurf 2026 (CSV) | 14.876 | 0 | 0 | 0 | 0 | 14.876 |

"0 Abweichungen" heißt: Die geprüften Summen gehen auf. Ungeprüfte Beträge stehen in keiner
Summenregel. Die eine Abweichung in Köln steht so im Plan (Zeile 33, Jahr 2023). Bei centgenau
gedruckten Beträgen dürfen Summen um einen Cent je Summand abweichen, bei ganzen Euro um 1 Euro.

Gegenprobe Summe der Produktbereiche (Zeilen 10 und 17, alle Jahre) gegen den Gesamtergebnisplan:
Duisburg weicht um höchstens 1 Euro ab (Rundung). In Dortmund zählt der Produktbereich 017
(Stiftungen, Sonderhaushalt) nicht zum Gesamtergebnisplan; ohne ihn sind es höchstens 2 Euro, mit ihm
ist die Differenz genau sein Betrag. **Wer Produktbereiche addiert, lässt 017 weg.**

## Format der CSV

Semikolon, UTF-8 mit BOM, eine Zeile je Betrag, Dezimalkomma (`--dezimal punkt` für Programme, die
einen Punkt erwarten). Textfelder, die mit `=`, `+`, `-`, `@`, Tab oder Zeilenumbruch beginnen, bekommen
ein `'` davor, damit ein Tabellenprogramm sie nicht als Formel ausführt.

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
meldet der Lauf `doppelter_schluessel`.

## Neues Profil anlegen

1. Im PDF eine Seite mit Ergebnisplan ansehen: Tabellenkopf (welches Jahr ist Ergebnis, Ansatz,
   Planung?), Kopfzeile des Bereichs, Zeilen ab 27.
2. Ein ähnliches Profil aus `src/haushaltsdaten/profile/` in einen eigenen Ordner `profile/`
   kopieren, z. B. `dortmund_pdf.yaml`; `name`, `kommune`, `ags`,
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
- Aachen (PDF): nur die Kostenarten je Vorhaben ab S. 1506, nicht der Gesamtergebnisplan (S. 183) und nicht
  die Blätter der Produktbereiche (ab S. 193). Die Ebene `bezirk` wiederholt Beträge der Vorhaben; wer
  addiert, lässt sie weg.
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
