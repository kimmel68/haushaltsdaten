"""PDF-Quellen lesen, gesteuert durch das Profil.

Ablauf je Seite: Zeichen zu Zeilen gruppieren, Zahlen über ihre rechte Kante den
Jahresspalten zuordnen (die Kanten kommen aus den Zahlen der Seite selbst), Zeilen
mit ``zeilennummer`` (01 bis 99) oder ``kostenart`` (8 Ziffern) erkennen.
Zahlen werden Zeichen für Zeichen zugeordnet, nicht über das Zerlegen von Text,
damit zusammengeklebte Nachbarspalten (``0 0 00 0 0``) richtig getrennt werden.
Nicht sicher lesbare Werte werden als Lesefehler gemeldet, nie geraten.
"""

import os
import re
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Optional

import pdfplumber
import pypdfium2
import pypdfium2.raw as pdfium_c

from .aufbau import baue_zeile, lesefehler
from .modell import Abweichung
from .profil import tabellen_profil
from .zahlen import lies_betrag

NUMSET = frozenset("0123456789.,-+\u2212")
VORZEICHEN = frozenset("+-\u2212")
ZEILE_RE = re.compile(r"^\s*(?P<code>0?\d{1,2})\s")
KOSTENART_RE = re.compile(r"^\s*(?P<code>\d{8})\s+")
GAP = 1.2          # größte Lücke innerhalb einer Zahl
SIGN_GAP = 4.0     # ein Vorzeichen darf etwas weiter weg stehen
EDGE_TOL = 0.8     # Abstand, ab dem ein Zeichen als rechte Kante gilt
CLUSTER_TOL = 1.0  # Zahlenenden innerhalb dieses Abstands gehören zu einer Spalte
LINE_TOL = 2.0     # Zeichen mit kleinerem Versatz in der Grundlinie gehören zur selben Zeile


def _zeilen_aus_zeichen(chars: list) -> list:
    """Gruppiert Zeichen nach Grundlinie; jede Zeile links nach rechts sortiert."""
    sortiert = sorted((c for c in chars if c["text"].strip()), key=lambda c: (c["top"], c["x0"]))
    zeilen = []
    for c in sortiert:
        if zeilen and abs(zeilen[-1][0]["top"] - c["top"]) <= LINE_TOL:
            zeilen[-1].append(c)
        else:
            zeilen.append([c])
    for z in zeilen:
        z.sort(key=lambda c: c["x0"])
    return zeilen


def _zeilentext(zeile: list) -> str:
    teile = []
    letzter = None
    for c in zeile:
        if letzter is not None and c["x0"] - letzter["x1"] > GAP:
            teile.append(" ")
        teile.append(c["text"])
        letzter = c
    return "".join(teile)


def _zahl_token(zeile: list) -> list:
    """Zusammenhängende Zahlzeichen je Token, als Liste (Text, x0, x1)."""
    tokens = []
    aktuell = []
    for c in zeile:
        if c["text"] in NUMSET:
            if aktuell and c["x0"] - aktuell[-1]["x1"] > GAP:
                tokens.append(aktuell)
                aktuell = []
            aktuell.append(c)
        elif aktuell:
            tokens.append(aktuell)
            aktuell = []
    if aktuell:
        tokens.append(aktuell)
    out = []
    for t in tokens:
        ende = t[-1]
        if ende["text"] in VORZEICHEN and len(t) > 1:
            ende = t[-2]  # nachgestelltes Minus zählt nicht zur Kante der Ziffern
        out.append(("".join(c["text"] for c in t), t[0]["x0"], ende["x1"]))
    return out


def _ist_datenzeile(zeile: list, label_re: re.Pattern) -> Optional[re.Match]:
    """Datenzeile: Label am Anfang und danach mindestens ein gültiger Betrag."""
    m = label_re.match(_zeilentext(zeile))
    if not m:
        return None
    tokens = _zahl_token(zeile)
    werte = 0
    for text, _x0, _x1 in tokens[1:]:
        try:
            lies_betrag(text)
            werte += 1
        except ValueError:
            continue
    return m if werte >= 1 else None


def _kanten(zeilen: list, ohne_null: bool = True) -> list:
    """Rechte Kanten der Jahresspalten: Zahlenenden, die in genug Zeilen vorkommen.

    ``zeilen`` sind Paare (Zeile, hat_label): Bei Datenzeilen ist das erste Zahlenfeld die
    Zeilennummer bzw. Kostenart und zählt nicht. Nullen werden zuerst nicht berücksichtigt:
    ihre Lage ist in manchen Tabellen verschoben (zusammengeklebte Nullen).
    """
    xs = []
    for zeile, hat_label in zeilen:
        tokens = _zahl_token(zeile)
        for text, _x0, x1 in (tokens[1:] if hat_label else tokens):
            try:
                wert = lies_betrag(text)
            except ValueError:
                continue
            if ohne_null and wert == 0:
                continue
            xs.append(x1)
    xs.sort()
    cluster = []
    for x in xs:
        if cluster and x - cluster[-1][-1] <= CLUSTER_TOL:
            cluster[-1].append(x)
        else:
            cluster.append([x])
    # Eine einzelne Zeile (z. B. Summenzeile am Seitenende) genügt: jede ihrer Zahlen ist eine Spalte.
    mindest = 1 if len(zeilen) == 1 else max(2, int(0.3 * len(zeilen)))
    return sorted(sum(c) / len(c) for c in cluster if len(c) >= mindest)


def _kante(x1: float, kanten: list) -> Optional[int]:
    for i, k in enumerate(kanten):
        if abs(x1 - k) <= EDGE_TOL:
            return i
    return None


def _spalten_zahlen(zeile: list, kanten: list) -> tuple:
    """Ordnet Zahlen über ihre rechte Kante zu.

    Gibt (zuordnung, mehrfach, reste, erster_start, stellen) zurück: zuordnung maps Spaltenindex auf
    Text, mehrfach listet Doppelbelegungen, reste sind Zahlzeichen rechts vom ersten Betrag,
    die zu keiner Spalte gehören.
    """
    zeichen = sorted((c for c in zeile if c["text"] in NUMSET), key=lambda c: c["x0"])
    # Nachgestelltes Minus (258.986.127-) gehört zur Ziffer davor und bestimmt deren Kante.
    nachgestellt = {}
    for i, c in enumerate(zeichen):
        if c["text"] in VORZEICHEN and i > 0 and zeichen[i - 1]["text"] not in VORZEICHEN:
            vor = zeichen[i - 1]
            danach = zeichen[i + 1]["x0"] - c["x1"] if i + 1 < len(zeichen) else 1e9
            if c["x0"] - vor["x1"] <= GAP and danach > GAP:
                nachgestellt[i - 1] = i
    suffix_idx = set(nachgestellt.values())
    zuordnung = {}
    stellen = {}
    mehrfach = []
    verbraucht = set()
    erster_start = None
    j = len(zeichen) - 1
    while j >= 0:
        if j in suffix_idx:
            j -= 1
            continue
        c = zeichen[j]
        spalte = _kante(c["x1"], kanten)
        if spalte is None:
            j -= 1
            continue
        teil = [c]
        verbraucht.add(j)
        if j in nachgestellt:
            teil.append(zeichen[nachgestellt[j]])
            verbraucht.add(nachgestellt[j])
        k = j - 1
        while k >= 0:
            p = zeichen[k]
            if k in suffix_idx:
                break
            if _kante(p["x1"], kanten) is not None:
                break
            luecke = teil[0]["x0"] - p["x1"]
            erlaubt = SIGN_GAP if p["text"] in VORZEICHEN else GAP
            if luecke > erlaubt:
                break
            teil.insert(0, p)
            verbraucht.add(k)
            k -= 1
        text = "".join(t["text"] for t in teil).replace("\u2212", "-")
        if spalte in zuordnung:
            mehrfach.append((spalte, text))
        else:
            zuordnung[spalte] = text
            stellen[spalte] = teil
        erster_start = teil[0]["x0"] if erster_start is None else min(erster_start, teil[0]["x0"])
        j = k
    reste = []
    if erster_start is not None:
        reste = [c for i, c in enumerate(zeichen) if i not in verbraucht and c["x0"] >= erster_start - 0.5]
    return zuordnung, mehrfach, reste, erster_start, stellen


def _kopf(kopfzeilen: list, profil: dict) -> dict:
    """Ebene, Nummer und Name aus den Zeilen vor der ersten Datenzeile (erste Regel gewinnt)."""
    regeln = [(re.compile(r["muster"]), r) for r in profil["quelle"].get("kopf", [])]
    ergebnis = {"ebene": profil.get("ebene", "gesamt"), "nr": "", "name": ""}
    gefunden = False
    namen_re = profil["quelle"].get("namen_muster")
    namen_re = re.compile(namen_re) if namen_re else None
    for zeile in kopfzeilen:
        text = _zeilentext(zeile).strip()
        if not gefunden:
            for muster, r in regeln:
                m = muster.search(text)
                if m:
                    ergebnis["ebene"] = r["ebene"]
                    gruppen = m.groupdict()
                    if gruppen.get("nr"):
                        ergebnis["nr"] = gruppen["nr"]
                    if gruppen.get("name"):
                        ergebnis["name"] = gruppen["name"].strip()
                    gefunden = True
                    break
        if namen_re and not ergebnis["name"]:
            m = namen_re.search(text)
            if m and m.groupdict().get("name"):
                ergebnis["name"] = m.group("name").strip()
    ergebnis["gefunden"] = gefunden or not regeln
    return ergebnis


def _kanten_aus_kopf(kopfzeilen: list, kanten_zeilen: list, spalten: list) -> list:
    """Spaltenkanten mithilfe der Jahreszeile im Tabellenkopf.

    Die Zahlen einer Spalte enden rechts vom Beginn ihrer Jahreszahl und vor dem Beginn der
    nächsten. Kanten kommen aus Zahlen ungleich null; Spalten ohne solche Zahlen bekommen den
    mittleren Abstand zur Jahreszahl (verschobene Nullen zählen dabei nicht).
    """
    jahre = [str(s["jahr"]) for s in spalten]
    kopf = None
    for zeile in kopfzeilen:
        tokens = _zahl_token(zeile)
        if [t[0] for t in tokens] == jahre:
            kopf = tokens
    if kopf is None:
        return []
    werte = []
    for zeile, hat_label in kanten_zeilen:
        for text, _x0, x1 in _zahl_token(zeile)[1 if hat_label else 0:]:
            try:
                werte.append((x1, lies_betrag(text), text))
            except ValueError:
                continue
    kanten = []
    for i, (_t, start, _x1) in enumerate(kopf):
        ende = kopf[i + 1][1] if i + 1 < len(kopf) else float("inf")
        fenster = [w for w in werte if start <= w[0] < ende]
        kandidaten = [w[0] for w in fenster if w[1] != 0]
        if not kandidaten and i == 0:
            kandidaten = [w[0] for w in fenster if "," in w[2]]
        kanten.append(max(kandidaten, key=lambda x: sum(abs(x - y) <= CLUSTER_TOL for y in kandidaten))
                      if kandidaten else None)
    abstaende = sorted(k - kopf[i][2] for i, k in enumerate(kanten) if k is not None and i > 0)
    if abstaende:
        mitte = abstaende[len(abstaende) // 2]
        return [k if k is not None else kopf[i][2] + mitte for i, k in enumerate(kanten)]
    if kanten[0] is None or len(kopf) < 3:
        return []
    # Nur die erste Spalte hat Beträge: gleich breite Spalten, Abstand wie zwischen den Jahreszahlen.
    schritte = sorted(b[2] - a[2] for a, b in zip(kopf, kopf[1:]))
    schritt = schritte[len(schritte) // 2]
    return [k if k is not None else kanten[0] + i * schritt for i, k in enumerate(kanten)]


NACHSATZ_RE = re.compile(r"^(Seite|Haushaltsplan|nachrichtlich|Nachrichtlich|\.\.\.|…|\d+$)")


def _gedruckter_name(zeilen: list, idx: int, datenindizes: set, code: str, grenze: float) -> str:
    """Bezeichnung einer Datenzeile samt umbrochener Folgezeilen links der Zahlenspalten."""
    links = [c for c in zeilen[idx] if c["x0"] < grenze - 0.5]
    text = re.sub(r"^\s*0?" + code + r"\b", "", _zeilentext(links)).strip()
    text = re.sub(r"^(\+/-|[-+=])\s*", "", text)
    oben = zeilen[idx][0]["top"]
    start = zeilen[idx][0]["x0"]
    for j in range(idx + 1, len(zeilen)):
        folge = zeilen[j]
        zusatz = _zeilentext(folge).strip()
        if (j in datenindizes or folge[0]["top"] - oben > 14 or folge[0]["x0"] < start + 5
                or folge[-1]["x1"] > grenze or NACHSATZ_RE.match(zusatz)):
            break
        oben = folge[0]["top"]
        text = text[:-1] + zusatz if text.endswith("-") and zusatz[:1].islower() else f"{text} {zusatz}"
    return text.strip()


def _vergleichsform(name: str) -> str:
    """Bezeichnung ohne Zeilenverweise in Klammern, Satzzeichen und Groß-/Kleinschreibung."""
    ohne = re.sub(r"\([^()]*\d[^()]*\)\s*-?\s*$", "", name)
    return re.sub(r"[\W_]+", "", ohne).lower()


def _rahmen(seite, chars: list) -> tuple:
    b, h = float(seite.width), float(seite.height)
    anteil = (min(c["x0"] for c in chars) / b, min(c["top"] for c in chars) / h,
              max(c["x1"] for c in chars) / b, max(c["bottom"] for c in chars) / h)
    return tuple(round(min(1.0, max(0.0, v)), 4) for v in anteil)


VERSATZ_TOL = 4.5  # so weit darf eine Summenzeile von ihren Beträgen versetzt gedruckt sein


def _nur_zahlen(zeile: list) -> bool:
    return all(c["text"] in NUMSET for c in zeile) and len(_zahl_token(zeile)) >= 2


def _verbinde_versetzte_summen(zeilen: list, summen_re: re.Pattern) -> list:
    """Fügt eine Summenzeile ohne Werte mit der direkt darüber oder darunter versetzt
    gedruckten reinen Zahlenzeile zusammen."""
    ergebnis = list(zeilen)
    for i, zeile in enumerate(ergebnis):
        if zeile is None or not summen_re.match(_zeilentext(zeile)) or _zahl_token(zeile):
            continue
        for j in (i - 1, i + 1):
            if 0 <= j < len(ergebnis) and ergebnis[j] and _nur_zahlen(ergebnis[j]) \
                    and abs(ergebnis[j][0]["top"] - zeile[0]["top"]) <= VERSATZ_TOL:
                ergebnis[i] = sorted([*zeile, *ergebnis[j]], key=lambda c: c["x0"])
                ergebnis[j] = None
                break
    return [z for z in ergebnis if z is not None]


PSP_RE = re.compile(r"^\s*PSP-Element\s+(?P<psp>\S+)")


def _psp_name(zeilen: list, idx: int, treffer, belegt: set) -> str:
    """Name eines PSP-Elements: in derselben Zeile hinter der Nummer, sonst in der Zeile darüber."""
    text = _zeilentext(zeilen[idx]).strip()
    rest = text[text.index(treffer.group("psp")) + len(treffer.group("psp")):].strip()
    rest = re.sub(r"\s*B-\d+$", "", rest)  # abgeschnittener Verantwortlicher am Zeilenende
    if rest or not PSP_RE.match(text):
        return rest
    if idx == 0 or (idx - 1) in belegt:
        return ""
    davor = _zeilentext(zeilen[idx - 1]).strip()
    if re.match(r"(EUR\b|Kostenart\b|Vorl\.|\d{4}\b|Ergebnisplan\b|Bezirk\b)", davor):
        return ""
    return davor


def _trage_psp_namen_ein(zeilen: list, bericht: list) -> None:
    """Hängt den Namen des PSP-Elements an den Bereichsnamen an (Produkt – Vorhaben)."""
    namen = {}
    for b in sorted(bericht, key=lambda b: b["seite"]):
        for nr, name in b.pop("psp_namen", {}).items():
            if name:
                namen.setdefault(nr, name)
    for z in zeilen:
        name = namen.get(z.produkt_nr.rsplit("/", 1)[-1] if z.ebene == "bezirk" else z.produkt_nr)
        if name and name != z.produkt_name:
            z.produkt_name = f"{z.produkt_name} – {name}"

CARRY = "\x00vorherige-seite"  # Block wird nach dem Zusammenführen der Seiten aufgelöst


JAHR_RE = re.compile(r"(19|20)\d\d")
# Beträge in Tausend oder Millionen: Die Profile rechnen in Euro.
_EURO = r"(?:€|EUR(?:OS?)?)"
_TRENNER = r"[\s.\-\u00ad]{0,2}"  # „T €“, „T. €“, „T-€“; in PDFs ist der Strich oft ein weiches Trennzeichen
_TAUSEND = r"1[.\s'’]?000(?:,00)?"
_EINHEIT = (rf"[TkM]{_TRENNER}{_EURO}|TDE|Tsd\.?|in\s+Tausend(?:en)?|Tausend{_TRENNER}{_EURO}"
            rf"|(?:in|x|×)\s*(?:{_EURO}\s*)?{_TAUSEND}(?![.,]?\d)|{_TAUSEND}\s?{_EURO}|{_EURO}\s*\(000\)"
            rf"|Mill\.?\s*{_EURO}|Mio\.?|Mrd\.?|Million(?:en)?|Milliarden?")
EINHEIT_RE = re.compile(rf"(?<![A-Za-zÄÖÜäöüß\d.,])({_EINHEIT})(?![A-Za-zÄÖÜäöüß\d])", re.IGNORECASE)
# Unter der Tabelle stehen auch Sätze mit Beträgen („kostet 2 Mio. €“). Dort zählt nur eine Angabe zur Einheit.
EINHEIT_FUSS_RE = re.compile(
    r"(?:^|\b(?:Angaben?|Beträge|Werte|Zahlen|alles)\b[^.]*?\s(?:(?<!\d\s)|(?<=20\d\d\s))|\bAnsatz\b[^.]*?\s(?=in\s))\W*(?:in\s+)?"
    rf"({_EINHEIT})(?:{_TRENNER}{_EURO})?\W*$", re.IGNORECASE)


def _jahreszeile(zeile: list, mindestens: int) -> Optional[list]:
    """Die Jahre einer Zeile im Tabellenkopf; None, wenn dort auch andere Zahlen stehen."""
    jahre = []
    for wort in _zeilentext(zeile).split():
        if JAHR_RE.fullmatch(wort):
            jahre.append(int(wort))
        elif any(c.isdigit() for c in wort):
            return None
    return jahre if len(jahre) >= mindestens else None


def _ohne_betraege(zeile: list, label_re: re.Pattern, zeilen_profil: dict, kostenart: bool) -> Optional[str]:
    """Nummer einer Zeile, die wie eine Datenzeile beginnt, aber keinen lesbaren Betrag hat."""
    text = _zeilentext(zeile)
    m = label_re.match(text + " ")
    if not m:
        return None
    rest = re.sub(r"^\s*(\+/-|[-+=])\s*", "", text[m.end():].strip())
    if kostenart:
        return m.group("code") if any(c.isalpha() for c in rest) else None
    code = str(int(m.group("code")))
    if code not in zeilen_profil:
        return None
    anfang = _vergleichsform(zeilen_profil[code]["name"])[:8]
    return code if _vergleichsform(rest).startswith(anfang) else None


def lies_seite(seite, profil: dict, seitenzahl: int, datei: str, abschnitt: int = -1) -> tuple:
    """Liest eine Seite. Gibt (zeilen, lesefehler, seitenbericht) zurück.

    Mit ``zeilentyp: kostenart`` gehört jede Zeile zum zuletzt genannten
    PSP-Element der Seite; Summenzeilen (Ertrag, Aufwand, Ergebnis) dürfen ohne Werte
    stehen und bedeuten dann 0.
    """
    q = profil["quelle"]
    spalten = profil["spalten"]
    zeilentyp = q.get("zeilentyp", "zeilennummer")
    label_re = ZEILE_RE if zeilentyp == "zeilennummer" else KOSTENART_RE
    summen_re = re.compile(q["summen_muster"]) if q.get("summen_muster") else None
    summen_namen = q.get("summen", {})
    leer_ist_null = bool(q.get("leer_ist_null", False))
    ausschluss_re = re.compile(q["ausschluss_muster"]) if q.get("ausschluss_muster") else None

    zeilen = _zeilen_aus_zeichen(seite.chars)
    if summen_re is not None:
        zeilen = _verbinde_versetzte_summen(zeilen, summen_re)
    gruppen_re = re.compile(q["gruppen_muster"]) if q.get("gruppen_muster") else None
    daten = []  # (zeile, match, art): art ist "daten", "summe" oder "psp"
    datenindizes = {}  # id(zeile) -> Zeilenindex
    erste = None
    for idx, zeile in enumerate(zeilen):
        datenindizes[id(zeile)] = idx
        text = _zeilentext(zeile)
        if ausschluss_re is not None and ausschluss_re.search(text):
            continue  # z. B. Punktfüllungen im Inhaltsverzeichnis: keine Tabellenzeile
        if zeilentyp == "kostenart":
            psp = PSP_RE.match(text)
            # Zwischenüberschriften stehen links; der gleiche Text im Seitenkopf steht weiter rechts.
            if psp is None and gruppen_re is not None and zeile[0]["x0"] < float(seite.width) * 0.2:
                psp = gruppen_re.match(text)
            if psp:
                daten.append((zeile, psp, "psp"))
                erste = idx if erste is None else erste
                continue
        if summen_re is not None:
            sm = summen_re.match(text)
            if sm:
                daten.append((zeile, sm, "summe"))
                erste = idx if erste is None else erste
                continue
        m = _ist_datenzeile(zeile, label_re)
        if m:
            daten.append((zeile, m, "daten"))
            if erste is None:
                erste = idx
    mindestens = max(1, min(3, len(spalten)))
    benutzt = {datenindizes[id(d[0])] for d in daten}
    jahreszeilen = [(i, j) for i, z in enumerate(zeilen)
                    if i not in benutzt and (j := _jahreszeile(z, mindestens)) is not None]
    unlesbar = []  # (Zeilenindex, Nummer): Datenzeilen ohne einen einzigen lesbaren Betrag
    if jahreszeilen:
        kostenart = zeilentyp == "kostenart"
        gelesen = {str(int(m.group("code"))) for _z, m, art in daten if art == "daten" and not kostenart}
        bekannt = dict(profil["zeilen"])
        for i, variante in enumerate(profil.get("tabellen", [])):
            if any(re.search(variante["muster"], _zeilentext(z).strip()) for z in zeilen[:jahreszeilen[0][0] + 1]):
                bekannt.update(variante.get("zeilen", {}))
                break
        for idx in range(jahreszeilen[0][0] + 1, len(zeilen)):
            if idx in benutzt or (ausschluss_re is not None and ausschluss_re.search(_zeilentext(zeilen[idx]))):
                continue
            code = _ohne_betraege(zeilen[idx], label_re, bekannt, kostenart)
            if code is not None and code not in gelesen:
                unlesbar.append((idx, code))
    ohne_wert = [
        lesefehler(datei, seitenzahl, f"Zeile {code}", None,
                   "Zeile ohne lesbare Beträge, bitte auf der Seite ansehen: " + _zeilentext(zeilen[idx]).strip())
        for idx, code in unlesbar
    ]
    if not any(art == "daten" or art == "summe" for _z, _m, art in daten):
        return [], ohne_wert, {"seite": seitenzahl, "datenzeilen": 0}

    produkt = _kopf(zeilen[:erste], profil)
    if not produkt.pop("gefunden"):
        kopftext = " | ".join(_zeilentext(z).strip() for z in zeilen[:min(erste, 4)])
        meldung = f"Keine Kopfregel passt, Zeilen dieser Seite nicht übernommen. Kopf: {kopftext}"
        fehlt = Abweichung("zuordnung_fehlt", datei, seitenzahl, "Seite", None, "", None, None, meldung)
        return [], [fehlt], {"seite": seitenzahl, "datenzeilen": 0}
    erwartet = [sp["jahr"] for sp in spalten]
    widerspruch = None
    einheit = next((m.group(1) for z in zeilen[:erste] if (m := EINHEIT_RE.search(_zeilentext(z)))), None)
    ort = "Seitenkopf"
    if not einheit:
        ort = "Seitenfuß"
        einheit = next((m.group(1) for z in zeilen[max(benutzt) + 1:]
                        if (m := EINHEIT_FUSS_RE.search(_zeilentext(z).strip()))), None)
    falsch = next((j for _i, j in jahreszeilen if j != erwartet), None)
    if einheit:
        widerspruch = (f"Der {ort} nennt „{einheit.strip()}“, das Profil rechnet in Euro: Seite nicht "
                       "übernommen, die Einheit im Plan prüfen")
    elif falsch:
        widerspruch = (f"Die Jahre im Tabellenkopf ({', '.join(map(str, falsch))}) passen nicht zum Profil "
                       f"({', '.join(map(str, erwartet))}): Seite nicht übernommen, 'spalten' und 'planjahr' "
                       "im Profil anpassen")
    elif not jahreszeilen:
        widerspruch = ("Keine Jahreszeile im Tabellenkopf gefunden, die Jahre sind nicht prüfbar: Seite "
                       "nicht übernommen, bitte die Seite ansehen")
    if widerspruch:
        fehlt = Abweichung("zuordnung_fehlt", datei, seitenzahl, "Seite", None, "", None, None, widerspruch)
        return [], [fehlt], {"seite": seitenzahl, "datenzeilen": 0, "kopf_widerspruch": widerspruch}
    nummer = -1
    for i, variante in enumerate(profil.get("tabellen", [])):
        if any(re.search(variante["muster"], _zeilentext(z).strip()) for z in zeilen[:erste]):
            nummer = i
            break
    profil_tabelle = tabellen_profil(profil, nummer)
    if abschnitt >= 0:
        a = q["abschnitte"][abschnitt]
        if produkt["ebene"] in a["ebenen"]:
            if produkt["ebene"] == "gesamt":
                produkt = {"ebene": "sonderhaushalt", "nr": a["kuerzel"], "name": a["name"]}
            else:
                produkt = {"ebene": "sonderhaushalt", "nr": f"{a['kuerzel']}/{produkt['nr']}",
                           "name": f"{a['name']}: {produkt['name']}"}
    psp_ebene = bool(q.get("psp_ebene"))
    kanten_zeilen = [(zeile, art == "daten") for zeile, _m, art in daten if art in ("daten", "summe")]
    kanten = _kanten(kanten_zeilen)
    if len(kanten) != len(spalten):
        kanten = _kanten(kanten_zeilen, ohne_null=False)
    if len(kanten) != len(spalten):
        kanten = _kanten_aus_kopf(zeilen[:erste], kanten_zeilen, spalten)
    if len(kanten) != len(spalten):
        kanten = _kanten(kanten_zeilen, ohne_null=False)
        meldung = f"{len(kanten)} Zahlenspalten auf der Seite gefunden, das Profil erwartet {len(spalten)}"
        return [], [lesefehler(datei, seitenzahl, "Seite", None, meldung)], {"seite": seitenzahl, "datenzeilen": 0}

    ausgabe, fehler = [], list(ohne_wert)
    luecken = []
    if zeilentyp == "zeilennummer":
        nummern = {int(m.group("code")) for _z, m, art in daten if art == "daten"}
        nummern |= {int(code) for _i, code in unlesbar}
        if nummern:
            luecken = sorted(set(range(min(nummern), max(nummern) + 1)) - nummern)
    zaehler = 0
    psp = None
    psp_namen = {}
    belegt = {datenindizes[id(d[0])] for d in daten}
    if zeilentyp == "kostenart":
        # Beträge ohne Bezeichnung dürfen nicht still wegfallen.
        for zeile in zeilen[erste:]:
            zahlen = [t for t in _zahl_token(zeile) if "." in t[0] or "," in t[0]]
            if len(zahlen) >= 2 and _nur_zahlen(zeile):
                fehler.append(lesefehler(datei, seitenzahl, "Zahlenzeile", None,
                                         "Zahlen ohne Bezeichnung: " + _zeilentext(zeile)))
    for zeile, m, art in daten:
        if art == "psp":
            psp = m.group("psp")
            name = _psp_name(zeilen, datenindizes[id(zeile)], m, belegt)
            psp_namen[psp] = psp_namen.get(psp) or name
            continue
        if art == "summe" and any(c.isalpha() for c in _zeilentext(zeile)[m.end():]):
            # Text statt Betrag: nicht als leere Summenzeile (= 0) lesen.
            fehler.append(lesefehler(datei, seitenzahl, f"Zeile {m.group('label')}", None,
                                     "Summenzeile nicht lesbar: " + _zeilentext(zeile)))
            continue
        if art == "summe":
            code = summen_namen[m.group("label")]
            konto_name = m.group("label")
            kategorie_vorgabe = {"summe_ertrag": "ertrag", "summe_aufwand": "aufwand"}.get(code, "ergebnis")
            stelle_code = m.group("label")
        elif zeilentyp == "zeilennummer":
            code = str(int(m.group("code")))
            konto_name = ""
            kategorie_vorgabe = None
            stelle_code = code
        else:
            code = m.group("code")
            konto_name = ""
            kategorie_vorgabe = None
            stelle_code = code
        stelle = f"{psp} Zeile {stelle_code}" if psp else f"Zeile {stelle_code}"
        if zeilentyp != "kostenart":
            block = f"seite{seitenzahl}"
        elif art == "daten":
            block = psp or CARRY
        else:
            # Summenzeile: gehört zum PSP-Element der Seite, sonst (Fortsetzungsseite) zum letzten davor
            block = psp or CARRY
        zuordnung, mehrfach, reste, erster_start, stellen = _spalten_zahlen(zeile, kanten)
        if reste and not mehrfach:
            # Nullen ohne eigene Kante füllen die freien Spalten in Reihenfolge, wenn die Anzahl passt.
            freie = [i for i in range(len(spalten)) if i not in zuordnung]
            if len(reste) == len(freie) and all(c["text"] == "0" for c in reste):
                for i, c in zip(freie, reste):
                    zuordnung[i] = "0"
                    stellen[i] = [c]
                reste = []
        if zeilentyp == "kostenart" and art == "daten":
            namen_teil = [c for c in zeile if erster_start is None or c["x0"] < erster_start - 0.5]
            konto_name = _zeilentext(namen_teil).replace(code, "", 1).strip()
        if mehrfach:
            for spalte, text in mehrfach:
                fehler.append(lesefehler(datei, seitenzahl, stelle, spalten[spalte]["jahr"],
                                         f"zwei Zahlen in einer Spalte, zweiter Wert {text!r}"))
            continue
        if reste:
            fehler.append(lesefehler(datei, seitenzahl, stelle, None,
                                     "Zahl ohne Spalte: " + " ".join(c["text"] for c in reste)))
            continue
        werte = []
        ok = True
        for i, sp in enumerate(spalten):
            text = zuordnung.get(i)
            if text is None:
                if leer_ist_null or art == "summe":
                    werte.append((sp["jahr"], sp["art"], lies_betrag("0")))
                else:
                    fehler.append(lesefehler(datei, seitenzahl, stelle, sp["jahr"], "Wert fehlt in dieser Spalte"))
                    ok = False
                continue
            try:
                werte.append((sp["jahr"], sp["art"], lies_betrag(text)))
            except ValueError:
                fehler.append(lesefehler(datei, seitenzahl, stelle, sp["jahr"], f"Betrag nicht lesbar: {text!r}"))
                ok = False
        if not ok:
            continue
        eigen = produkt
        if psp_ebene:
            element = psp or CARRY
            if produkt["ebene"] == "bezirk":
                eigen = {**produkt, "nr": f"{produkt['name']}/{element}"}
            else:
                eigen = {**produkt, "ebene": "psp_element", "nr": element}
        try:
            neu = (
                baue_zeile(
                    profil_tabelle,
                    datei=datei,
                    seite=seitenzahl,
                    stelle=stelle,
                    block=block,
                    produkt=eigen,
                    code=code,
                    konto_name_quelle=konto_name,
                    werte=werte,
                    kategorie_vorgabe=kategorie_vorgabe,
                )
            )
            gedruckt = ""
            if zeilentyp == "zeilennummer" and erster_start is not None:
                gedruckt = _gedruckter_name(zeilen, datenindizes[id(zeile)],
                                            {datenindizes[id(d[0])] for d in daten}, code, erster_start)
                if _vergleichsform(gedruckt) == _vergleichsform(neu[0].konto_name):
                    gedruckt = ""
            for i, z in enumerate(neu):
                z.tabelle = nummer
                z.konto_name_gedruckt = gedruckt
                if i in stellen:
                    z.fundstelle = _rahmen(seite, stellen[i])
                else:
                    hoehe = _rahmen(seite, zeile)
                    z.fundstelle = (round((kanten[i] - 30) / float(seite.width), 4), hoehe[1],
                                    round(kanten[i] / float(seite.width), 4), hoehe[3])
            ausgabe.extend(neu)
            zaehler += 1
        except ValueError as exc:
            fehler.append(lesefehler(datei, seitenzahl, stelle, None, str(exc)))
    return ausgabe, fehler, {"seite": seitenzahl, "datenzeilen": zaehler, "psp_ende": psp, "psp_namen": psp_namen,
                             "luecken": luecken}


def _nur_bild(page, text: str) -> bool:
    """Seite, deren Inhalt das Programm nicht lesen kann: gescannt oder nur gezeichnet.

    Leere Seiten zählen nicht. Steht nur wenig Text darauf (z. B. eine Seitenzahl), zählt die Seite,
    wenn ein Bild mindestens die halbe Fläche bedeckt.
    """
    wenig = len(text.strip())
    if wenig >= 40:
        return False
    if wenig == 0:
        return any(o.type != pdfium_c.FPDF_PAGEOBJ_TEXT for o in page.get_objects())
    breite, hoehe = page.get_size()
    for bild in page.get_objects(filter=(pdfium_c.FPDF_PAGEOBJ_IMAGE,)):
        links, unten, rechts, oben = bild.get_bounds() if hasattr(bild, "get_bounds") else bild.get_pos()
        if (rechts - links) * (oben - unten) >= 0.5 * breite * hoehe:
            return True
    return False


def seiten_text(nummern: list, hoechstens: int = 20) -> str:
    """Seitenzahlen für eine Meldung, Folgen zusammengefasst: 3, 7-9."""
    folgen = []
    for n in sorted(nummern):
        if folgen and n == folgen[-1][1] + 1:
            folgen[-1][1] = n
        else:
            folgen.append([n, n])
    teile = [str(a) if a == b else f"{a}-{b}" for a, b in folgen]
    return ", ".join(teile[:hoechstens]) + (" und weitere" if len(teile) > hoechstens else "")


def _vorfilter(pfad: str, muster: list, seiten: Optional[tuple], abschnitte: list = ()) -> tuple:
    """Schnelle Vorauswahl mit pypdfium2.

    Gibt (Treffer, Zuordnung Seite -> Abschnitt, Seiten ohne Textebene) zurück. Treffer sind die Seitennummern
    (1-basiert), deren Text ein Suchmuster enthält. Ein Abschnitt beginnt auf der Seite, die sein
    Muster trifft, und gilt bis zum nächsten; dafür wird immer ab Seite 1 gelesen.
    """
    regeln = [re.compile(m) for m in muster]
    starts = [re.compile(a["muster"]) for a in abschnitte]
    treffer, abschnitt_je_seite, ohne_text = [], {}, []
    doc = pypdfium2.PdfDocument(pfad)
    try:
        gesamt = len(doc)
        von, bis = (1, gesamt) if seiten is None else (max(1, seiten[0]), min(gesamt, seiten[1]))
        aktuell = -1
        for nr in range(1 if starts else von, bis + 1):
            page = doc[nr - 1]
            tp = page.get_textpage()
            text = tp.get_text_range()
            tp.close()
            if nr >= von and _nur_bild(page, text):
                ohne_text.append(nr)
            page.close()
            aktuell = next((i for i, r in enumerate(starts) if r.search(text)), aktuell)
            if nr >= von and any(r.search(text) for r in regeln):
                treffer.append(nr)
                abschnitt_je_seite[nr] = aktuell
    finally:
        doc.close()
    return treffer, abschnitt_je_seite, ohne_text


def _arbeite_stapel(args) -> tuple:
    """Verarbeitet einen Stapel Seiten; läuft auch in einem Unterprozess."""
    pfad, profil, seitenliste = args
    datei = Path(pfad).name
    zeilen, fehler, bericht = [], [], []
    with pdfplumber.open(pfad) as pdf:
        for nr, abschnitt in seitenliste:
            z, f, b = lies_seite(pdf.pages[nr - 1], profil, nr, datei, abschnitt)
            zeilen.extend(z)
            fehler.extend(f)
            bericht.append(b)
            pdf.pages[nr - 1].close()
    return zeilen, fehler, bericht


def _verbinde_folgeseiten(zeilen: list) -> None:
    """Führt Folgeseiten derselben Tabelle zu einem Block zusammen.

    Folgeseite heißt: unmittelbar nächste Seite, gleiche Zuordnung und Tabellenart, und die
    Zeilennummern laufen weiter.
    """
    je_seite = defaultdict(list)
    for z in zeilen:
        je_seite[z.quelle_seite].append(z)
    vorher = None  # (Seite, Kennung, höchste Zeilennummer, Block)
    for seite in sorted(je_seite):
        liste = je_seite[seite]
        z = liste[0]
        kennung = (z.tabelle, z.ebene, z.produkt_nr, z.produkt_name)
        codes = [int(x.code) for x in liste if x.code.isdigit()]
        if not codes:
            vorher = None
            continue
        block = z.block
        if vorher and seite == vorher[0] + 1 and kennung == vorher[1] and min(codes) > vorher[2]:
            block = vorher[3]
            for x in liste:
                x.block = block
        vorher = (seite, kennung, max(codes), block)


def _entferne_wiederholte_seiten(zeilen: list) -> list:
    """Lässt eine Seite weg, die die Seite davor vollständig wiederholt (gleicher Bereich,
    gleiche Zeilen, gleiche Beträge), und gibt dazu Hinweise zurück."""
    je_seite = defaultdict(list)
    for z in zeilen:
        je_seite[z.quelle_seite].append(z)
    inhalt = {
        seite: [(z.tabelle, z.ebene, z.produkt_nr, z.produkt_name, z.code, z.haushaltsjahr, z.betrag_gedruckt)
                for z in liste]
        for seite, liste in je_seite.items()
    }
    doppelt = [s for s in sorted(inhalt) if inhalt.get(s - 1) == inhalt[s]]
    zeilen[:] = [z for z in zeilen if z.quelle_seite not in doppelt]
    return [f"Seite {s} wiederholt Seite {s - 1} unverändert und wurde nicht doppelt übernommen" for s in doppelt]


def _loese_psp_auf(zeilen: list, bericht: list) -> list:
    """Zeilen ohne PSP-Element auf der Seite gehören zum PSP-Element der letzten Seite davor.

    Gibt die Fehler für Zeilen zurück, zu denen es kein PSP-Element gibt.
    """
    nach_seite = defaultdict(list)
    for z in zeilen:
        nach_seite[z.quelle_seite].append(z)
    carry = None
    fehler = []
    for b in sorted(bericht, key=lambda b: b["seite"]):
        nr = b["seite"]
        for z in nach_seite.get(nr, []):
            if z.block == CARRY:
                z.block = carry or f"seite{nr}"
            if CARRY in z.produkt_nr:
                if carry:
                    z.produkt_nr = z.produkt_nr.replace(CARRY, carry)
                elif not any(f.quelle_seite == nr for f in fehler):
                    fehler.append(Abweichung("zuordnung_fehlt", z.quelle_datei, nr, "Seite", None, "",
                                             None, None, "Kein PSP-Element zu diesen Zeilen gefunden"))
        if b.get("psp_ende"):
            carry = b["psp_ende"]
    zeilen[:] = [z for z in zeilen if CARRY not in z.produkt_nr]
    return fehler


def lies_pdf(pfad: Path, profil: dict, seiten: Optional[tuple] = None, prozesse: int = 1) -> tuple:
    """Liest alle Seiten, die ein Suchmuster treffen. Gibt (zeilen, lesefehler, info) zurück."""
    q = profil["quelle"]
    pfad = str(pfad)
    treffer, abschnitte, ohne_text = _vorfilter(pfad, q["muster"], seiten, q.get("abschnitte", []))
    info = {"seiten_gefunden": bool(treffer), "bericht_seiten": [], "hinweise": [], "ohne_text": ohne_text,
            "kopf_widersprueche": []}
    if ohne_text:
        info["hinweise"].append(
            f"{len(ohne_text)} Seite(n) ohne lesbaren Text (gescannt?), dort wurde nichts gelesen: "
            f"Seite {seiten_text(ohne_text)}. Bitte im PDF ansehen.")
    if not treffer:
        return [], [], info

    prozesse = max(1, min(prozesse, os.cpu_count() or 1, len(treffer)))
    stuecke = max(1, -(-len(treffer) // (prozesse * 4)))
    aufgaben = [(nr, abschnitte[nr]) for nr in treffer]
    teile = [aufgaben[i:i + stuecke] for i in range(0, len(aufgaben), stuecke)]
    auftraege = [(pfad, profil, t) for t in teile]
    if prozesse == 1:
        ergebnisse = [_arbeite_stapel(a) for a in auftraege]
    else:
        with ProcessPoolExecutor(max_workers=prozesse) as pool:
            ergebnisse = list(pool.map(_arbeite_stapel, auftraege))

    zeilen, fehler, bericht = [], [], []
    for z, f, b in ergebnisse:
        zeilen.extend(z)
        fehler.extend(f)
        bericht.extend(b)
    fehler.extend(_loese_psp_auf(zeilen, bericht))
    _trage_psp_namen_ein(zeilen, bericht)
    info["kopf_widersprueche"] = [b.pop("kopf_widerspruch") for b in sorted(bericht, key=lambda b: b["seite"])
                                  if "kopf_widerspruch" in b]
    mit_luecke = [b["seite"] for b in bericht if b.pop("luecken", None)]
    if mit_luecke:
        info["hinweise"].append(
            f"Auf {len(mit_luecke)} Seite(n) fehlen Nummern in der Zeilenfolge (im Plan weggelassen oder "
            f"nicht erkannt): Seite {seiten_text(mit_luecke)}.")
    if q.get("zeilentyp", "zeilennummer") == "zeilennummer":
        info["hinweise"] += _entferne_wiederholte_seiten(zeilen)
        _verbinde_folgeseiten(zeilen)
    zeilen.sort(key=lambda z: (z.quelle_seite or 0, z.haushaltsjahr, z.code))
    info["bericht_seiten"] = sorted(bericht, key=lambda b: b["seite"])
    info["seiten_gefunden"] = bool(bericht)
    return zeilen, fehler, info
