"""Prüfansicht im Browser: Beträge je Bereich, die PDF-Seite dazu, Korrekturen mit Begründung.

Der Server hört nur auf 127.0.0.1. Gelesen und geschrieben wird ausschließlich im
Ausgabeordner (und gelesen die eine PDF-Datei); aus der Adresse entsteht nie ein Dateipfad.
"""

import io
import json
import os
import socket
import threading
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Optional

import pypdfium2
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from .ausgabe import csv_text, lies_csv, schreibe_csv
from .fundstellen import pruefsumme
from .modell import EBENEN, HaushaltsFehler
from .zahlen import lies_betrag

HOST = "127.0.0.1"
STATISCH = {"app.js": "text/javascript", "stil.css": "text/css", "icon.svg": "image/svg+xml"}
CSV_NAME = "haushaltsdaten.csv"
EXPORT_NAME = "haushaltsdaten_korrigiert.csv"
KORREKTUR_NAME = "korrekturen.json"


class Korrektur(BaseModel):
    id: int
    betrag: str
    begruendung: str


def _teil_text(teil: str) -> str:
    if teil.startswith("art:"):
        return f"alle Kostenarten der Art {teil[4:].capitalize()}"
    if teil.startswith("summe_"):
        return f"Summenzeile {teil[6:].capitalize()}"
    if ".." in teil:
        von, bis = teil.split("..")
        return f"Zeilen {von} bis {bis}"
    return f"Zeile {teil}"


def _deutsch(text: str) -> str:
    wert = f"{Decimal(text):,f}"
    return wert.translate(str.maketrans(",.", ".,"))


def _klartext(a: dict) -> str:
    ziel, _, summanden = a["regel"].partition(" = ")
    rechnung = " + ".join(_teil_text(t) for t in summanden.split(" + "))
    soll, ist = a["erwartet"], a["gedruckt"]
    return (f"{_teil_text(ziel)} muss die Summe sein aus: {rechnung}. Soll: {_deutsch(soll)}. "
            f"Ist: {_deutsch(ist)}. Unterschied: {_deutsch(str(Decimal(ist) - Decimal(soll)))}.")


def _rang_konto(zeile: dict) -> tuple:
    """Zeilennummern und Kostenarten der Zahl nach, dann die Summenzeilen."""
    konto = zeile["konto"]
    if konto.isdigit():
        return (0, int(konto))
    summen = ["summe_ertrag", "summe_aufwand", "summe_ergebnis"]
    return (1, summen.index(konto) if konto in summen else len(summen))


class Daten:
    """Inhalt eines Ausgabeordners."""

    def __init__(self, ordner: Path, pdf: Optional[Path] = None):
        self.ordner = Path(ordner).resolve()
        csv_pfad = self.ordner / CSV_NAME
        if not csv_pfad.is_file():
            raise HaushaltsFehler(f"{csv_pfad} fehlt. Zuerst 'haushaltsdaten einlesen' ausführen.")
        try:
            self.zeilen = lies_csv(csv_pfad)
        except ValueError as exc:
            raise HaushaltsFehler(f"Ausgabe-CSV nicht lesbar: {exc}") from exc
        self.bericht = self._json("pruefbericht.json")
        fund = self._json("fundstellen.json")
        self.stellen = []
        if fund and fund.get("csv_sha256") == pruefsumme(csv_pfad):
            self.stellen = fund["stellen"]
        self.pdf = self._finde_pdf(pdf, fund)
        self.seitenzahl = 0
        if self.pdf:
            doc = pypdfium2.PdfDocument(str(self.pdf))
            self.seitenzahl = len(doc)
            doc.close()
        self.sperre = threading.Lock()
        self.korrektur_sperre = threading.RLock()  # Windows ersetzt keine Datei, die gerade gelesen wird
        self._gliedere()

    def _json(self, name: str) -> dict:
        pfad = self.ordner / name
        if not pfad.is_file():
            return {}
        try:
            return json.loads(pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise HaushaltsFehler(f"{pfad} ist nicht lesbar: {exc}") from exc

    def _finde_pdf(self, pdf: Optional[Path], fund: dict) -> Optional[Path]:
        if pdf is not None:
            if not Path(pdf).is_file():
                raise HaushaltsFehler(f"PDF nicht gefunden: {pdf}")
            return Path(pdf).resolve()
        if not fund.get("pdf"):
            return None
        gemerkt = Path(fund["pdf"])
        # Nur die Datei, aus der gelesen wurde: am alten Ort oder neben der CSV.
        for kandidat in (self.ordner / gemerkt.name, self.ordner / gemerkt):
            if kandidat.suffix.lower() == ".pdf" and kandidat.is_file():
                return kandidat.resolve()
        return None

    def _gliedere(self) -> None:
        gruppen = {}
        for i, z in enumerate(self.zeilen):
            gruppen.setdefault((z["ebene"], z["produkt_nr"], z["produkt_name"]), []).append(i)
        rang = {e: i for i, e in enumerate(EBENEN)}
        self.bereiche = sorted(gruppen.items(), key=lambda g: (rang.get(g[0][0], 99), g[0][1], g[0][2]))
        self.abweichungen = {}
        for a in self.bericht.get("abweichungen", []):
            text = _klartext(a)
            for seite, stelle in a.get("betroffen", []):
                self.abweichungen.setdefault((seite, stelle, a["haushaltsjahr"]), []).append(text)

    # ---- Korrekturen ----
    @staticmethod
    def _schluessel(z: dict) -> list:
        return [z["quelle_datei"], z["quelle_seite"], z["quelle_stelle"], z["haushaltsjahr"], z["art"]]

    def korrekturen(self) -> tuple:
        """(gültige Korrekturen je Zeilennummer, veraltete Einträge)."""
        gueltig, veraltet = {}, []
        with self.korrektur_sperre:
            eintraege = self._json(KORREKTUR_NAME).get("korrekturen", [])
        for k in eintraege:
            i = k["id"]
            if (0 <= i < len(self.zeilen) and self._schluessel(self.zeilen[i]) == k["schluessel"]
                    and self.zeilen[i]["betrag"] == k["original"]):
                gueltig[i] = k
            else:
                veraltet.append(k)
        return gueltig, veraltet

    def korrigiere(self, i: int, betrag: Decimal, begruendung: str) -> None:
        with self.korrektur_sperre:
            gueltig, veraltet = self.korrekturen()
            z = self.zeilen[i]
            if betrag == Decimal(z["betrag"]):
                gueltig.pop(i, None)  # zurück auf den gelesenen Wert
            else:
                gueltig[i] = {
                    "id": i, "schluessel": self._schluessel(z), "original": z["betrag"],
                    "neu": format(betrag, "f"), "begruendung": begruendung,
                    "zeit": datetime.now().isoformat(timespec="seconds"),
                }
            eintraege = veraltet + [gueltig[k] for k in sorted(gueltig)]
            ziel = self.ordner / KORREKTUR_NAME
            neu = ziel.with_suffix(".tmp")
            neu.write_text(json.dumps({"korrekturen": eintraege}, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
            os.replace(neu, ziel)
            schreibe_csv(self.export_zeilen(range(len(self.zeilen))), self.ordner / EXPORT_NAME,
                         dezimal="komma", zusatz=("korrigiert",))

    def export_zeilen(self, nummern) -> list:
        gueltig, _ = self.korrekturen()
        ausgabe = []
        for i in nummern:
            z = {**self.zeilen[i], "korrigiert": ""}
            if i in gueltig:
                # Ein von Hand geänderter Betrag ist durch keine Summenregel geprüft.
                z.update(betrag=gueltig[i]["neu"], korrigiert=z["betrag"], pruefstatus="ungeprueft")
            ausgabe.append(z)
        return ausgabe

    # ---- Ansichten ----
    def liste_bereiche(self) -> dict:
        _, veraltet = self.korrekturen()
        bereiche = []
        for nr, ((ebene, produkt_nr, name), ids) in enumerate(self.bereiche):
            status = [self.zeilen[i]["pruefstatus"] for i in ids]
            bereiche.append({
                "id": nr, "ebene": ebene, "produkt_nr": produkt_nr, "produkt_name": name, "betraege": len(ids),
                "abweichungen": status.count("abweichung"), "ungeprueft": status.count("ungeprueft"),
            })
        einzeln = [*self.bericht.get("lesefehler", []), *self.bericht.get("zuordnungsfehler", [])]
        seiten_fehlen = {m["quelle_seite"] for m in einzeln if m.get("zeile") == "Seite"}
        meldungen = [
            {"seite": m.get("quelle_seite"), "text": f"{m['art']}: {m.get('zeile', '')} {m['meldung']}"}
            for m in einzeln
        ]
        meldungen += [{"seite": None, "text": h} for h in self.bericht.get("hinweise", [])]
        meldungen += [{"seite": None, "text": f"Veraltete Korrektur (CSV wurde neu eingelesen): {k['schluessel']}"}
                      for k in veraltet]
        return {
            "kommune": self.zeilen[0]["kommune"] if self.zeilen else "",
            "planjahr": self.zeilen[0]["planjahr"] if self.zeilen else None,
            "datei": self.zeilen[0]["quelle_datei"] if self.zeilen else "",
            "hat_pdf": self.pdf is not None, "bereiche": bereiche, "meldungen": meldungen,
            "seiten_fehlen": len(seiten_fehlen),
            "zeilen_fehlen": sum(1 for m in self.bericht.get("lesefehler", []) if m.get("zeile") != "Seite"),
        }

    def bereich(self, nr: int) -> dict:
        (ebene, produkt_nr, name), ids = self.bereiche[nr]
        gueltig, _ = self.korrekturen()
        tabelle = {}
        for i in ids:
            z = self.zeilen[i]
            jahr = str(z["haushaltsjahr"])
            folge = 0
            while jahr in tabelle.get((z["konto"], z["konto_name"], folge), {}).get("werte", {}):
                folge += 1
            zeile = tabelle.setdefault((z["konto"], z["konto_name"], folge), {
                "konto": z["konto"], "konto_name": z["konto_name"],
                "konto_name_gedruckt": z["konto_name_gedruckt"], "werte": {},
            })
            k = gueltig.get(i)
            zeile["werte"][jahr] = {
                "id": i, "art": z["art"], "status": z["pruefstatus"], "seite": z["quelle_seite"],
                "betrag": k["neu"] if k else z["betrag"], "gedruckt": z["betrag_gedruckt"],
                "korrigiert": bool(k), "original": z["betrag"], "begruendung": k["begruendung"] if k else "",
                "abweichungen": self.abweichungen.get(
                    (z["quelle_seite"], z["quelle_stelle"], z["haushaltsjahr"]), []),
            }
        return {
            "ebene": ebene, "produkt_nr": produkt_nr, "produkt_name": name,
            "jahre": sorted({str(self.zeilen[i]["haushaltsjahr"]) for i in ids}),
            "zeilen": sorted(tabelle.values(), key=_rang_konto),
        }

    @lru_cache(maxsize=32)
    def seitenbild(self, nr: int) -> bytes:
        with self.sperre:  # pdfium ist nicht threadsicher
            doc = pypdfium2.PdfDocument(str(self.pdf))
            try:
                bild = doc[nr - 1].render(scale=1.8).to_pil()
            finally:
                doc.close()
        puffer = io.BytesIO()
        bild.save(puffer, format="PNG")
        return puffer.getvalue()


def _paketdatei(name: str) -> bytes:
    return resources.files("haushaltsdaten").joinpath("web", name).read_bytes()


def erstelle_app(ordner: Path, pdf: Optional[Path] = None, port: int = 8765) -> FastAPI:
    daten = Daten(ordner, pdf)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ohne_pdf = daten.pdf is None and bool(daten.stellen)
    erlaubte_hosts = {f"{HOST}:{port}", f"localhost:{port}"}

    @app.middleware("http")
    async def schutz(request: Request, call_next):
        host = request.headers.get("host", "")
        # Fremde Host-Namen abweisen (DNS-Rebinding); Schreiben nur von der eigenen Seite.
        if host not in erlaubte_hosts:
            return JSONResponse({"detail": "Unbekannter Host"}, status_code=403)
        if request.method not in ("GET", "HEAD") and request.headers.get("origin") != f"http://{host}":
            return JSONResponse({"detail": "Fremde Herkunft (Origin)"}, status_code=403)
        antwort = await call_next(request)
        antwort.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        antwort.headers["X-Content-Type-Options"] = "nosniff"
        antwort.headers["Cache-Control"] = "no-store"
        return antwort

    def _zeile(i: int) -> int:
        if not 0 <= i < len(daten.zeilen):
            raise HTTPException(404, "Betrag nicht gefunden")
        return i

    def _bereich(nr: int) -> int:
        if not 0 <= nr < len(daten.bereiche):
            raise HTTPException(404, "Bereich nicht gefunden")
        return nr

    @app.get("/")
    def start():
        return Response(_paketdatei("index.html"), media_type="text/html; charset=utf-8")

    @app.get("/static/{name}")
    def statisch(name: str):
        if name not in STATISCH:
            raise HTTPException(404, "Nicht gefunden")
        return Response(_paketdatei(name), media_type=f"{STATISCH[name]}; charset=utf-8")

    @app.get("/api/bereiche")
    def bereiche():
        return daten.liste_bereiche()

    @app.get("/api/bereich/{nr}")
    def bereich(nr: int):
        return daten.bereich(_bereich(nr))

    @app.get("/api/fundstelle/{i}")
    def fundstelle(i: int):
        i = _zeile(i)
        stelle = daten.stellen[i] if i < len(daten.stellen) else None
        return {"seite": daten.zeilen[i]["quelle_seite"], "box": stelle[1:] if stelle else None}

    @app.get("/api/seite/{nr}.png")
    def seite(nr: int):
        if daten.pdf is None or not 1 <= nr <= daten.seitenzahl:
            raise HTTPException(404, "Seite nicht verfügbar")
        return Response(daten.seitenbild(nr), media_type="image/png")

    @app.post("/api/korrektur")
    def korrektur(k: Korrektur):
        i = _zeile(k.id)
        if not k.begruendung.strip():
            raise HTTPException(422, "Eine Begründung ist Pflicht.")
        try:
            betrag = lies_betrag(k.betrag)
        except ValueError:
            raise HTTPException(422, f"Kein gültiger Betrag: {k.betrag!r} (Beispiel: -1.234,56)")
        daten.korrigiere(i, betrag, k.begruendung.strip())
        return {"ok": True}

    @app.get("/api/csv")
    def csv_datei(bereich: Optional[int] = None, nur: Optional[str] = None):
        nummern = range(len(daten.zeilen)) if bereich is None else daten.bereiche[_bereich(bereich)][1]
        status = {"abweichung": {"abweichung"}, "ungeprueft": {"ungeprueft"},
                  "abweichung,ungeprueft": {"abweichung", "ungeprueft"}}
        if nur:
            if nur not in status:
                raise HTTPException(422, "Unbekannter Filter")
            nummern = [i for i in nummern if daten.zeilen[i]["pruefstatus"] in status[nur]]
        inhalt = csv_text(daten.export_zeilen(nummern), dezimal="komma", zusatz=("korrigiert",))
        name = EXPORT_NAME if bereich is None and not nur else "haushaltsdaten_auswahl.csv"
        return Response(inhalt.encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    return app


def pruefe_port(port: int) -> None:
    """Bricht vor dem Start ab, wenn auf dem Port schon ein Programm hört."""
    if not 1 <= port <= 65535:
        raise HaushaltsFehler(f"--port muss zwischen 1 und 65535 liegen, nicht {port}")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if os.name != "nt":  # unter Linux/macOS sonst Fehlalarm kurz nach dem Beenden
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((HOST, port))
        except OSError as exc:
            raise HaushaltsFehler(
                f"Port {port} ist belegt (läuft die Ansicht schon?). Mit --port {port + 1 if port < 65535 else 8765} "
                "eine andere Nummer wählen.") from exc


def starte(ordner: Path, pdf: Optional[Path], port: int) -> int:
    pruefe_port(port)
    app = erstelle_app(ordner, pdf, port)
    import uvicorn

    if app.state.ohne_pdf:
        print("Hinweis: Die PDF wurde nicht gefunden, die Seiten bleiben leer. Mit --pdf DATEI angeben.", flush=True)
    print(f"Prüfansicht: http://{HOST}:{port}/  (Beenden mit Strg+C)", flush=True)
    uvicorn.run(app, host=HOST, port=port, log_level="warning")
    return 0
