"""``fundstellen.json``: wo jeder Betrag der CSV auf der PDF-Seite steht."""

import hashlib
import json
import os
from pathlib import Path


def pruefsumme(pfad: Path) -> str:
    return hashlib.sha256(Path(pfad).read_bytes()).hexdigest()


def merkpfad(pdf: Path, ordner: Path) -> str:
    """Weg zur PDF, relativ zum Ausgabeordner. Führte er über den Benutzerordner, nur der Dateiname:
    Wer den Ausgabeordner weitergibt, soll seinen Namen nicht mitgeben."""
    pdf = Path(pdf).resolve()
    try:
        weg = Path(os.path.relpath(pdf, Path(ordner).resolve()))
    except ValueError:  # anderes Laufwerk
        return pdf.name
    benutzer = Path.home().name.lower()
    return pdf.name if benutzer in (teil.lower() for teil in weg.parts) else weg.as_posix()


def schreibe_fundstellen(ordner: Path, pdf: Path, zeilen: list) -> None:
    """Ein Eintrag je CSV-Datenzeile in derselben Reihenfolge: [Seite, x0, oben, x1, unten].

    Die Koordinaten sind Anteile der Seitenbreite bzw. -höhe. Die Prüfsumme bindet die Datei
    an genau diese CSV.
    """
    daten = {
        "pdf": merkpfad(pdf, ordner),
        "csv_sha256": pruefsumme(Path(ordner) / "haushaltsdaten.csv"),
        "stellen": [[z.quelle_seite, *z.fundstelle] if z.fundstelle else None for z in zeilen],
    }
    (Path(ordner) / "fundstellen.json").write_text(json.dumps(daten, separators=(",", ":")), encoding="utf-8")
