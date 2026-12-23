"""Gemeinsame Hilfen: Pfade zu den Testdaten und zwischengespeicherte Leseergebnisse."""

import sys
from functools import lru_cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TESTDATEN = ROOT / "testdaten"
PROFILE = ROOT / "src" / "haushaltsdaten" / "profile"
sys.path.insert(0, str(ROOT / "src"))

from haushaltsdaten.profil import lade_profil  # noqa: E402


def daten(rel: str) -> Path:
    """Pfad zu einer Datei in ``testdaten/``; fehlt sie (frischer Klon), wird der Test übersprungen."""
    pfad = TESTDATEN / rel
    if not pfad.is_file():
        pytest.skip(f"Testdaten fehlen: testdaten/{rel} (Adresse in testdaten/QUELLEN.md)")
    return pfad


@lru_cache(maxsize=None)
def profil(name: str) -> dict:
    return lade_profil(name)


@lru_cache(maxsize=None)
def xml_duesseldorf():
    from haushaltsdaten.xml_leser import lies_xml
    zeilen, fehler, _hinweise = lies_xml(daten("duesseldorf/Ergebnisplaene_Teilergebnisplaene_2026_Entwurf.xml"), profil("duesseldorf_xml"))
    return zeilen, fehler


@lru_cache(maxsize=None)
def pdf_seiten(profil_name: str, datei: str, von: int, bis: int, prozesse: int = 1):
    from haushaltsdaten.pdf_leser import lies_pdf
    return lies_pdf(daten(datei), profil(profil_name), seiten=(von, bis), prozesse=prozesse)


@pytest.fixture(scope="session")
def testdaten() -> Path:
    return TESTDATEN
