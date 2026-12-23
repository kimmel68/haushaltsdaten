"""Kommandozeile: einlesen, vergleiche, profile.

Exit-Codes: 0 alles ok, 1 Abweichungen oder nicht sicher gelesene Werte gefunden,
2 Bedienfehler oder keine passende Seite.
"""

import argparse
import json
import sys
from pathlib import Path

from .ausgabe import lies_csv, pruefe_schema, schreibe_csv, schreibe_pruefbericht
from .modell import HaushaltsFehler
from .profil import ProfilFehler, liste_profile, lade_profil
from .pruefung import pruefe
from .vergleich import vergleiche


class _Parser(argparse.ArgumentParser):
    """Bedienfehler als eine verständliche Zeile auf stderr, Exit-Code 2."""

    def error(self, message: str):
        self.exit(2, f"haushaltsdaten: Bedienfehler: {message}\n")


def _seiten_bereich(text: str) -> tuple:
    teile = text.split("-")
    try:
        if len(teile) == 1:
            von = bis = int(teile[0])
        elif len(teile) == 2:
            von, bis = int(teile[0]), int(teile[1])
        else:
            raise ValueError
    except ValueError:
        raise HaushaltsFehler(f"--seiten erwartet z. B. 90-110 oder 45, nicht {text!r}")
    if von < 1 or bis < von:
        raise HaushaltsFehler(f"--seiten: ungültiger Bereich {text!r}")
    return von, bis


def _befehl_einlesen(args) -> int:
    pfad = Path(args.datei)
    if not pfad.is_file():
        raise HaushaltsFehler(f"Datei nicht gefunden: {args.datei}")
    if args.prozesse < 1:
        raise HaushaltsFehler("--prozesse muss mindestens 1 sein")
    profil = lade_profil(args.profil)
    typ = profil["quelle"]["typ"]
    seiten = _seiten_bereich(args.seiten) if args.seiten else None
    if seiten and typ != "pdf":
        raise HaushaltsFehler("--seiten gilt nur für PDF-Quellen")

    info = {}
    hinweise = []
    if typ == "xml":
        from .xml_leser import lies_xml
        zeilen, lesefehler, hinweise = lies_xml(pfad, profil)
    elif typ == "csv":
        from .csv_leser import lies_csv as lies_quell_csv
        zeilen, lesefehler = lies_quell_csv(pfad, profil)
    else:
        from .pdf_leser import lies_pdf
        zeilen, lesefehler, info = lies_pdf(pfad, profil, seiten=seiten, prozesse=args.prozesse)
        if not info.get("seiten_gefunden"):
            raise HaushaltsFehler(
                "keine passende Seite gefunden"
                + (f" im Bereich {args.seiten}" if args.seiten else "")
                + " (Suchmuster im Profil prüfen)"
            )

    zeilen, abweichungen, statistik = pruefe(zeilen, profil)
    try:
        pruefe_schema(zeilen)
    except Exception as exc:  # jsonschema.ValidationError
        raise HaushaltsFehler(f"Ausgabe passt nicht zum Schema: {exc}") from exc

    ausgabe = Path(args.ausgabe)
    schreibe_csv(zeilen, ausgabe / "haushaltsdaten.csv", dezimal=args.dezimal)
    bericht = {
        "datei": pfad.name,
        "profil": profil["name"],
        "kommune": profil["kommune"],
        "ags": profil["ags"],
        "zeilen": len(zeilen),
        "zeilen_ok": sum(1 for z in zeilen if z.pruefstatus == "ok"),
        "zeilen_abweichung": sum(1 for z in zeilen if z.pruefstatus == "abweichung"),
        "zeilen_ungeprueft": sum(1 for z in zeilen if z.pruefstatus == "ungeprueft"),
        "summenregeln_geprueft": statistik["regeln_geprueft"],
        "summenregeln_verletzt": statistik["regeln_verletzt"],
        "abweichungen": [a.als_dict() for a in abweichungen],
        "lesefehler": [a.als_dict() for a in lesefehler],
        "seiten": info.get("bericht_seiten", []),
        "hinweise": hinweise,
    }
    schreibe_pruefbericht(ausgabe / "pruefbericht.json", bericht)

    print(f"{len(zeilen)} Zeilen geschrieben nach {ausgabe / 'haushaltsdaten.csv'}")
    print(
        f"Summenregeln geprüft: {statistik['regeln_geprueft']}, verletzt: {statistik['regeln_verletzt']}; "
        f"Zeilen ok: {bericht['zeilen_ok']}, Abweichung: {bericht['zeilen_abweichung']}, "
        f"ungeprüft: {bericht['zeilen_ungeprueft']}; Lesefehler: {len(lesefehler)}"
    )
    print(f"Prüfbericht: {ausgabe / 'pruefbericht.json'}")
    return 1 if (abweichungen or lesefehler) else 0


def _befehl_vergleiche(args) -> int:
    for p in (args.a, args.b):
        if not Path(p).is_file():
            raise HaushaltsFehler(f"Datei nicht gefunden: {p}")
    try:
        a = lies_csv(Path(args.a))
        b = lies_csv(Path(args.b))
    except ValueError as exc:
        raise HaushaltsFehler(f"Ausgabe-CSV nicht lesbar: {exc}") from exc
    erg = vergleiche(a, b)
    print(
        f"gleich: {len(erg['gleich'])}, verschieden: {len(erg['verschieden'])}, "
        f"nur in {Path(args.a).name}: {len(erg['nur_in_a'])}, nur in {Path(args.b).name}: {len(erg['nur_in_b'])}"
    )
    for v in erg["verschieden"][:50]:
        print("verschieden: " + " / ".join(v["schluessel"]) + f" a={v['a']} b={v['b']}")
    if args.json:
        Path(args.json).write_text(json.dumps(erg, ensure_ascii=False, indent=2, default=list), encoding="utf-8")
    return 0 if not (erg["verschieden"] or erg["nur_in_a"] or erg["nur_in_b"]) else 1


def _befehl_profile(_args) -> int:
    profile = liste_profile()
    if not profile:
        print("Keine Profile gefunden.")
        return 0
    for p in profile:
        try:
            geladen = lade_profil(str(p))
            print(f"{geladen['name']:<22} {geladen['kommune']:<28} {geladen['quelle']['typ']}")
        except ProfilFehler as exc:
            print(f"{p.stem:<22} (fehlerhaft: {exc})")
    return 0


def baue_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="haushaltsdaten", description="Kommunale Haushaltspläne einlesen, prüfen, vergleichen.")
    unter = p.add_subparsers(dest="befehl", required=True, parser_class=_Parser)

    e = unter.add_parser("einlesen", help="Eine Quelle einlesen und prüfen")
    e.add_argument("datei", help="PDF, CSV oder XML")
    e.add_argument("--profil", required=True, help="Profilname oder Pfad zur YAML-Datei")
    e.add_argument("--ausgabe", default="ausgabe", help="Zielordner (Standard: ausgabe)")
    e.add_argument("--seiten", help="PDF-Seiten, z. B. 90-110")
    e.add_argument("--prozesse", type=int, default=min(4, _cpu()), help="Anzahl Prozesse für PDF (Standard höchstens 4)")
    e.add_argument("--dezimal", choices=("punkt", "komma"), default="punkt", help="Dezimalzeichen der Ausgabe")
    e.set_defaults(func=_befehl_einlesen)

    v = unter.add_parser("vergleiche", help="Zwei Ausgabe-CSV vergleichen")
    v.add_argument("a")
    v.add_argument("b")
    v.add_argument("--json", help="Ergebnis zusätzlich als JSON schreiben")
    v.set_defaults(func=_befehl_vergleiche)

    pr = unter.add_parser("profile", help="Verfügbare Profile auflisten")
    pr.set_defaults(func=_befehl_profile)
    return p


def _cpu() -> int:
    import os
    return os.cpu_count() or 1


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    parser = baue_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (HaushaltsFehler, ProfilFehler) as exc:
        print(f"haushaltsdaten: Fehler: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
