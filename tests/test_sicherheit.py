"""Stille Fehler, verständliche Meldungen, Ausgabeformat. Läuft ohne die großen Testdaten."""
import json
import socket
from pathlib import Path

import pytest

import pdfbau
from haushaltsdaten.ausgabe import csv_text, lies_csv
from haushaltsdaten.cli import main
from haushaltsdaten.pdf_leser import EINHEIT_FUSS_RE, EINHEIT_RE
from haushaltsdaten.profil import lade_profil

QUELLE_CSV = "x,y,2026,2027,2028,2029\r\na,b,Entwurf,Plan,Plan,Plan\r\n"


def _lauf(tmp_path, seiten, *mehr):
    pdf, profil = pdfbau.muster(tmp_path, seiten)
    rc = main(["einlesen", str(pdf), "--profil", str(profil), "--prozesse", "1",
               "--ausgabe", str(tmp_path / "out"), *mehr])
    ziel = tmp_path / "out" / "pruefbericht.json"
    return rc, json.loads(ziel.read_text(encoding="utf-8")) if ziel.exists() else None


def _einzeiler(capsys, rc):
    err = capsys.readouterr().err
    assert rc == 2
    assert "Traceback" not in err and len(err.strip().splitlines()) == 1, err
    return err


def test_musterplan_ist_in_ordnung(tmp_path, capsys):
    rc, b = _lauf(tmp_path, [pdfbau.planseite()])
    assert rc == 0
    assert b["zeilen_ok"] == 9 and b["hinweise"] == [] and b["lesefehler"] == []


# P5-01
def test_falsche_jahre_brechen_ab(tmp_path, capsys):
    rc, b = _lauf(tmp_path, [pdfbau.planseite(jahre=(2027, 2028, 2029))])
    assert "2027, 2028, 2029" in _einzeiler(capsys, rc)
    assert b is None and not (tmp_path / "out" / "haushaltsdaten.csv").exists()


def test_eine_seite_mit_falschen_jahren_wird_gemeldet(tmp_path, capsys):
    rc, b = _lauf(tmp_path, [pdfbau.planseite(), pdfbau.planseite(amt=11, jahre=(2027, 2028, 2029))])
    assert rc == 1 and b["zeilen"] == 9
    assert [(a["quelle_seite"], "Jahre" in a["meldung"]) for a in b["zuordnungsfehler"]] == [(2, True)]


def test_fehlende_jahreszeile_und_tausend_euro(tmp_path, capsys):
    rc, b = _lauf(tmp_path, [pdfbau.planseite(), pdfbau.planseite(amt=11, jahre=()),
                             pdfbau.planseite(amt=12, kopfzusatz="Angaben in TEUR")])
    assert rc == 1 and b["zeilen"] == 9
    meldungen = {a["quelle_seite"]: a["meldung"] for a in b["zuordnungsfehler"]}
    assert "Jahreszeile" in meldungen[2] and "TEUR" in meldungen[3]


# P5-101
@pytest.mark.parametrize("text", [
    "in 1000 €", "in 1.000 €", "in 1.000€", "in 1 000 EUR", "(1.000 €)", "Mio €", "Mio. Euro", "in T €", "in T EUR", "T€",
    "(T€)", "- in T€ -", "TEUR", "Teuro", "T-Euro", "in k€", "Tausend Euro", "in Tausend €", "in TSD €", "Tsd.Euro",
    "Mrd. Euro", "in Millionen Euro", "in Milliarden €", "Mill. €", "Mill. Euro", "MEUR", "M€", "T. €", "T.€", "T. Euro",
    "T\u00ad€", "Tsd.-Euro", "in EUR 1.000", "in Euro (000)", "in 1'000 €", "in Tausenden", "TDE",
    "in 1.000,00 €", "Teuros"])
def test_einheit_wird_erkannt(text):
    for davor in ("", "Angaben ", "Ergebnisplan 2026 "):
        assert EINHEIT_RE.search(davor + text), davor + text
    assert EINHEIT_FUSS_RE.search("Alle Angaben " + text) and EINHEIT_FUSS_RE.search(text)


@pytest.mark.parametrize("text", [
    "Angaben in Euro", "in €", "Ergebnis 2024 in EUR", "Amt 1000 Rat", "Produkt 100000 Kita €", "Betrag 11.000 €",
    "Haushalt €", "Stadt € 2026", "Tausendfüßler", "Millionärsweg", "in 1.000.000", "Musik Euro",
    "Team EUR", "Amt. €", "Mill Park 3", "in EUR 1.000.000", "Ansatz in EUR", "Produkt 000"])
def test_einheit_euro_bleibt_erlaubt(text):
    assert not EINHEIT_RE.search(text) and not EINHEIT_FUSS_RE.search(text)


def test_satz_unter_der_tabelle_ist_keine_einheit():
    for satz in ("Der Neubau kostet 2 Mio. €", "Die Umlage steigt um 300 T€.", "Zuschuss von 1.000 €", "Ansatz 2026: 300 TEUR",
                 "Die Beträge steigen um 2 Mio. €", "Die Werte enthalten Rückstellungen von 3 Mio. €"):
        assert not EINHEIT_FUSS_RE.search(satz), satz
    for satz in ("Beträge 2026 in TEUR", "Angaben 2026 TEUR", "Ansatz 2026 in Mio. €"):
        assert EINHEIT_FUSS_RE.search(satz), satz


def test_einheit_im_kopf_und_im_fuss_der_seite(tmp_path, capsys):
    rc, b = _lauf(tmp_path, [pdfbau.planseite(fuss="Der Neubau kostet 2 Mio. EUR"),
                             pdfbau.planseite(amt=11, kopfzusatz="in 1000 EUR"),
                             pdfbau.planseite(amt=12, fuss="Alle Angaben in T EUR")])
    assert rc == 1 and b["zeilen"] == 9
    meldungen = {a["quelle_seite"]: a["meldung"] for a in b["zuordnungsfehler"]}
    assert "Seitenkopf nennt „in 1000“" in meldungen[2] and "Seitenfuß nennt „T EUR“" in meldungen[3]


def test_xml_falsche_jahre(tmp_path, capsys):
    jahre = "".join(f"<{n}>{j}</{n}>" for n, j in zip(
        lade_profil("duesseldorf_xml")["quelle"]["jahre_felder"], range(2026, 2032)))
    datei = tmp_path / "a.xml"
    datei.write_text(f"<h><meta><geschaeftsjahre>{jahre}</geschaeftsjahre></meta><module><modul/></module></h>",
                     encoding="utf-8")
    rc = main(["einlesen", str(datei), "--profil", "duesseldorf_xml", "--ausgabe", str(tmp_path / "out")])
    assert "Jahre" in _einzeiler(capsys, rc)


def test_csv_quelle_in_tausend_euro(tmp_path, capsys):
    datei = tmp_path / "a.csv"
    datei.write_text("x (TEUR),y,2026,2027,2028,2029\r\na,b,c,d,e,f\r\n,40110000 - A,1,1,1,1\r\n", encoding="cp1252", newline="")
    rc = main(["einlesen", str(datei), "--profil", "aachen_csv", "--ausgabe", str(tmp_path / "out")])
    assert "TEUR" in _einzeiler(capsys, rc)


# P5-02
def test_zeile_ohne_lesbare_betraege_ist_lesefehler(tmp_path, capsys):
    zeilen = [pdfbau.ZEILEN[0], ("2 Zuwendungen", ["k. A.", "k. A.", "k. A."]), pdfbau.ZEILEN[2]]
    rc, b = _lauf(tmp_path, [pdfbau.planseite(zeilen=zeilen)])
    assert rc == 1
    assert [(a["zeile"], a["quelle_seite"]) for a in b["lesefehler"]] == [("Zeile 2", 1)]
    assert "Zeile ohne lesbare Beträge" in capsys.readouterr().err


def test_luecke_in_der_zeilenfolge_ist_hinweis(tmp_path, capsys):
    rc, b = _lauf(tmp_path, [pdfbau.planseite(zeilen=[pdfbau.ZEILEN[0], pdfbau.ZEILEN[2]])])
    assert rc == 0
    assert any("Zeilenfolge" in h for h in b["hinweise"])


# P5-05
def test_seite_ohne_text_wird_genannt(tmp_path, capsys):
    rc, b = _lauf(tmp_path, [pdfbau.planseite(), pdfbau.BILDSEITE, "", pdfbau.planseite(amt=11)])
    assert rc == 0
    assert len(b["hinweise"]) == 1 and "Seite 2." in b["hinweise"][0]
    assert "ohne lesbaren Text" in capsys.readouterr().out


# P5-06
def test_nichts_geprueft_wird_deutlich_gesagt(tmp_path, capsys):
    datei = tmp_path / "a.csv"
    datei.write_text(QUELLE_CSV + ",40110000 - A,1,1,1,1\r\n", encoding="cp1252", newline="")
    rc = main(["einlesen", str(datei), "--profil", "aachen_csv", "--ausgabe", str(tmp_path / "out")])
    assert rc == 0
    assert "Nichts wurde nachgerechnet" in capsys.readouterr().err
    b = json.loads((tmp_path / "out" / "pruefbericht.json").read_text(encoding="utf-8"))
    assert any("ungeprüft" in h for h in b["hinweise"])


# P5-07
@pytest.mark.parametrize("inhalt", [b"", b"%PDF-1.4\n abgeschnitten", b"kein PDF"])
def test_kaputte_pdf(tmp_path, capsys, inhalt):
    datei = tmp_path / "x.pdf"
    datei.write_bytes(inhalt)
    rc = main(["einlesen", str(datei), "--profil", "dortmund_pdf", "--ausgabe", str(tmp_path / "out")])
    assert "PDF" in _einzeiler(capsys, rc)


def test_ausgabe_ist_eine_datei(tmp_path, capsys):
    (tmp_path / "out").write_text("x")
    rc, _ = _lauf(tmp_path, [pdfbau.planseite()])
    assert "Ordner" in _einzeiler(capsys, rc)


def test_csv_gesperrt(tmp_path, capsys, monkeypatch):
    echt = Path.open

    def gesperrt(self, mode="r", *a, **k):
        if self.name == "haushaltsdaten.csv" and "w" in mode:
            raise PermissionError(13, "Permission denied", str(self))
        return echt(self, mode, *a, **k)

    monkeypatch.setattr(Path, "open", gesperrt)
    rc, _ = _lauf(tmp_path, [pdfbau.planseite()])
    assert "Excel" in _einzeiler(capsys, rc)


# P5-08 und P5-09
def test_formeln_werden_entschaerft_und_komma_ist_standard(tmp_path, capsys):
    datei = tmp_path / "a.csv"
    datei.write_text(QUELLE_CSV + '4-010101-900-1 - =1+1,"40120000 - =HYPERLINK(""x"")","-1.234,50","-10,10",1,1\r\n'
                     "4-010101-900-1 - +A,40130000 - @SUMME(1;2),1,1,1,1\r\n", encoding="cp1252", newline="")
    main(["einlesen", str(datei), "--profil", "aachen_csv", "--ausgabe", str(tmp_path / "out")])
    text = (tmp_path / "out" / "haushaltsdaten.csv").read_text(encoding="utf-8-sig")
    assert ";'=1+1;" in text and "'=HYPERLINK" in text
    assert "'@SUMME" in text and "'+A" in text
    assert ";1234,50;" in text  # Komma als Standard; die Beträge selbst bekommen kein '
    zurueck = lies_csv(tmp_path / "out" / "haushaltsdaten.csv")
    assert {z["produkt_name"] for z in zurueck} == {"=1+1", "+A"}
    assert "'=1+1" in csv_text(zurueck)


# P5-11 und P5-13
def test_koeln_verrechnungssaldo():
    p = lade_profil("koeln_pdf")
    assert {"ziel": "33", "summanden": ["29..32"]} in p["summenregeln"]
    assert [p["zeilen"][n]["konto_art"] for n in ("29", "30", "31", "32")] == ["ertrag"] * 2 + ["aufwand"] * 2
    assert p["vorzeichen"]["aufwand"] == "umkehr"


# P5-12
@pytest.mark.parametrize("summe, rc_soll", [("1.500,00", 0), ("1.501,99", 1)])
def test_cent_spalten_ohne_euro_toleranz(tmp_path, capsys, summe, rc_soll):
    zeilen = [("1 Steuern", ["1.000,00", "1", "1"]), ("2 Zuwendungen", ["500,00", "1", "1"]),
              ("3 Ordentliche Erträge", [summe, "2", "2"])]
    rc, _ = _lauf(tmp_path, [pdfbau.planseite(zeilen=zeilen)])
    assert rc == rc_soll


# P5-14
def test_fundstellen_ohne_lokalen_pfad(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    _lauf(tmp_path, [pdfbau.planseite()])
    fund = json.loads((tmp_path / "out" / "fundstellen.json").read_text(encoding="utf-8"))
    assert fund["pdf"] == "../plan.pdf"
    from haushaltsdaten.fundstellen import merkpfad
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: Path("/x/geheim")))
    assert merkpfad(Path("/x/geheim/a/plan.pdf"), Path("/y/out")) == "plan.pdf"


def test_ansicht_findet_pdf_ueber_relativen_weg(tmp_path, capsys):
    pytest.importorskip("fastapi")
    from haushaltsdaten.ansicht import Daten
    _lauf(tmp_path, [pdfbau.planseite()])
    assert Daten(tmp_path / "out").pdf == (tmp_path / "plan.pdf").resolve()


# P5-15
def test_port_belegt(tmp_path, capsys):
    pytest.importorskip("fastapi")
    _lauf(tmp_path, [pdfbau.planseite()])
    capsys.readouterr()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        rc = main(["ansicht", str(tmp_path / "out"), "--port", str(port)])
    out = capsys.readouterr()
    assert rc == 2 and "--port" in out.err and "http://" not in out.out


# P5-10
def test_profile_liegen_im_paket():
    from haushaltsdaten import profil
    assert profil.PAKET_PROFILE.parent == Path(profil.__file__).resolve().parent
    assert len(profil.liste_profile()) == 8
    assert "profile/*.yaml" in (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
