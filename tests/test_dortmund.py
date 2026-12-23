"""K4 und K5 (Dortmund): PDF Seite 10 gegen CSV, Summenregeln auf S. 10 und 97."""
from decimal import Decimal

from conftest import TESTDATEN, pdf_seiten, profil
from haushaltsdaten.csv_leser import lies_csv
from haushaltsdaten.pruefung import pruefe

DATEI_PDF = "dortmund/haushaltsplan-2025_2026.pdf"
DATEI_CSV = TESTDATEN / "dortmund/haushaltsplan-gesamtergebnisplan-2025-2026.csv"


def _csv():
    zeilen, fehler = lies_csv(DATEI_CSV, profil("dortmund_csv"))
    assert fehler == []
    return zeilen


def test_k4_seite_10_gleich_csv_zeilen_1_bis_26():
    pdf, fehler, _info = pdf_seiten("dortmund_pdf", DATEI_PDF, 10, 10)
    assert fehler == []
    csv = _csv()
    pdf_index = {(z.code, z.haushaltsjahr): z for z in pdf}
    csv_index = {(z.code, z.haushaltsjahr): z for z in csv}
    zu_pruefen = [(c, j) for c in range(1, 27) for j in range(2023, 2030)]
    assert len(zu_pruefen) == 26 * 7
    for code, jahr in zu_pruefen:
        k = (str(code), jahr)
        assert k in pdf_index, k
        assert k in csv_index, k
        assert pdf_index[k].betrag == csv_index[k].betrag, k


def test_k4_zeile_9_richtig_getrennt_und_zeile_18_2024():
    pdf, _f, _i = pdf_seiten("dortmund_pdf", DATEI_PDF, 10, 10)
    neun = sorted((z.haushaltsjahr, z.betrag) for z in pdf if z.code == "9")
    assert [j for j, _b in neun] == list(range(2023, 2030))
    assert all(b == 0 for j, b in neun if j > 2023)
    zeile18 = [z for z in pdf if z.code == "18" and z.haushaltsjahr == 2024]
    assert len(zeile18) == 1
    assert zeile18[0].betrag == Decimal("-258986127")
    assert zeile18[0].betrag_gedruckt == Decimal("-258986127")


def test_k5_summenregeln_seite_10_und_97_ohne_abweichung():
    for seite in (10, 97):
        zeilen, fehler, _i = pdf_seiten("dortmund_pdf", DATEI_PDF, seite, seite)
        assert fehler == [], seite
        zeilen, abweichungen, statistik = pruefe(zeilen, profil("dortmund_pdf"))
        assert abweichungen == [], seite
        assert statistik["regeln_geprueft"] > 0, seite
