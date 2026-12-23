"""Summenregeln prüfen. Gerechnet wird mit ``betrag`` (vereinheitlicht).

Eine Regel gilt je Block (Quelldatei und PSP-Element bzw. Zeilenblock), Haushaltsjahr und Art.
Summanden ``art:<konto_art>`` nehmen alle Kostenarten dieser Art im Block auf, auch wenn
dieselbe Kostenart mehrfach vorkommt.
"""

from collections import defaultdict
from decimal import Decimal

from .aufbau import einheit
from .modell import Abweichung
from .profil import zeilen_codes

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
    regeln = profil.get("summenregeln", [])
    basis = defaultdict(list)     # (datei, block, jahr, art) -> Zeilen
    doppelt = 0
    for z in zeilen:
        basis[(z.quelle_datei, z.block, z.haushaltsjahr, z.art)].append(z)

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
        for regel in regeln:
            ziel = regel["ziel"]
            ziel_rows = nach.get(ziel, [])
            if len(ziel_rows) != 1:
                continue
            teile = _bereich(nach, alle, regel["summanden"])
            if teile is None or not teile:
                continue
            ziel_z = ziel_rows[0]
            summe = sum((t.betrag for t in teile), Decimal("0"))
            tol = sum((einheit_von(t) for t in teile), Decimal("0"))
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
