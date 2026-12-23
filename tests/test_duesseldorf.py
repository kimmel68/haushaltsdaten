"""K2 und K3: Düsseldorf PDF gegen XML, Seiten 2 bis 30 bzw. alle Seiten."""
import pytest

from conftest import pdf_seiten, xml_duesseldorf
from haushaltsdaten.pruefung import pruefe
from conftest import profil

DATEI_PDF = "duesseldorf/Ergebnisplaene_Teilergebnisplaene_2026_Entwurf.pdf"


def _xml_index():
    zeilen, fehler = xml_duesseldorf()
    index = {}
    for z in zeilen:
        index.setdefault((z.produkt_nr, z.code, z.haushaltsjahr), []).append(z)
    return index, fehler


def test_k2_seiten_2_bis_30_gleich_xml():
    zeilen, fehler, info = pdf_seiten("duesseldorf_pdf", DATEI_PDF, 2, 30)
    assert fehler == []
    zeilen, abweichungen, _st = pruefe(zeilen, profil("duesseldorf_pdf"))
    assert abweichungen == []

    rows = [z for z in zeilen if int(z.code) <= 29]
    assert len(info["bericht_seiten"]) == 29
    assert len(rows) == 29 * 29 * 6

    index, _f = _xml_index()
    vergleich = 0
    fehlend = []
    for z in rows:
        kandidaten = index.get((z.produkt_nr, z.code, z.haushaltsjahr), [])
        if len(kandidaten) != 1:
            fehlend.append((z.quelle_seite, z.code, z.haushaltsjahr, len(kandidaten)))
            continue
        assert z.betrag == kandidaten[0].betrag, (z.quelle_seite, z.code, z.haushaltsjahr)
        vergleich += 1
    assert fehlend == []
    assert vergleich == 29 * 29 * 6


@pytest.mark.langsam
def test_k3_alle_seiten_gleich_xml():
    zeilen, fehler, info = pdf_seiten("duesseldorf_pdf", DATEI_PDF, 1, 228, prozesse=4)
    assert fehler == []
    zeilen, abweichungen, _st = pruefe(zeilen, profil("duesseldorf_pdf"))
    assert abweichungen == []
    assert len(info["bericht_seiten"]) == 227
    rows = [z for z in zeilen if int(z.code) <= 29]
    assert len(rows) == 227 * 29 * 6

    index, _f = _xml_index()
    for z in rows:
        kandidaten = index.get((z.produkt_nr, z.code, z.haushaltsjahr), [])
        assert len(kandidaten) == 1, (z.quelle_seite, z.code, z.haushaltsjahr)
        assert z.betrag == kandidaten[0].betrag, (z.quelle_seite, z.code, z.haushaltsjahr)
