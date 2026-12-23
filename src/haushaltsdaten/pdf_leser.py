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

from .aufbau import baue_zeile, lesefehler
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

    Gibt (zuordnung, mehrfach, reste, erster_start) zurück: zuordnung maps Spaltenindex auf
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
        erster_start = teil[0]["x0"] if erster_start is None else min(erster_start, teil[0]["x0"])
        j = k
    reste = []
    if erster_start is not None:
        reste = [c for i, c in enumerate(zeichen) if i not in verbraucht and c["x0"] >= erster_start - 0.5]
    return zuordnung, mehrfach, reste, erster_start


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
    return ergebnis


PSP_RE = re.compile(r"^\s*PSP-Element\s+(?P<psp>\S+)")
CARRY = "\x00vorherige-seite"  # Block wird nach dem Zusammenführen der Seiten aufgelöst


def lies_seite(seite, profil: dict, seitenzahl: int, datei: str) -> tuple:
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
    daten = []  # (zeile, match, art): art ist "daten", "summe" oder "psp"
    erste = None
    for idx, zeile in enumerate(zeilen):
        text = _zeilentext(zeile)
        if ausschluss_re is not None and ausschluss_re.search(text):
            continue  # z. B. Punktfüllungen im Inhaltsverzeichnis: keine Tabellenzeile
        if zeilentyp == "kostenart":
            psp = PSP_RE.match(text)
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
    if not any(art == "daten" or art == "summe" for _z, _m, art in daten):
        return [], [], {"seite": seitenzahl, "datenzeilen": 0}

    produkt = _kopf(zeilen[:erste], profil)
    kanten_zeilen = [(zeile, art == "daten") for zeile, _m, art in daten if art in ("daten", "summe")]
    kanten = _kanten(kanten_zeilen)
    if len(kanten) != len(spalten):
        kanten = _kanten(kanten_zeilen, ohne_null=False)
    if len(kanten) != len(spalten):
        meldung = f"{len(kanten)} Zahlenspalten auf der Seite gefunden, das Profil erwartet {len(spalten)}"
        return [], [lesefehler(datei, seitenzahl, "Seite", None, meldung)], {"seite": seitenzahl, "datenzeilen": 0}

    ausgabe, fehler = [], []
    zaehler = 0
    psp = None
    for zeile, m, art in daten:
        if art == "psp":
            psp = m.group("psp")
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
        zuordnung, mehrfach, reste, erster_start = _spalten_zahlen(zeile, kanten)
        if reste and not mehrfach:
            # Nullen ohne eigene Kante füllen die freien Spalten in Reihenfolge, wenn die Anzahl passt.
            freie = [i for i in range(len(spalten)) if i not in zuordnung]
            if len(reste) == len(freie) and all(c["text"] == "0" for c in reste):
                for i, _c in zip(freie, reste):
                    zuordnung[i] = "0"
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
        try:
            ausgabe.extend(
                baue_zeile(
                    profil,
                    datei=datei,
                    seite=seitenzahl,
                    stelle=stelle,
                    block=block,
                    produkt=produkt,
                    code=code,
                    konto_name_quelle=konto_name,
                    werte=werte,
                    kategorie_vorgabe=kategorie_vorgabe,
                )
            )
            zaehler += 1
        except ValueError as exc:
            fehler.append(lesefehler(datei, seitenzahl, stelle, None, str(exc)))
    return ausgabe, fehler, {"seite": seitenzahl, "datenzeilen": zaehler, "psp_ende": psp}


def _vorfilter(pfad: str, muster: list, seiten: Optional[tuple]) -> list:
    """Seitennummern (1-basiert), deren Text eines der Suchmuster enthält (pypdfium2, schnell)."""
    regeln = [re.compile(m) for m in muster]
    treffer = []
    doc = pypdfium2.PdfDocument(pfad)
    try:
        gesamt = len(doc)
        von, bis = (1, gesamt) if seiten is None else (max(1, seiten[0]), min(gesamt, seiten[1]))
        for nr in range(von, bis + 1):
            page = doc[nr - 1]
            tp = page.get_textpage()
            text = tp.get_text_range()
            tp.close()
            page.close()
            if any(r.search(text) for r in regeln):
                treffer.append(nr)
    finally:
        doc.close()
    return treffer


def _arbeite_stapel(args) -> tuple:
    """Verarbeitet einen Stapel Seiten; läuft auch in einem Unterprozess."""
    pfad, profil, seitenliste = args
    datei = Path(pfad).name
    zeilen, fehler, bericht = [], [], []
    with pdfplumber.open(pfad) as pdf:
        for nr in seitenliste:
            z, f, b = lies_seite(pdf.pages[nr - 1], profil, nr, datei)
            zeilen.extend(z)
            fehler.extend(f)
            bericht.append(b)
    return zeilen, fehler, bericht


def _loese_psp_auf(zeilen: list, bericht: list) -> None:
    """Zeilen ohne PSP-Element auf der Seite gehören zum PSP-Element der letzten Seite davor."""
    nach_seite = defaultdict(list)
    for z in zeilen:
        nach_seite[z.quelle_seite].append(z)
    carry = None
    for b in sorted(bericht, key=lambda b: b["seite"]):
        nr = b["seite"]
        for z in nach_seite.get(nr, []):
            if z.block == CARRY:
                z.block = carry or f"seite{nr}"
        if b.get("psp_ende"):
            carry = b["psp_ende"]


def lies_pdf(pfad: Path, profil: dict, seiten: Optional[tuple] = None, prozesse: int = 1) -> tuple:
    """Liest alle Seiten, die ein Suchmuster treffen. Gibt (zeilen, lesefehler, info) zurück."""
    q = profil["quelle"]
    pfad = str(pfad)
    treffer = _vorfilter(pfad, q["muster"], seiten)
    info = {"seiten_gefunden": bool(treffer), "bericht_seiten": []}
    if not treffer:
        return [], [], info

    prozesse = max(1, min(prozesse, os.cpu_count() or 1, len(treffer)))
    stuecke = max(1, -(-len(treffer) // (prozesse * 4)))
    teile = [treffer[i:i + stuecke] for i in range(0, len(treffer), stuecke)]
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
    _loese_psp_auf(zeilen, bericht)
    zeilen.sort(key=lambda z: (z.quelle_seite or 0, z.haushaltsjahr, z.code))
    info["bericht_seiten"] = sorted(bericht, key=lambda b: b["seite"])
    info["seiten_gefunden"] = bool(bericht)
    return zeilen, fehler, info
