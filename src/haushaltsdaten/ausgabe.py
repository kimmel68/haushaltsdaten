"""Schreiben und Lesen der CSV-Ausgabe, Prüfung gegen das JSON-Schema."""

import csv
import io
import json
import re
from decimal import Decimal
from importlib import resources
from pathlib import Path

import jsonschema

from .modell import FELDER, Abweichung, Zeile
from .zahlen import formatiere_betrag, lies_betrag


def lade_schema() -> dict:
    """Liest das JSON-Schema des Ausgabeformats aus dem Paket."""
    text = resources.files("haushaltsdaten").joinpath("format.schema.json").read_text(encoding="utf-8")
    return json.loads(text)


def pruefe_schema(zeilen: list) -> None:
    """Prüft jede Zeile (als dict) gegen das Schema. Wirft jsonschema.ValidationError."""
    schema = lade_schema()
    validator = jsonschema.Draft202012Validator(schema)
    for nr, z in enumerate(zeilen, start=1):
        fehler = sorted(validator.iter_errors(z.als_dict() if isinstance(z, Zeile) else z), key=str)
        if fehler:
            raise jsonschema.ValidationError(f"Zeile {nr}: {fehler[0].message}")


# Beginnt ein Textfeld so, rechnet ein Tabellenprogramm es als Formel aus. Ein ' davor verhindert das;
# beim Lesen wird genau dieses eine Zeichen wieder entfernt.
_FORMEL_RE = re.compile(r"^'*[=+\-@\t\r]")


def _entschaerft(wert):
    return "'" + wert if isinstance(wert, str) and _FORMEL_RE.match(wert) else wert


def _urspruenglich(wert: str) -> str:
    return wert[1:] if wert.startswith("'") and _FORMEL_RE.match(wert) else wert


def csv_text(zeilen: list, dezimal: str = "komma", zusatz: tuple = ()) -> str:
    """Semikolon-CSV als Text. ``zusatz`` nennt weitere Betragsspalten (leer erlaubt)."""
    felder = (*FELDER, *zusatz)
    f = io.StringIO()
    w = csv.writer(f, delimiter=";", lineterminator="\r\n")
    w.writerow(felder)
    for z in zeilen:
        d = z.als_dict() if isinstance(z, Zeile) else z
        zeile = []
        for name in felder:
            wert = d[name]
            if name in ("betrag", "betrag_gedruckt") or (name in zusatz and wert != ""):
                wert = formatiere_betrag(Decimal(wert), dezimal)
            elif wert is None:
                wert = ""
            else:
                wert = _entschaerft(wert)
            zeile.append(wert)
        w.writerow(zeile)
    return f.getvalue()


def schreibe_csv(zeilen: list, pfad: Path, dezimal: str = "komma", zusatz: tuple = ()) -> None:
    """Schreibt Semikolon-CSV in UTF-8 mit BOM."""
    pfad = Path(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    with pfad.open("w", encoding="utf-8-sig", newline="") as f:
        f.write(csv_text(zeilen, dezimal, zusatz))


def lies_csv(pfad: Path) -> list:
    """Liest eine Ausgabe-CSV zurück in dicts mit Decimal-Beträgen."""
    with Path(pfad).open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        if reader.fieldnames is None or list(reader.fieldnames) != list(FELDER):
            raise ValueError(f"Spaltenkopf passt nicht zum Ausgabeformat: {pfad}")
        zeilen = []
        for row in reader:
            d = {name: _urspruenglich(wert or "") for name, wert in row.items() if name not in ("betrag", "betrag_gedruckt")}
            d.update(betrag=row["betrag"], betrag_gedruckt=row["betrag_gedruckt"])
            d = {name: d[name] for name in FELDER}
            d["haushaltsjahr"] = int(d["haushaltsjahr"])
            d["planjahr"] = int(d["planjahr"])
            d["quelle_seite"] = int(d["quelle_seite"]) if d["quelle_seite"] != "" else None
            d["betrag"] = str(lies_betrag(d["betrag"]))
            d["betrag_gedruckt"] = str(lies_betrag(d["betrag_gedruckt"]))
            zeilen.append(d)
    return zeilen


def schreibe_pruefbericht(pfad: Path, bericht: dict) -> None:
    pfad = Path(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(bericht, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
