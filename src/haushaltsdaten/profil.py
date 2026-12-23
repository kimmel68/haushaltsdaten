"""Profile (YAML) laden, mit ``erbt`` zusammensetzen und gegen das Schema prüfen."""

import copy
import json
import re
from importlib import resources
from pathlib import Path

import jsonschema
import yaml

from .modell import HaushaltsFehler

PAKET_PROFILE = Path(__file__).resolve().parent / "profile"
SUMMAND_RE = re.compile(r"^(\d{1,2})(?:\.\.(\d{1,2}))?$")


class ProfilFehler(HaushaltsFehler):
    """Das Profil ist unvollständig oder widersprüchlich."""


def _schema() -> dict:
    text = resources.files("haushaltsdaten").joinpath("profil.schema.json").read_text(encoding="utf-8")
    return json.loads(text)


def finde_profil(name_oder_pfad: str) -> Path:
    """Findet ein Profil über Pfad oder Name (``profile/NAME.yaml`` im Arbeitsordner, sonst im Paket)."""
    direkt = Path(name_oder_pfad)
    if direkt.suffix in (".yaml", ".yml") or direkt.exists():
        if direkt.is_file():
            return direkt.resolve()
        raise ProfilFehler(f"Profil nicht gefunden: {name_oder_pfad}")
    kandidaten = []
    for ordner in (Path.cwd() / "profile", PAKET_PROFILE):
        kandidaten.append(ordner / f"{name_oder_pfad}.yaml")
        kandidaten.append(ordner / f"{name_oder_pfad}.yml")
    for k in kandidaten:
        if k.is_file():
            return k.resolve()
    verfuegbar = ", ".join(p.stem for p in liste_profile())
    raise ProfilFehler(
        f"Profil {name_oder_pfad!r} nicht gefunden. Verfügbare Profile: {verfuegbar or 'keine'}"
    )


def liste_profile(ordner: Path = PAKET_PROFILE) -> list:
    """Alle Profile (ohne Basisdateien mit ``erbt``-Ziel-Charakter)."""
    if not ordner.is_dir():
        return []
    return sorted(p for p in ordner.glob("*.yaml") if not p.name.startswith("nrw_"))


def _lade_roh(pfad: Path) -> dict:
    try:
        with pfad.open("r", encoding="utf-8") as f:
            daten = yaml.safe_load(f)
    except yaml.YAMLError as exc:
        raise ProfilFehler(f"YAML in {pfad.name} ist ungültig: {exc}") from exc
    if not isinstance(daten, dict):
        raise ProfilFehler(f"{pfad.name}: Oben im Profil muss eine Zuordnung (Schlüssel: Wert) stehen.")
    return daten


def _verschmelze(basis: dict, ueberschreibung: dict) -> dict:
    """Erbt Werte; Zeilen werden je Zeilennummer zusammengeführt, Listen ersetzt."""
    ergebnis = copy.deepcopy(basis)
    for schluessel, wert in ueberschreibung.items():
        if schluessel == "erbt":
            continue
        if schluessel in ("zeilen", "quelle") and isinstance(wert, dict) and isinstance(ergebnis.get(schluessel), dict):
            ergebnis[schluessel] = _verschmelze(ergebnis[schluessel], wert)
        else:
            ergebnis[schluessel] = copy.deepcopy(wert)
    return ergebnis


def lade_profil(name_oder_pfad: str) -> dict:
    """Lädt ein Profil samt Basisdatei, prüft es und liefert ein dict."""
    pfad = finde_profil(name_oder_pfad)
    profil = _lade_roh(pfad)
    seen = {pfad}
    if "erbt" in profil:
        basis_pfad = (pfad.parent / profil["erbt"]).resolve()
        if not basis_pfad.is_file() and Path(profil["erbt"]).name == profil["erbt"]:
            basis_pfad = PAKET_PROFILE / profil["erbt"]  # eigenes Profil, Basis aus dem Paket
        if not basis_pfad.is_file():
            raise ProfilFehler(f"{pfad.name}: Basisprofil {profil['erbt']!r} fehlt")
        seen.add(basis_pfad)
        basis = _lade_roh(basis_pfad)
        if "erbt" in basis:
            raise ProfilFehler(f"{basis_pfad.name}: Basisprofile dürfen selbst nicht erben")
        profil = _verschmelze(basis, profil)
    profil["_pfad"] = str(pfad)
    pruefe_profil(profil)
    return profil


def pruefe_profil(profil: dict) -> None:
    """Prüft Struktur gegen das JSON-Schema und die Summenregeln gegen die Zeilen."""
    schema = _schema()
    validator = jsonschema.Draft202012Validator(schema)
    fehler = sorted(validator.iter_errors({k: v for k, v in profil.items() if not k.startswith("_")}),
                    key=lambda e: list(e.absolute_path))
    if fehler:
        e = fehler[0]
        ort = "/".join(str(p) for p in e.absolute_path) or "(Wurzel)"
        raise ProfilFehler(f"Profil {Path(profil['_pfad']).name}: Feld {ort}: {e.message}")

    varianten = [tabellen_profil(profil, i) for i in range(len(profil.get("tabellen", [])))]
    for variante in [profil, *varianten]:
        zeilen = variante["zeilen"]
        for regel in variante.get("summenregeln", []):
            for teil in [regel["ziel"], *regel["summanden"]]:
                for code in _codes(teil):
                    if code not in zeilen and not code.startswith("summe_"):
                        raise ProfilFehler(
                            f"Profil {Path(profil['_pfad']).name}: Summenregel für Zeile {regel['ziel']} "
                            f"nennt Zeile {code}, die nicht definiert ist"
                        )
    jahre = [s["jahr"] for s in profil["spalten"]]
    if len(set(jahre)) != len(jahre):
        raise ProfilFehler(f"Profil {Path(profil['_pfad']).name}: Jahre in 'spalten' doppelt")


def tabellen_profil(profil: dict, nummer: int) -> dict:
    """Profil für eine Tabellenart: Zeilen ergänzt bzw. ersetzt, Summenregeln ersetzt."""
    if nummer < 0:
        return profil
    variante = profil["tabellen"][nummer]
    return {
        **profil,
        "zeilen": {**profil["zeilen"], **variante.get("zeilen", {})},
        "summenregeln": variante.get("summenregeln", profil.get("summenregeln", [])),
    }


def _codes(ausdruck: str) -> list:
    """Zerlegt '1..9' in ['1', ..., '9']; Einzelcodes bleiben als Liste mit einem Eintrag."""
    if ausdruck.startswith("art:") or ausdruck.startswith("summe_"):
        return [ausdruck] if ausdruck.startswith("summe_") else []
    m = SUMMAND_RE.match(ausdruck)
    if not m:
        return [ausdruck]
    von = int(m.group(1))
    bis = int(m.group(2)) if m.group(2) else von
    if bis < von:
        raise ProfilFehler(f"Bereich {ausdruck} ist rückwärts")
    return [str(i) for i in range(von, bis + 1)]


def zeilen_codes(ausdruck: str) -> list:
    """Öffentliche Variante von _codes für Prüfung und Auswertung."""
    return _codes(ausdruck)
