"""``fundstellen.json``: wo jeder Betrag der CSV auf der PDF-Seite steht."""

import hashlib
import json
from pathlib import Path


def pruefsumme(pfad: Path) -> str:
    return hashlib.sha256(Path(pfad).read_bytes()).hexdigest()


def schreibe_fundstellen(ordner: Path, pdf: Path, zeilen: list) -> None:
    """Ein Eintrag je CSV-Datenzeile in derselben Reihenfolge: [Seite, x0, oben, x1, unten].

    Die Koordinaten sind Anteile der Seitenbreite bzw. -höhe. Die Prüfsumme bindet die Datei
    an genau diese CSV.
    """
    daten = {
        "pdf": str(Path(pdf).resolve()),
        "csv_sha256": pruefsumme(Path(ordner) / "haushaltsdaten.csv"),
        "stellen": [[z.quelle_seite, *z.fundstelle] if z.fundstelle else None for z in zeilen],
    }
    (Path(ordner) / "fundstellen.json").write_text(json.dumps(daten, separators=(",", ":")), encoding="utf-8")
