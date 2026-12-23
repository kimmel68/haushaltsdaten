"""XML-Quellen lesen. Externe Entitäten und Netzzugriff sind abgeschaltet."""

from pathlib import Path

from lxml import etree

from .aufbau import baue_zeile, lesefehler
from .modell import HaushaltsFehler
from .zahlen import lies_betrag


def _parser(kodierung: str) -> etree.XMLParser:
    return etree.XMLParser(
        encoding=kodierung,
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        huge_tree=True,
        remove_comments=True,
    )


def lies_xml(pfad: Path, profil: dict) -> tuple:
    """Liest eine XML-Quelle. Gibt (Zeilen, Lesefehler, Hinweise) zurück.

    Enthält ein Modul Unterzeilen (Präfixe aus ``quelle.unterzeilen_praefixe``, z. B. "davon"),
    dann zählt die Zeilennummer die Reihenfolge ohne Unterzeilen: ``ROW_NR`` ist dort keine
    Zeilennummer des Plans. Unterzeilen werden übersprungen und in den Hinweisen gezählt.
    """
    q = profil["quelle"]
    name = Path(pfad).name
    kodierung = q.get("kodierung", "utf-8")
    try:
        roh = Path(pfad).read_bytes()
        root = etree.fromstring(roh, _parser(kodierung))
    except etree.XMLSyntaxError as exc:
        raise HaushaltsFehler(f"{name}: XML ist nicht lesbar: {exc}") from exc

    hinweise = []
    waehrung = (root.findtext(q["waehrung_pfad"]) or "").strip() if q.get("waehrung_pfad") else ""
    if waehrung and waehrung.upper() not in ("EUR", "EURO", "€"):
        raise HaushaltsFehler(f"{name}: Die Datei nennt die Einheit {waehrung!r}, das Profil rechnet in Euro.")
    if q.get("jahre_felder"):
        erwartet = [sp["jahr"] for sp in profil["spalten"]]
        gefunden = [(root.findtext(f"{q['jahre_pfad']}/{feld}") or "").strip() for feld in q["jahre_felder"]]
        if gefunden != [str(j) for j in erwartet]:
            raise HaushaltsFehler(
                f"{name}: Die Jahre in der Datei ({', '.join(g or 'fehlt' for g in gefunden)}) passen nicht "
                f"zum Profil ({', '.join(map(str, erwartet))}); 'spalten' und 'planjahr' im Profil anpassen.")
    else:
        hinweise.append("Die Jahre wurden nicht gegen die Datei geprüft (Profil ohne quelle.jahre_felder).")

    module = root.findall(q["modul"])
    if not module:
        raise HaushaltsFehler(f"{name}: Keine Module unter dem Pfad {q['modul']!r} gefunden (Profil prüfen).")
    felder = list(q["felder"])
    spalten = profil["spalten"]
    if len(felder) != len(spalten):
        raise HaushaltsFehler(f"Profil {profil['name']}: quelle.felder und spalten haben verschiedene Länge")

    praefixe = tuple(q.get("unterzeilen_praefixe", []))
    zeilen = []
    fehler = []
    for nr_modul, modul in enumerate(module, start=1):
        ueberschriften = modul.findall(q["kopf"])
        if not ueberschriften:
            fehler.append(lesefehler(name, None, f"Modul {nr_modul}", None, "Keine Überschrift gefunden"))
            continue
        letzte = ueberschriften[-1]
        produkt = {
            "ebene": profil.get("ebene", "produkt"),
            "nr": (letzte.findtext(q["kopf_nr"]) or "").strip(),
            "name": (letzte.findtext(q["kopf_name"]) or "").strip(),
        }
        stelle = f"Modul {nr_modul}"
        block = f"modul{nr_modul}"
        positionen = modul.findall(q["position"])
        unterzeilen = [pos for pos in positionen if praefixe and (pos.findtext(q["name_feld"]) or "").strip().startswith(praefixe)]
        if unterzeilen:
            hinweise.append(f"{stelle} ({produkt['nr']}): {len(unterzeilen)} Unterzeilen übersprungen")
        hauptzeilen = [pos for pos in positionen if pos not in unterzeilen]
        for reihe, pos in enumerate(hauptzeilen, start=1):
            if unterzeilen:
                code = str(reihe)
            else:
                roh_code = (pos.findtext(q["zeile_feld"]) or "").strip()
                try:
                    code = str(int(roh_code))
                except ValueError:
                    fehler.append(lesefehler(name, None, stelle, None, f"Zeilennummer {roh_code!r} ist keine Zahl"))
                    continue
            konto_name = (pos.findtext(q["name_feld"]) or "").strip()
            werte = []
            ok = True
            for feld, sp in zip(felder, spalten):
                text = pos.findtext(feld)
                if text is None:
                    fehler.append(lesefehler(name, None, f"{stelle} Zeile {code}", sp["jahr"], f"Feld {feld} fehlt"))
                    ok = False
                    continue
                try:
                    wert = lies_betrag(text)
                except ValueError:
                    fehler.append(lesefehler(name, None, f"{stelle} Zeile {code}", sp["jahr"], f"Betrag nicht lesbar: {text!r}"))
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
                        stelle=f"{stelle}",
                        block=block,
                        produkt=produkt,
                        code=code,
                        konto_name_quelle=konto_name,
                        werte=werte,
                    )
                )
            except ValueError as exc:
                fehler.append(lesefehler(name, None, f"{stelle} Zeile {code}", None, str(exc)))
    return zeilen, fehler, hinweise
