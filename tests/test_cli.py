"""Kommandozeile: Exit-Codes, Bedienfehler ohne Traceback, Ausgabedateien."""
import json
import shutil

import pytest

from conftest import TESTDATEN
from haushaltsdaten.cli import main


def test_einlesen_csv_ok_exit_0(tmp_path, capsys):
    rc = main(["einlesen", str(TESTDATEN / "dortmund/haushaltsplan-gesamtergebnisplan-2025-2026.csv"),
               "--profil", "dortmund_csv", "--ausgabe", str(tmp_path)])
    capsys.readouterr()
    assert rc == 0
    bericht = json.loads((tmp_path / "pruefbericht.json").read_text(encoding="utf-8"))
    assert bericht["summenregeln_verletzt"] == 0
    assert (tmp_path / "haushaltsdaten.csv").read_bytes().startswith(b"\xef\xbb\xbf")


def test_k7_cli_manipulierte_csv_exit_1(tmp_path, capsys):
    kopie = tmp_path / "gesamt.csv"
    text = (TESTDATEN / "dortmund/haushaltsplan-gesamtergebnisplan-2025-2026.csv").read_text(encoding="utf-8-sig")
    zeilen = text.split("\n")
    teile = zeilen[1].split(";")
    assert teile[1] == "1"
    teile[6] = str(int(teile[6]) + 1000)
    zeilen[1] = ";".join(teile)
    kopie.write_text("\n".join(zeilen), encoding="utf-8-sig")
    rc = main(["einlesen", str(kopie), "--profil", "dortmund_csv", "--ausgabe", str(tmp_path / "out")])
    capsys.readouterr()
    assert rc == 1
    bericht = json.loads((tmp_path / "out" / "pruefbericht.json").read_text(encoding="utf-8"))
    regeln = [a["regel"] for a in bericht["abweichungen"]]
    assert regeln == ["10 = 1..9"]


@pytest.mark.parametrize("argv", [
    ["einlesen", "gibtesnicht.pdf", "--profil", "dortmund_pdf"],
    ["einlesen", str(TESTDATEN / "dortmund/haushaltsplan-gesamtergebnisplan-2025-2026.csv"), "--profil", "unbekannt"],
    ["einlesen", str(TESTDATEN / "dortmund/haushaltsplan-gesamtergebnisplan-2025-2026.csv")],
    ["einlesen", str(TESTDATEN / "dortmund/haushaltsplan-gesamtergebnisplan-2025-2026.csv"), "--profil", "dortmund_csv", "--seiten", "x-y"],
    ["vergleiche", "gibtesnicht.csv", "gibtesnicht2.csv"],
])
def test_bedienfehler_exit_2_ohne_traceback(argv, capsys):
    try:
        rc = main(argv)
    except SystemExit as exc:  # argparse beendet mit SystemExit
        rc = exc.code
    assert rc == 2
    captured = capsys.readouterr()
    text = captured.err
    assert "Traceback" not in text
    assert len(text.strip().splitlines()) == 1


def test_profile_liste(capsys):
    rc = main(["profile"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "dortmund_csv" in out and "aachen_pdf" in out


def test_vergleiche_gleich(tmp_path, capsys):
    rc = main(["einlesen", str(TESTDATEN / "dortmund/haushaltsplan-gesamtergebnisplan-2025-2026.csv"),
               "--profil", "dortmund_csv", "--ausgabe", str(tmp_path)])
    capsys.readouterr()
    assert rc == 0
    rc = main(["vergleiche", str(tmp_path / "haushaltsdaten.csv"), str(tmp_path / "haushaltsdaten.csv")])
    out = capsys.readouterr().out
    assert rc == 0
    assert "verschieden: 0" in out
