"""Summenregeln prüfen. Gerechnet wird mit ``betrag`` (vereinheitlicht).

Eine Regel gilt je Bereich und Block (Quelldatei und PSP-Element bzw. Zeilenblock), Haushaltsjahr
und Art. Der Bereich gehört dazu, weil dasselbe PSP-Element im selben Plan mehrfach stehen kann (beim Produkt und beim Bezirk).
Summanden ``art:<konto_art>`` nehmen alle Kostenarten dieser Art im Block auf, auch wenn
dieselbe Kostenart mehrfach vorkommt.
"""

from collections import defaultdict
from decimal import Decimal

from .aufbau import einheit
from .modell import Abweichung
from .profil import tabellen_profil, zeilen_codes

def _art_terme(ausdruck: str):
    return ausdruck[4:] if ausdruck.startswith("art:") else None


def _bereich(scope_codes: dict, scope_alle: list, summanden: list):
    """Liefert die Zeilen der Summanden oder None, wenn eine Zeile fehlt."""
    teile = []
    for a in summanden:
        art = _art_terme(a)
        if art is not None:
            teile.extend(z for z in scope_alle if z.konto_art == art)
            continue
        for code in zeilen_codes(a) if not a.startswith("summe_") else [a]:
            treffer = scope_codes.get(code, [])
            if len(treffer) != 1:
                return None
            teile.append(treffer[0])
    return teile


def _regel_text(ziel: str, summanden: list) -> str:
    return f"{ziel} = " + " + ".join(summanden)


def pruefe(zeilen: list, profil: dict) -> tuple:
    """Prüft alle Summenregeln. Gibt (zeilen, abweichungen, statistik) zurück.

    Zeilen erhalten ``pruefstatus``: ``abweichung`` wenn sie in einer verletzten Regel stehen,
    ``ok`` wenn sie in einer geprüften Regel ohne Abweichung stehen, sonst ``ungeprueft``.
    """
    basis = defaultdict(list)     # (datei, (ebene, nr, block), jahr, art) -> Zeilen
    doppelt = 0
    for z in zeilen:
        basis[(z.quelle_datei, (z.ebene, z.produkt_nr, z.block), z.haushaltsjahr, z.art)].append(z)

    gruppen = []  # (schluessel, zeilen nach Code, Kostenarten des Blocks)
    for schluessel, liste in basis.items():
        nach = defaultdict(list)
        for z in liste:
            nach[z.code].append(z)
        gruppen.append((schluessel, nach, [z for z in liste if z.konto_art != "summe"]))

    einheit_von = einheit
    abweichungen = []
    geprueft = set()
    verletzt = set()
    regeln_geprueft = 0
    regeln_verletzt = 0
    for schluessel, nach, alle in gruppen:
        datei, block, jahr, art = schluessel
        nummer = next(z.tabelle for liste in nach.values() for z in liste)
        for regel in tabellen_profil(profil, nummer).get("summenregeln", []):
            ziel = regel["ziel"]
            ziel_rows = nach.get(ziel, [])
            if len(ziel_rows) != 1:
                continue
            teile = _bereich(nach, alle, regel["summanden"])
            if teile is None or not teile:
                continue
            ziel_z = ziel_rows[0]
            summe = sum((t.betrag for t in teile), Decimal("0"))
            # Ist die Summe selbst auf ganze Euro gedruckt, darf sie um diese Rundung abweichen.
            tol = max(sum((einheit_von(t) for t in teile), Decimal("0")), einheit_von(ziel_z))
            regeln_geprueft += 1
            geprueft.update(id(t) for t in teile)
            geprueft.add(id(ziel_z))
            if abs(ziel_z.betrag - summe) > tol:
                regeln_verletzt += 1
                verletzt.update(id(t) for t in teile)
                verletzt.add(id(ziel_z))
                ort = ""
                text = _regel_text(regel["ziel"], regel["summanden"])
                abweichungen.append(
                    Abweichung(
                        art="summe",
                        quelle_datei=datei,
                        quelle_seite=ziel_z.quelle_seite,
                        zeile=ziel,
                        haushaltsjahr=jahr,
                        regel=text,
                        erwartet=format(summe, "f"),
                        gedruckt=format(ziel_z.betrag, "f"),
                        betroffen=[[t.quelle_seite, t.quelle_stelle] for t in [*teile, ziel_z]],
                        meldung=(
                            f"{ort}Summe {ziel} weicht ab: erwartet {format(summe, 'f')}, "
                            f"gedruckt {format(ziel_z.betrag, 'f')} (Toleranz {format(tol, 'f')})"
                        ),
                    )
                )

    for z in zeilen:
        if id(z) in verletzt:
            z.pruefstatus = "abweichung"
        elif id(z) in geprueft:
            z.pruefstatus = "ok"
        else:
            z.pruefstatus = "ungeprueft"

    statistik = {
        "regeln_geprueft": regeln_geprueft,
        "regeln_verletzt": regeln_verletzt,
        "doppelte_zeilen": doppelt,
    }
    return zeilen, abweichungen, statistik


def doppelte_schluessel(zeilen: list) -> list:
    """Meldet Schlüssel (Ebene, Nummer, Konto, Jahr), die aus PDF-Zeilen mehrfach entstehen.

    Folgeseiten derselben Tabelle haben verschiedene Zeilennummern und fallen nicht darunter.
    Je Bereich und Seitengruppe entsteht eine Meldung.
    """
    schluessel = defaultdict(list)
    for z in zeilen:
        if z.quelle_seite is not None:
            schluessel[(z.ebene, z.produkt_nr, z.konto, z.haushaltsjahr)].append(z)
    gruppen = defaultdict(list)
    for (ebene, nr, _konto, _jahr), liste in schluessel.items():
        if len(liste) > 1:
            seiten = tuple(sorted({z.quelle_seite for z in liste}))
            gruppen[(liste[0].quelle_datei, ebene, nr, seiten)].append(liste[0])
    meldungen = []
    for (datei, ebene, nr, seiten), liste in gruppen.items():
        text = ", ".join(str(s) for s in seiten)
        meldungen.append(Abweichung(
            art="doppelter_schluessel", quelle_datei=datei, quelle_seite=seiten[0], zeile=liste[0].konto,
            haushaltsjahr=None, regel="", erwartet=None, gedruckt=None,
            meldung=f"{ebene} {nr}: {len(liste)} Schlüssel mehrfach vorhanden, Seiten {text}",
        ))
    return meldungen
