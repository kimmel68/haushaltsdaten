"""Zuordnung der Beträge zu Bereichen, Sperren gegen stille Fehler, Spaltenfallback."""
import json
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from conftest import ROOT, TESTDATEN, pdf_seiten, profil
from haushaltsdaten.cli import main
from haushaltsdaten.pruefung import doppelte_schluessel, pruefe

DO = "dortmund/haushaltsplan-2025_2026.pdf"
DU = "duisburg/HPL_2025_2026.pdf"


def _koepfe(zeilen):
    return {(z.ebene, z.produkt_nr, z.produkt_name) for z in zeilen}


@pytest.mark.parametrize("seite, erwartet", [
    (97, ("produktbereich", "001", "Innere Verwaltung")),
    (403, ("eigenbetrieb", "42", "Theater Dortmund")),
    (858, ("amt", "50", "Sozialamt")),
    (238, ("amt", "7", "Amt für Großveranstaltungen (ab 01.01.2023)")),
])
def test_koepfe_dortmund(seite, erwartet):
    zeilen, fehler, _i = pdf_seiten("dortmund_pdf", DO, seite, seite)
    assert fehler == []
    assert _koepfe(zeilen) == {erwartet}


def test_kopf_sonderhaushalt_und_keine_doppelten_schluessel():
    zeilen, fehler, _i = pdf_seiten("dortmund_pdf", DO, 1324, 1332)
    assert fehler == []
    koepfe = _koepfe(zeilen)
    assert ("amt", "68", "Sonderhaushalt Grabpflegelegate") in koepfe
    assert {k[0] for k in koepfe} == {"sonderhaushalt", "amt"}
    assert doppelte_schluessel(zeilen) == []


@pytest.mark.parametrize("seite, erwartet", [
    (66, ("produktbereich", "01", "Innere Verwaltung")),
    (278, ("amt", "3700", "Feuerwehr")),
    (1012, ("amt", "5300", "Gesundheitsamt")),
    (52, ("gesamt", "", "")),
])
def test_koepfe_duisburg(seite, erwartet):
    zeilen, fehler, _i = pdf_seiten("duisburg_pdf", DU, seite, seite)
    assert fehler == []
    assert _koepfe(zeilen) == {erwartet}


def test_teilplan_zeilen_27_bis_31_wie_gedruckt_und_geprueft():
    zeilen, fehler, _i = pdf_seiten("dortmund_pdf", DO, 97, 98)
    assert fehler == []
    zeilen, abweichungen, _st = pruefe(zeilen, profil("dortmund_pdf"))
    assert abweichungen == []
    namen = {z.code: z.konto_name for z in zeilen}
    assert namen["27"] == "Erträge aus internen Leistungsbeziehungen"
    assert namen["28"] == "Aufwendungen aus internen Leistungsbeziehungen"
    assert namen["29"] == "Jahresergebnis des Teilergebnisplans"
    assert namen["30"] == "Globaler Minderaufwand"
    assert namen["31"] == "Jahresergebnis des Teilergebnisplans nach Abzug globaler Minderaufwand"
    assert {z.pruefstatus for z in zeilen if int(z.code) >= 26} == {"ok"}
    gedruckt = {z.code: z.konto_name_gedruckt for z in zeilen}
    assert gedruckt["27"] == ""
    assert gedruckt["26"].startswith("Jahresergebnis vor interner Leistungsbeziehung")


def test_folgeseite_duisburg_zeile_31_geprueft():
    zeilen, fehler, _i = pdf_seiten("duisburg_pdf", DU, 94, 95)
    assert fehler == []
    zeilen, abweichungen, _st = pruefe(zeilen, profil("duisburg_pdf"))
    assert abweichungen == []
    assert {z.pruefstatus for z in zeilen if z.code == "31"} == {"ok"}


def _werte(zeilen, code):
    return [z.betrag_gedruckt for z in sorted(zeilen, key=lambda z: z.haushaltsjahr) if z.code == code]


def test_spaltenkanten_aus_jahreszeile():
    zeilen, fehler, _i = pdf_seiten("dortmund_pdf", DO, 239, 239)
    assert fehler == []
    assert _werte(zeilen, "28") == [Decimal(x) for x in "877440.41 2554778 27994 0 0 0 0".split()]
    assert _werte(zeilen, "29") == [Decimal(x) for x in "-3278389.29 -23203587 -145574 0 0 0 0".split()]
    zeilen, fehler, _i = pdf_seiten("dortmund_pdf", DO, 1145, 1145)
    assert fehler == []
    assert _werte(zeilen, "2") == [Decimal(x) for x in "0 0 850000 850000 850000 850000 850000".split()]


def test_nur_erste_spalte_mit_betraegen():
    zeilen, fehler, _i = pdf_seiten("dortmund_pdf", DO, 1155, 1155)
    assert fehler == []
    assert _werte(zeilen, "2") == [Decimal("310734.30")] + [Decimal("0")] * 6


def test_wiederholte_seite_wird_gemeldet_nicht_verdoppelt():
    zeilen, fehler, info = pdf_seiten("duisburg_pdf", DU, 100, 101)
    assert fehler == []
    assert {z.quelle_seite for z in zeilen} == {100}
    assert doppelte_schluessel(zeilen) == []
    assert "101" in info["hinweise"][0]


def test_textseiten_mit_auszug_sind_keine_tabelle():
    zeilen, fehler, _i = pdf_seiten("duisburg_pdf", DU, 27, 34)
    assert zeilen == [] and fehler == []


def test_summen_je_profit_center_sind_ein_eigener_bereich():
    zeilen, fehler, _i = pdf_seiten("aachen_pdf", "aachen/haushaltsplan-2026.pdf", 2761, 2761)
    assert fehler == []
    assert doppelte_schluessel(zeilen) == []
    nummern = {z.produkt_nr for z in zeilen}
    assert "Aachen - Mitte/Profit Center 010102-000" in nummern
    assert {z.ebene for z in zeilen} == {"bezirk"}


def test_versetzt_gedruckte_summe_wird_nicht_null():
    zeilen, fehler, _i = pdf_seiten("aachen_pdf", "aachen/haushaltsplan-2026.pdf", 2790, 2790)
    assert fehler == []
    zeilen, abweichungen, _st = pruefe(zeilen, profil("aachen_pdf"))
    assert abweichungen == []
    ertrag = [z.betrag_gedruckt for z in zeilen
              if z.produkt_nr.endswith("Profit Center 130103-000") and z.code == "summe_ertrag"]
    assert ertrag[:2] == [Decimal("-1742"), Decimal("-1500")]


def test_koeln_nur_fassung_inkl_vn():
    zeilen, fehler, _i = pdf_seiten("koeln_pdf", "koeln/vn_verwaltung_1_hpl_2025_2026.pdf", 1, 50)
    assert fehler == []
    assert {z.quelle_seite for z in zeilen} == {45}


def test_koeln_2024_ist_ansatz():
    zeilen, _f, _i = pdf_seiten("koeln_pdf", "koeln/vn_verwaltung_1_hpl_2025_2026.pdf", 45, 45)
    assert {z.art for z in zeilen if z.haushaltsjahr == 2024} == {"ansatz"}
    assert {z.art for z in zeilen if z.haushaltsjahr == 2023} == {"ergebnis"}


def test_fundstelle_je_betrag():
    zeilen, _f, _i = pdf_seiten("dortmund_pdf", DO, 97, 97)
    for z in zeilen:
        x0, y0, x1, y1 = z.fundstelle
        assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1


def test_doppelter_schluessel_nennt_seiten():
    a, _f, _i = pdf_seiten("dortmund_pdf", DO, 97, 97)
    import copy
    b = [copy.copy(z) for z in a[:1]]
    b[0].quelle_seite = 500
    meldungen = doppelte_schluessel(list(a) + b)
    assert len(meldungen) == 1
    assert meldungen[0].art == "doppelter_schluessel"
    assert "97" in meldungen[0].meldung and "500" in meldungen[0].meldung


def test_k4_falsches_kopfmuster_meldet_zuordnung_fehlt(tmp_path, capsys):
    p = yaml.safe_load((ROOT / "profile/dortmund_pdf.yaml").read_text(encoding="utf-8"))
    p["quelle"]["kopf"] = [{"muster": "^GibtEsNicht(?P<nr>\\d+)$", "ebene": "amt"}]
    (tmp_path / "falsch.yaml").write_text(yaml.safe_dump(p, allow_unicode=True), encoding="utf-8")
    (tmp_path / "nrw_ergebnisplan.yaml").write_text(
        (ROOT / "profile/nrw_ergebnisplan.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    rc = main(["einlesen", str(TESTDATEN / DO), "--profil", str(tmp_path / "falsch.yaml"),
               "--seiten", "97-98", "--prozesse", "1", "--ausgabe", str(tmp_path / "out")])
    capsys.readouterr()
    assert rc == 1
    bericht = json.loads((tmp_path / "out/pruefbericht.json").read_text(encoding="utf-8"))
    assert [a["art"] for a in bericht["zuordnungsfehler"]] == ["zuordnung_fehlt"] * 2
    assert bericht["zeilen"] == 0


def test_gleiches_psp_element_bei_produkt_und_bezirk_wird_getrennt_geprueft():
    """Regression: Aachen druckt ein PSP-Element zweimal; beide Blöcke blieben ungeprüft."""
    from decimal import Decimal

    from haushaltsdaten.profil import lade_profil
    from haushaltsdaten.pdf_leser import lies_pdf
    from haushaltsdaten.pruefung import pruefe

    pfad = Path(__file__).resolve().parents[1] / "testdaten" / "aachen" / "haushaltsplan-2026.pdf"
    if not pfad.exists():
        pytest.skip("Testdaten fehlen")
    profil = lade_profil("aachen_pdf")
    produkt, f1, _ = lies_pdf(pfad, profil, (1508, 1508))
    bezirk, f2, _ = lies_pdf(pfad, profil, (2760, 2760))
    assert not f1 and not f2
    alle, abweichungen, _ = pruefe(produkt + bezirk, profil)
    nr = "1-010102-000-5"
    a = [z for z in alle if z.produkt_nr == nr]
    b = [z for z in alle if z.produkt_nr == "Aachen - Mitte/" + nr]
    assert a and b and not abweichungen
    assert {z.pruefstatus for z in a + b} == {"ok"}
    summe = [z for z in b if z.code == "summe_aufwand" and z.haushaltsjahr == 2026]
    assert [z.betrag for z in summe] == [Decimal("-89000")]
    assert b[0].produkt_name == "Aachen - Mitte – Bezirksvertretungen"
