"""Kleine Test-PDF selbst erzeugen (ohne Zusatzpaket), damit Tests ohne die großen Pläne laufen."""

# Laufweiten der Schrift Helvetica in Tausendstel der Schriftgröße (für rechtsbündige Zahlen)
_BREITE = {".": 278, ",": 278, " ": 278, "-": 333}
GROESSE = 8


def _text(x: float, y: float, text: str) -> str:
    roh = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"BT /F1 {GROESSE} Tf {x:.2f} {y:.2f} Td ({roh}) Tj ET\n"


def rechts(x: float, y: float, text: str) -> str:
    breite = sum(_BREITE.get(c, 556) for c in text) * GROESSE / 1000
    return _text(x - breite, y, text)


def schreibe_pdf(pfad, seiten: list) -> None:
    """``seiten`` enthält je Seite den Seiteninhalt (PDF-Operatoren)."""
    n = len(seiten)
    objekte = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Count {n} /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(n))}] >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for i, inhalt in enumerate(seiten):
        objekte.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] "
                       f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>")
        daten = inhalt.encode("cp1252")
        objekte.append(f"<< /Length {len(daten)} >>\nstream\n" + daten.decode("cp1252") + "\nendstream")
    aus = bytearray(b"%PDF-1.4\n")
    stellen = []
    for nr, obj in enumerate(objekte, start=1):
        stellen.append(len(aus))
        aus += f"{nr} 0 obj\n".encode() + obj.encode("cp1252") + b"\nendobj\n"
    xref = len(aus)
    aus += f"xref\n0 {len(objekte) + 1}\n0000000000 65535 f \n".encode()
    aus += "".join(f"{s:010d} 00000 n \n" for s in stellen).encode()
    aus += f"trailer\n<< /Size {len(objekte) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    pfad.write_bytes(bytes(aus))


# Nur gezeichnet, kein Text: steht für eine eingescannte Seite
BILDSEITE = "0.5 g 40 40 520 720 re f\n"

PROFIL = """
name: muster_pdf
kommune: Musterstadt
ags: "99999999"
planjahr: 2026
vorzeichen: {ertrag: gleich, aufwand: umkehr, ergebnis: gleich}
spalten:
  - {jahr: 2025, art: ansatz}
  - {jahr: 2026, art: ansatz}
  - {jahr: 2027, art: plan}
zeilen:
  "1": {name: "Steuern", konto_art: ertrag, kategorie: ertrag}
  "2": {name: "Zuwendungen", konto_art: ertrag, kategorie: ertrag}
  "3": {name: "Ordentliche Erträge", konto_art: summe, kategorie: ertrag}
summenregeln:
  - {ziel: "3", summanden: ["1..2"]}
quelle:
  typ: pdf
  muster: ["Teilergebnisplan"]
  zeilentyp: zeilennummer
  kopf:
    - {muster: "^Amt (?P<nr>\\\\d+)$", ebene: amt}
"""

ZEILEN = [
    ("1 Steuern", ["1.000", "2.000", "3.000"]),
    ("2 Zuwendungen", ["500", "600", "700"]),
    ("3 Ordentliche Erträge", ["1.500", "2.600", "3.700"]),
]


def planseite(amt: int = 10, jahre=(2025, 2026, 2027), zeilen=ZEILEN, kopfzusatz: str = "", fuss: str = "") -> str:
    """Eine Tabellenseite; ``zeilen`` sind (Bezeichnung, Zellen), Zellen dürfen Text wie 'k. A.' sein."""
    teile = [_text(40, 760, f"Amt {amt}"), _text(40, 740, "Teilergebnisplan")]
    if kopfzusatz:
        teile.append(_text(300, 750, kopfzusatz))
    if fuss:
        teile.append(_text(40, 60, fuss))
    teile += [rechts(350 + 80 * i, 720, str(j)) for i, j in enumerate(jahre)]
    for n, (name, zellen) in enumerate(zeilen):
        y = 700 - 14 * n
        teile.append(_text(40, y, name))
        teile += [rechts(350 + 80 * i, y, z) for i, z in enumerate(zellen)]
    return "".join(teile)


def muster(ordner, seiten: list):
    """Schreibt Plan und Profil in ``ordner``; gibt (pdf, profil) zurück."""
    pdf, profil = ordner / "plan.pdf", ordner / "muster_pdf.yaml"
    schreibe_pdf(pdf, seiten)
    profil.write_text(PROFIL, encoding="utf-8")
    return pdf, profil
