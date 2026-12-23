"""K5 (Duisburg, Köln) und K6 (Aachen): Summenregeln ohne Abweichung, Aachen-Summen."""
from decimal import Decimal

import pytest

from conftest import pdf_seiten, profil
from haushaltsdaten.pruefung import pruefe


@pytest.mark.parametrize("seite", [354, 426])
def test_k5_duisburg_ohne_abweichung(seite):
    zeilen, fehler, _i = pdf_seiten("duisburg_pdf", "duisburg/HPL_2025_2026.pdf", seite, seite)
    assert fehler == []
    zeilen, abweichungen, statistik = pruefe(zeilen, profil("duisburg_pdf"))
    assert abweichungen == []
    assert statistik["regeln_geprueft"] > 0


def test_k5_koeln_seite_45_nur_der_widerspruch_in_zeile_33():
    zeilen, fehler, _i = pdf_seiten("koeln_pdf", "koeln/vn_verwaltung_1_hpl_2025_2026.pdf", 45, 45)
    assert fehler == []
    zeilen, abweichungen, statistik = pruefe(zeilen, profil("koeln_pdf"))
    # Steht so im Plan der Stadt: 2023 ist der Verrechnungssaldo um 3.000.001 Euro höher als seine Teile.
    assert [(a.zeile, a.haushaltsjahr, a.erwartet, a.gedruckt) for a in abweichungen] == [
        ("33", 2023, "12940311", "15940312")]


def test_k6_aachen_seiten_1513_1514_summen_gehen_auf():
    zeilen, fehler, _i = pdf_seiten("aachen_pdf", "aachen/haushaltsplan-2026.pdf", 1513, 1514)
    assert fehler == []
    zeilen, abweichungen, statistik = pruefe(zeilen, profil("aachen_pdf"))
    assert abweichungen == []
    assert statistik["regeln_geprueft"] > 0
    treffer = [z for z in zeilen if z.konto == "41610000" and z.haushaltsjahr == 2025]
    assert len(treffer) == 1
    assert treffer[0].betrag == Decimal("3000")
    assert treffer[0].betrag_gedruckt == Decimal("-3000")
    assert treffer[0].quelle_seite == 1514


def test_duisburg_inhaltsverzeichnis_und_einzelzeile_ohne_lesefehler():
    # Seite 3 ist das Inhaltsverzeichnis (Punktfüllung), Seite 95 hat nur die Summenzeile 31.
    zeilen, fehler, _i = pdf_seiten("duisburg_pdf", "duisburg/HPL_2025_2026.pdf", 3, 3)
    assert fehler == [] and zeilen == []
    zeilen, fehler, _i = pdf_seiten("duisburg_pdf", "duisburg/HPL_2025_2026.pdf", 95, 95)
    assert fehler == []
    zeile31 = sorted((z.haushaltsjahr, z.betrag_gedruckt) for z in zeilen if z.code == "31")
    assert [j for j, _b in zeile31] == list(range(2023, 2030))
