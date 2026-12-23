"""Gemeinsame Hilfen: Pfade zu den Testdaten und zwischengespeicherte Leseergebnisse."""

import sys
from functools import lru_cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TESTDATEN = ROOT / "testdaten"
sys.path.insert(0, str(ROOT / "src"))

from haushaltsdaten.profil import lade_profil  # noqa: E402


@lru_cache(maxsize=None)
def profil(name: str) -> dict:
    return lade_profil(name)


@lru_cache(maxsize=None)
def xml_duesseldorf():
    from haushaltsdaten.xml_leser import lies_xml
    zeilen, fehler, _hinweise = lies_xml(TESTDATEN / "duesseldorf/Ergebnisplaene_Teilergebnisplaene_2026_Entwurf.xml", profil("duesseldorf_xml"))
    return zeilen, fehler


@lru_cache(maxsize=None)
def pdf_seiten(profil_name: str, datei: str, von: int, bis: int, prozesse: int = 1):
    from haushaltsdaten.pdf_leser import lies_pdf
    return lies_pdf(TESTDATEN / datei, profil(profil_name), seiten=(von, bis), prozesse=prozesse)


@pytest.fixture(scope="session")
def testdaten() -> Path:
    return TESTDATEN
