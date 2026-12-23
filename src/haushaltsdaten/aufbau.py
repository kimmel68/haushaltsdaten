"""Gemeinsamer Aufbau einer Zeile aus gelesenen Werten (Vorzeichen, Art, Herkunft)."""

from decimal import Decimal
from typing import Optional

from .modell import Abweichung, Zeile

EINS = Decimal("1")
CENT = Decimal("0.01")


def einheit(z: Zeile) -> Decimal:
    """Rundungseinheit eines gedruckten Betrags: 0,01 Euro, wenn er mit Nachkommastellen gedruckt ist
    (auch ``0,00``), sonst 1 Euro."""
    return CENT if z.betrag_gedruckt.as_tuple().exponent < 0 else EINS


def vorzeichen_umkehr(profil: dict, kategorie: str) -> bool:
    """True, wenn die Quelle Beträge dieser Kategorie mit umgekehrtem Vorzeichen druckt."""
    if kategorie not in ("ertrag", "aufwand", "ergebnis"):
        raise ValueError(f"Unbekannte Kategorie {kategorie!r}")
    return profil["vorzeichen"][kategorie] == "umkehr"


def konto_art_aus_klasse(profil: dict, konto: str) -> Optional[str]:
    """Kostenarten ohne Profileintrag bekommen ihre Art aus der ersten Ziffer, wenn das Profil es vorgibt."""
    klassen = profil.get("quelle", {}).get("konto_klassen")
    if not klassen:
        return None
    return klassen.get(konto[:1])


def baue_zeile(
    profil: dict,
    *,
    datei: str,
    seite: Optional[int],
    stelle: str,
    block: str,
    produkt: dict,
    code: str,
    konto_name_quelle: str,
    werte: list,
    konto_art_vorgabe: Optional[str] = None,
    kategorie_vorgabe: Optional[str] = None,
) -> list:
    """Erzeugt je Jahr eine Zeile.

    ``werte`` ist eine Liste aus (haushaltsjahr, art, gedruckt: Decimal).
    Der Betrag wird nach Kategorie vereinheitlicht: ist die Quelle umgekehrt,
    wird das Vorzeichen gedreht. Kostenarten ohne Profileintrag bekommen ihre Art aus der Klasse.
    """
    zeilen_profil = profil["zeilen"].get(code)
    if kategorie_vorgabe is not None:
        # Summenzeile einer Quelle ohne Zeilennummer (z. B. Ertrag, Aufwand, Ergebnis)
        konto_art = "summe"
        kategorie = kategorie_vorgabe
        konto_name = konto_name_quelle
    elif zeilen_profil is not None:
        konto_art = zeilen_profil["konto_art"]
        kategorie = zeilen_profil["kategorie"]
        konto_name = zeilen_profil["name"]
    else:
        konto_art = konto_art_vorgabe or konto_art_aus_klasse(profil, code)
        if konto_art is None:
            raise ValueError(f"Zeile {code} ist im Profil nicht definiert")
        kategorie = konto_art if konto_art != "summe" else "ergebnis"
        konto_name = konto_name_quelle

    umkehr = vorzeichen_umkehr(profil, kategorie)
    ausgabe = []
    for jahr, art, gedruckt in werte:
        betrag = -gedruckt if umkehr else gedruckt
        z = Zeile(
            ags=profil["ags"],
            kommune=profil["kommune"],
            haushaltsjahr=jahr,
            planjahr=profil["planjahr"],
            ebene=produkt["ebene"],
            produkt_nr=produkt["nr"],
            produkt_name=produkt["name"],
            konto=code,
            konto_name=konto_name,
            konto_art=konto_art,
            art=art,
            betrag=betrag,
            betrag_gedruckt=gedruckt,
            quelle_datei=datei,
            quelle_seite=seite,
            quelle_stelle=stelle,
            pruefstatus="ungeprueft",
            code=code,
            block=block,
            kategorie=kategorie,
        )
        ausgabe.append(z)
    return ausgabe


def lesefehler(datei: str, seite: Optional[int], zeile: str, jahr: Optional[int], meldung: str) -> Abweichung:
    """Ein nicht sicher gelesener Wert (Brief: nie still raten oder auslassen)."""
    return Abweichung(
        art="lesefehler",
        quelle_datei=datei,
        quelle_seite=seite,
        zeile=zeile,
        haushaltsjahr=jahr,
        regel="",
        erwartet=None,
        gedruckt=None,
        meldung=meldung,
    )
