"""CSV-Quellen lesen, gesteuert durch das Profil (Kodierung, Spalten, Dezimalzeichen)."""

import csv
import re
from pathlib import Path

from .aufbau import baue_zeile, lesefehler
from .modell import HaushaltsFehler
from .pdf_leser import EINHEIT_RE
from .zahlen import lies_betrag

KOSTENART_RE = re.compile(r"^\s*(\d{8})\s*-\s*(.*?)\s*$")
PSP_RE = re.compile(r"^\s*(?P<psp>\d-(?P<nr>\d{6})-\d{3}-\d)\s*(?:-\s*(?P<name>.*?))?\s*$")


def _zeilen_code(text: str) -> str:
    t = text.strip()
    if not re.fullmatch(r"\d{1,2}", t):
        raise ValueError(f"Zeilennummer {text!r} ist keine Zahl von 1 bis 99")
    return str(int(t))


def lies_csv(pfad: Path, profil: dict) -> tuple:
    """Liest eine CSV-Quelle. Gibt (Zeilen, Lesefehler) zurück."""
    q = profil["quelle"]
    kodierung = q.get("kodierung", "utf-8-sig")
    trennzeichen = q.get("trennzeichen", ";")
    kopfzeilen = int(q.get("kopfzeilen", 1))
    werte_spalten = list(q["werte_spalten"])
    spalten = profil["spalten"]
    if len(werte_spalten) != len(spalten):
        raise HaushaltsFehler(
            f"Profil {profil['name']}: quelle.werte_spalten und spalten haben verschiedene Länge"
        )
    name = Path(pfad).name
    modus = q.get("modus", "zeilennummer")

    try:
        with Path(pfad).open("r", encoding=kodierung, newline="") as f:
            zeilen_roh = list(csv.reader(f, delimiter=trennzeichen))
    except UnicodeDecodeError as exc:
        raise HaushaltsFehler(
            f"{name}: Kodierung {kodierung} passt nicht (Profil: quelle.kodierung). {exc}"
        ) from exc
    except csv.Error as exc:
        raise HaushaltsFehler(f"{name}: CSV ist beschädigt: {exc}") from exc

    if len(zeilen_roh) <= kopfzeilen:
        raise HaushaltsFehler(f"{name}: Keine Datenzeilen gefunden")

    for row in zeilen_roh[:kopfzeilen]:
        treffer = EINHEIT_RE.search(" ".join(row))
        if treffer:
            raise HaushaltsFehler(
                f"{name}: Der Kopf nennt {treffer.group(1).strip()!r}, das Profil rechnet in Euro.")

    kopf = zeilen_roh[int(q.get("jahreszeile", kopfzeilen)) - 1]
    for pos, sp in zip(werte_spalten, spalten):
        if pos >= len(kopf) or str(sp["jahr"]) not in kopf[pos]:
            raise HaushaltsFehler(
                f"{name}: Spalte {pos + 1} sollte das Jahr {sp['jahr']} enthalten, "
                f"gefunden: {kopf[pos] if pos < len(kopf) else '(fehlt)'!r}. Profil prüfen."
            )

    ebene_fix = profil.get("ebene", "gesamt")
    zeilen = []
    fehler = []
    for idx, row in enumerate(zeilen_roh[kopfzeilen:], start=kopfzeilen + 1):
        if not any(c.strip() for c in row):
            continue
        stelle = f"Zeile {idx}"
        if modus == "zeilennummer":
            zeile_spalte = int(q["zeile_spalte"])
            name_spalte = int(q.get("name_spalte", -1))
            try:
                code = _zeilen_code(row[zeile_spalte])
            except (ValueError, IndexError) as exc:
                fehler.append(lesefehler(name, None, stelle, None, f"Zeilennummer nicht lesbar: {exc}"))
                continue
            produkt = {"ebene": ebene_fix, "nr": str(q.get("produkt_nr", "")), "name": str(q.get("produkt_name", ""))}
            konto_name = row[name_spalte].strip() if name_spalte >= 0 and name_spalte < len(row) else ""
            block = "csv"
        else:
            # Die Werte stehen rechts; davor steht die Kostenart. Kommas in Namen bleiben so erhalten.
            n = len(werte_spalten)
            if len(row) < n + 2:
                fehler.append(lesefehler(name, None, stelle, None, "Zeile hat zu wenige Felder"))
                continue
            kopf_teile = row[:-n]
            kost_idx = next((i for i, t in enumerate(kopf_teile) if KOSTENART_RE.match(t)), None)
            if kost_idx is None:
                fehler.append(lesefehler(name, None, stelle, None, f"Kostenart nicht lesbar: {','.join(kopf_teile)!r}"))
                continue
            psp_text = ",".join(kopf_teile[:kost_idx])
            kost = KOSTENART_RE.match(kopf_teile[kost_idx])
            code, konto_name = kost.group(1), kost.group(2)
            if kost_idx + 1 < len(kopf_teile):
                konto_name = ",".join([konto_name, *kopf_teile[kost_idx + 1:]]).strip()
            psp = PSP_RE.match(psp_text) if psp_text else None
            if psp:
                produkt = {"ebene": "produkt", "nr": psp.group("nr"), "name": (psp.group("name") or "")}
                if q.get("psp_ebene"):
                    produkt.update(ebene="psp_element", nr=psp.group("psp"))
                stelle = f"PSP {psp.group('psp')} {stelle}"
            else:
                produkt = {"ebene": ebene_fix, "nr": "", "name": ""}
            block = psp_text
            werte_texte = row[-n:]

        werte = []
        ok = True
        if modus == "zeilennummer":
            werte_texte = [row[pos] if pos < len(row) else "" for pos in werte_spalten]
        for text, sp in zip(werte_texte, spalten):
            try:
                wert = lies_betrag(text)
            except ValueError:
                if text.strip() == "" and q.get("leer_ist_null"):
                    wert = lies_betrag("0")
                else:
                    fehler.append(lesefehler(name, None, stelle, sp["jahr"], f"Betrag nicht lesbar: {text!r}"))
                    ok = False
                    continue
            werte.append((sp["jahr"], sp["art"], wert))
        if not ok:
            continue
        try:
            zeilen.extend(
                baue_zeile(
                    profil,
                    datei=name,
                    seite=None,
                    stelle=stelle,
                    block=block,
                    produkt=produkt,
                    code=code,
                    konto_name_quelle=konto_name,
                    werte=werte,
                    konto_art_vorgabe=None,
                )
            )
        except ValueError as exc:
            fehler.append(lesefehler(name, None, stelle, None, str(exc)))
    return zeilen, fehler
