"""Beträge aus Quelltexten als Decimal lesen."""

import re
from decimal import Decimal, InvalidOperation

# Deutsches Format mit Tausenderpunkt, optional Dezimalkomma, optional Vorzeichen.
_DE_TAUSEND = r"\d{1,3}(?:\.\d{3})+"
_DE_RE = re.compile(rf"^(?P<tausend>{_DE_TAUSEND}|\d+)(?:,(?P<nk>\d+))?$")
_PUNKT_RE = re.compile(r"^(?P<ganz>\d+)\.(?P<nk>\d+)$")
_MINUS = "\u2212"


def lies_betrag(text: str) -> Decimal:
    """Liest einen Betrag.

    Erlaubt sind deutsche Formate (``1.234,56``, ``-1.234``, ``1.234-``, ``0,00``)
    und ein Dezimalpunkt-Format (``1234.5``), sobald ein Punkt keine
    Tausendergruppe bildet. Alles andere wirft ``ValueError``.
    """
    if not isinstance(text, str):
        raise ValueError(f"Betrag muss Text sein, nicht {type(text).__name__}")
    roh = text.strip().replace(_MINUS, "-")
    if not roh:
        raise ValueError("Betrag ist leer")

    negativ = False
    if roh.startswith("-") and roh.endswith("-"):
        raise ValueError(f"Betrag hat zwei Vorzeichen: {text!r}")
    if roh.startswith("-"):
        negativ = True
        roh = roh[1:]
    elif roh.startswith("+"):
        roh = roh[1:]
    elif roh.endswith("-"):
        negativ = True
        roh = roh[:-1]

    if not roh:
        raise ValueError(f"Kein Zahlenwert in {text!r}")

    if "," in roh:
        m = _DE_RE.match(roh)
        if not m or "," not in roh:
            raise ValueError(f"Kein gueltiger Betrag: {text!r}")
        wert = m.group("tausend").replace(".", "")
        if m.group("nk") is not None:
            wert = f"{wert}.{m.group('nk')}"
    elif "." in roh:
        if re.fullmatch(_DE_TAUSEND, roh):
            wert = roh.replace(".", "")
        else:
            m = _PUNKT_RE.match(roh)
            if not m:
                raise ValueError(f"Kein gueltiger Betrag: {text!r}")
            wert = roh
    else:
        if not roh.isdigit() or not roh.isascii():
            raise ValueError(f"Kein gueltiger Betrag: {text!r}")
        wert = roh

    try:
        d = Decimal(wert)
    except InvalidOperation as exc:  # pragma: no cover - Muster schliesst das aus
        raise ValueError(f"Kein gueltiger Betrag: {text!r}") from exc
    return -d if negativ else d


def formatiere_betrag(wert: Decimal, dezimal: str = "punkt") -> str:
    """Schreibt einen Decimal ohne Tausendertrennzeichen, mit gewaehltem Dezimalzeichen."""
    if not isinstance(wert, Decimal):
        raise TypeError("formatiere_betrag erwartet Decimal")
    text = format(wert, "f")
    if dezimal == "komma":
        return text.replace(".", ",")
    if dezimal == "punkt":
        return text
    raise ValueError(f"Unbekanntes Dezimalzeichen: {dezimal!r}")
