"""Prüfansicht: Seitenbild, Fundstelle, Korrektur, Schutz."""
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

import pdfbau
from conftest import daten
from haushaltsdaten.ausgabe import lies_csv
from haushaltsdaten.cli import main

fastapi_testclient = pytest.importorskip("fastapi.testclient")
BASIS = "http://127.0.0.1:8765"
ORIGIN = {"Origin": BASIS}


@pytest.fixture(scope="module")
def ordner(tmp_path_factory):
    ziel = tmp_path_factory.mktemp("ansicht")
    rc = main(["einlesen", str(daten("dortmund/haushaltsplan-2025_2026.pdf")), "--profil", "dortmund_pdf",
               "--seiten", "97-98", "--prozesse", "1", "--ausgabe", str(ziel)])
    assert rc == 0
    return ziel


@pytest.fixture()
def client(ordner):
    from haushaltsdaten.ansicht import erstelle_app
    (ordner / "korrekturen.json").unlink(missing_ok=True)
    # Testdaten und Zwischenordner können auf verschiedenen Laufwerken liegen, dann merkt sich die
    # Ausgabe nur den Dateinamen: PDF ausdrücklich nennen.
    pdf = daten("dortmund/haushaltsplan-2025_2026.pdf")
    return fastapi_testclient.TestClient(erstelle_app(ordner, pdf, port=8765), base_url=BASIS)


def _erste_zelle(client):
    bereich = client.get("/api/bereiche").json()["bereiche"][0]
    assert bereich["ebene"] == "produktbereich" and bereich["produkt_nr"] == "001"
    zeilen = client.get(f"/api/bereich/{bereich['id']}").json()["zeilen"]
    zeile = next(z for z in zeilen if z["konto"] == "2")
    return zeile["werte"]["2023"]


def test_seitenbild_und_fundstelle(client):
    zelle = _erste_zelle(client)
    fund = client.get(f"/api/fundstelle/{zelle['id']}").json()
    assert fund["seite"] == 97 and len(fund["box"]) == 4
    bild = client.get("/api/seite/97.png")
    assert bild.status_code == 200 and bild.content.startswith(b"\x89PNG")
    assert client.get("/api/seite/99999.png").status_code == 404


def test_oberflaeche_ohne_cdn(client):
    for pfad in ("/", "/static/app.js", "/static/stil.css"):
        antwort = client.get(pfad)
        assert antwort.status_code == 200
        assert "https://" not in antwort.text


def test_korrektur_braucht_begruendung_und_csv_bleibt(client, ordner):
    vorher = (ordner / "haushaltsdaten.csv").read_bytes()
    zelle = _erste_zelle(client)
    eingabe = {"id": zelle["id"], "betrag": "1.234,50", "begruendung": "  "}
    assert client.post("/api/korrektur", json=eingabe, headers=ORIGIN).status_code == 422
    assert not (ordner / "korrekturen.json").exists()
    eingabe["begruendung"] = "Druckfehler laut Kämmerei"
    assert client.post("/api/korrektur", json=eingabe, headers=ORIGIN).status_code == 200
    assert (ordner / "haushaltsdaten.csv").read_bytes() == vorher
    text = (ordner / "haushaltsdaten_korrigiert.csv").read_text(encoding="utf-8-sig").splitlines()
    assert text[0].endswith(";korrigiert")
    geaendert = [z for z in text[1:] if not z.endswith(";")]
    assert len(geaendert) == 1 and ";1234,50;" in geaendert[0] and geaendert[0].endswith(";28265657,13")
    gespeichert = json.loads((ordner / "korrekturen.json").read_text(encoding="utf-8"))
    assert gespeichert["korrekturen"][0]["begruendung"] == "Druckfehler laut Kämmerei"
    assert _erste_zelle(client)["korrigiert"] is True


def test_fremder_origin_und_host_abgelehnt(client, ordner):
    eingabe = {"id": 0, "betrag": "1", "begruendung": "x"}
    for kopf in ({"Origin": "http://boese.example"}, {}, {"Origin": BASIS, "Host": "boese.example"}):
        assert client.post("/api/korrektur", json=eingabe, headers=kopf).status_code == 403
    assert client.get("/api/bereiche", headers={"Host": "boese.example"}).status_code == 403
    assert not (ordner / "korrekturen.json").exists()


@pytest.mark.parametrize("pfad", [
    "/static/../ansicht.py", "/static/..%2Fansicht.py", "/static/%2e%2e%5cansicht.py",
    "/api/seite/..%2F..%2FREADME.md", "/haushaltsdaten.csv", "/static/C:%5CWindows%5Cwin.ini",
])
def test_pfadausbruch_abgelehnt(client, pfad):
    antwort = client.get(pfad)
    assert antwort.status_code in (404, 422)
    assert "def " not in antwort.text


def test_csv_download_gefiltert_und_alles(client, ordner, tmp_path):
    alles = client.get("/api/csv")
    assert alles.status_code == 200
    (tmp_path / "a.csv").write_bytes(alles.content)
    assert len(alles.content.decode("utf-8-sig").splitlines()) == len(lies_csv(ordner / "haushaltsdaten.csv")) + 1
    leer = client.get("/api/csv?nur=abweichung").content.decode("utf-8-sig").splitlines()
    assert len(leer) == 1


# P5-103
def test_kopfzeile_kennt_fehlende_seiten(tmp_path):
    from haushaltsdaten.ansicht import erstelle_app
    pdf, profil = pdfbau.muster(tmp_path, [pdfbau.planseite(), pdfbau.planseite(amt=11, kopfzusatz="in 1000 EUR"),
                                           pdfbau.planseite(amt=12, jahre=(2030, 2031, 2032))])
    ziel = tmp_path / "out"
    assert main(["einlesen", str(pdf), "--profil", str(profil), "--prozesse", "1", "--ausgabe", str(ziel)]) == 1
    c = fastapi_testclient.TestClient(erstelle_app(ziel, pdf, port=8765), base_url=BASIS)
    antwort = c.get("/api/bereiche").json()
    assert (antwort["seiten_fehlen"], antwort["zeilen_fehlen"]) == (2, 0)


# P5-104
def test_korrekturen_neben_vielen_abfragen(tmp_path):
    from haushaltsdaten.ansicht import erstelle_app
    pdf, profil = pdfbau.muster(tmp_path, [pdfbau.planseite()])
    ziel = tmp_path / "out"
    assert main(["einlesen", str(pdf), "--profil", str(profil), "--prozesse", "1", "--ausgabe", str(ziel)]) == 0
    c = fastapi_testclient.TestClient(erstelle_app(ziel, pdf, port=8765), base_url=BASIS)

    def lesen(_):
        return c.get("/api/bereich/0").status_code

    def schreiben(i):
        return c.post("/api/korrektur", json={"id": i % 9, "betrag": f"{i},00", "begruendung": "Test"}, headers=ORIGIN).status_code

    with ThreadPoolExecutor(8) as pool:
        ergebnis = list(pool.map(lambda i: schreiben(i) if i % 3 == 0 else lesen(i), range(300)))
    assert set(ergebnis) == {200}
