"""K8: kein Stadtname im Python-Code; neue Kommune nur über ein Profil."""
import shutil
from pathlib import Path

from conftest import TESTDATEN, profil
from haushaltsdaten.xml_leser import lies_xml
from haushaltsdaten.profil import lade_profil, liste_profile

SRC = Path(__file__).resolve().parents[1] / "src" / "haushaltsdaten"
STAEDTE = ["düsseldorf", "duesseldorf", "dortmund", "duisburg", "köln", "koeln", "aachen"]


def test_kein_stadtname_im_python_code():
    treffer = []
    for datei in SRC.rglob("*.py"):
        text = datei.read_text(encoding="utf-8").lower()
        for name in STAEDTE:
            if name in text:
                treffer.append(f"{datei.name}: {name}")
    assert treffer == []


def test_erfundene_stadt_nur_mit_profil(tmp_path):
    quelle = (Path(__file__).resolve().parents[1] / "profile" / "duesseldorf_xml.yaml").read_text(encoding="utf-8")
    neu = (quelle.replace('kommune: Landeshauptstadt Düsseldorf', "kommune: Musterstadt")
                 .replace('ags: "05111000"', 'ags: "99999999"')
                 .replace("name: duesseldorf_xml", "name: musterstadt_xml"))
    (tmp_path / "musterstadt_xml.yaml").write_text(neu, encoding="utf-8")
    (tmp_path / "nrw_ergebnisplan.yaml").write_text(
        (Path(__file__).resolve().parents[1] / "profile" / "nrw_ergebnisplan.yaml").read_text(encoding="utf-8"),
        encoding="utf-8")
    p = lade_profil(str(tmp_path / "musterstadt_xml.yaml"))
    zeilen, _fehler, _h = lies_xml(TESTDATEN / "duesseldorf/Ergebnisplaene_Teilergebnisplaene_2026_Entwurf.xml", p)
    assert zeilen
    assert {z.ags for z in zeilen} == {"99999999"}
    assert {z.kommune for z in zeilen} == {"Musterstadt"}


def test_profile_liste_enthaelt_alle_kommunen():
    namen = {p.stem for p in liste_profile()}
    for erwartet in ["duesseldorf_pdf", "duesseldorf_xml", "dortmund_pdf", "dortmund_csv",
                     "duisburg_pdf", "koeln_pdf", "aachen_pdf"]:
        assert erwartet in namen
