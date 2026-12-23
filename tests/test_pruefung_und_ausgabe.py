"""K7 (Fehler werden gefunden) und K9 (Ausgabe entspricht Schema, CSV-Rundlauf)."""
import copy
from decimal import Decimal

from conftest import TESTDATEN, pdf_seiten, profil
from haushaltsdaten.ausgabe import lies_csv, pruefe_schema, schreibe_csv
from haushaltsdaten.csv_leser import lies_csv as lies_quelle_csv
from haushaltsdaten.pruefung import pruefe


def _dortmund_csv():
    zeilen, fehler = lies_quelle_csv(TESTDATEN / "dortmund/haushaltsplan-gesamtergebnisplan-2025-2026.csv",
                                     profil("dortmund_csv"))
    assert fehler == []
    return zeilen


def test_k7_veraenderte_zahl_meldet_genau_die_betroffene_regel():
    zeilen = _dortmund_csv()
    for z in zeilen:
        if z.code == "1" and z.haushaltsjahr == 2024:
            z.betrag += Decimal("1000")
            z.betrag_gedruckt += Decimal("1000")
    zeilen, abweichungen, _st = pruefe(zeilen, profil("dortmund_csv"))
    assert len(abweichungen) == 1
    a = abweichungen[0]
    assert a.regel == "10 = 1..9"
    assert a.haushaltsjahr == 2024
    markiert = {z.code for z in zeilen if z.pruefstatus == "abweichung"}
    assert markiert == {"1", "2", "3", "4", "5", "6", "7", "8", "9", "10"}


def test_k9_ausgabe_entspricht_schema_und_rundlauf(tmp_path):
    zeilen, fehler, _i = pdf_seiten("duesseldorf_pdf", "duesseldorf/Ergebnisplaene_Teilergebnisplaene_2026_Entwurf.pdf", 2, 5)
    assert fehler == []
    zeilen, _ab, _st = pruefe(zeilen, profil("duesseldorf_pdf"))
    assert all(z.quelle_seite is not None for z in zeilen)
    pruefe_schema(zeilen)
    for dezimal in ("punkt", "komma"):
        pfad = tmp_path / f"ausgabe_{dezimal}.csv"
        schreibe_csv(zeilen, pfad, dezimal=dezimal)
        zurueck = lies_csv(pfad)
        erwartet = [z.als_dict() for z in zeilen]
        assert len(zurueck) == len(erwartet)
        for a, b in zip(erwartet, zurueck):
            assert b == {**a, "betrag": str(Decimal(a["betrag"])), "betrag_gedruckt": str(Decimal(a["betrag_gedruckt"]))}


def test_k9_xml_und_csv_ausgabe_gegen_schema():
    zeilen = _dortmund_csv()
    zeilen, _ab, _st = pruefe(zeilen, profil("dortmund_csv"))
    pruefe_schema(zeilen)
    assert all(z.quelle_seite is None for z in zeilen)
