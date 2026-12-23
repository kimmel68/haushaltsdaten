"""Datenmodell: eine Zeile je Betrag, Abweichungen und Fehler."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

# Reihenfolge der Ausgabespalten (Zielformat laut Brief).
FELDER = (
    "ags",
    "kommune",
    "haushaltsjahr",
    "planjahr",
    "ebene",
    "produkt_nr",
    "produkt_name",
    "konto",
    "konto_name",
    "konto_name_gedruckt",
    "konto_art",
    "art",
    "betrag",
    "betrag_gedruckt",
    "quelle_datei",
    "quelle_seite",
    "quelle_stelle",
    "pruefstatus",
)

EBENEN = (
    "gesamt", "produktbereich", "produktgruppe", "produkt", "amt",
    "eigenbetrieb", "sonderhaushalt", "bezirk", "psp_element",
)
KONTO_ARTEN = ("ertrag", "aufwand", "summe")
ARTEN = ("entwurf", "ansatz", "ergebnis", "vorl_ergebnis", "plan")
PRUEFSTATUS = ("ok", "abweichung", "ungeprueft")


@dataclass
class Zeile:
    """Ein Betrag mit Herkunft. ``code`` und ``block`` sind nur intern für die Prüfung."""

    ags: str
    kommune: str
    haushaltsjahr: int
    planjahr: int
    ebene: str
    produkt_nr: str
    produkt_name: str
    konto: str
    konto_name: str
    konto_art: str
    art: str
    betrag: Decimal
    betrag_gedruckt: Decimal
    quelle_datei: str
    quelle_seite: Optional[int]
    quelle_stelle: str
    pruefstatus: str = "ungeprueft"
    code: str = ""
    block: str = ""
    kategorie: str = ""
    konto_name_gedruckt: str = ""  # gedruckte Bezeichnung, nur wenn sie abweicht
    tabelle: int = -1               # Nummer der Tabellenart im Profil (``tabellen``), sonst -1
    fundstelle: Optional[tuple] = None  # (x0, oben, x1, unten) als Anteil der Seite

    def als_dict(self) -> dict:
        """Ausgabe-Darstellung mit Spalten in FELDER-Reihenfolge (Beträge als Text)."""
        return {
            "ags": self.ags,
            "kommune": self.kommune,
            "haushaltsjahr": self.haushaltsjahr,
            "planjahr": self.planjahr,
            "ebene": self.ebene,
            "produkt_nr": self.produkt_nr,
            "produkt_name": self.produkt_name,
            "konto": self.konto,
            "konto_name": self.konto_name,
            "konto_name_gedruckt": self.konto_name_gedruckt,
            "konto_art": self.konto_art,
            "art": self.art,
            "betrag": format(self.betrag, "f"),
            "betrag_gedruckt": format(self.betrag_gedruckt, "f"),
            "quelle_datei": self.quelle_datei,
            "quelle_seite": self.quelle_seite,
            "quelle_stelle": self.quelle_stelle,
            "pruefstatus": self.pruefstatus,
        }


@dataclass
class Abweichung:
    """Eine verletzte Summenregel oder ein nicht sicher gelesener Wert."""

    art: str  # "summe" oder "lesefehler"
    quelle_datei: str
    quelle_seite: Optional[int]
    zeile: str
    haushaltsjahr: Optional[int]
    regel: str
    erwartet: Optional[str]
    gedruckt: Optional[str]
    meldung: str
    betroffen: list = field(default_factory=list)  # [Seite, Stelle] aller Beträge der Regel

    def als_dict(self) -> dict:
        return {
            "art": self.art,
            "quelle_datei": self.quelle_datei,
            "quelle_seite": self.quelle_seite,
            "zeile": self.zeile,
            "haushaltsjahr": self.haushaltsjahr,
            "regel": self.regel,
            "erwartet": self.erwartet,
            "gedruckt": self.gedruckt,
            "meldung": self.meldung,
            "betroffen": self.betroffen,
        }


class HaushaltsFehler(Exception):
    """Fehler, der als verständliche Zeile auf stderr geht (Exit-Code 2)."""
