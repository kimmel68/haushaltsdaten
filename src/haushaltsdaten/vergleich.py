"""Zwei Ausgaben (oder beliebige Zeilenlisten) über den Schlüssel vergleichen."""

from collections import defaultdict
from decimal import Decimal

SCHLUESSEL = ("ags", "produkt_nr", "konto", "haushaltsjahr")


def _schluessel(z: dict) -> tuple:
    return tuple(str(z[k]) for k in SCHLUESSEL)


def _betrag(z: dict) -> Decimal:
    b = z["betrag"]
    return b if isinstance(b, Decimal) else Decimal(str(b))


def vergleiche(a: list, b: list) -> dict:
    """Vergleicht zwei Zeilenlisten (dicts mit ``betrag``).

    Ergebnis: je Schlüssel ``gleich``, ``verschieden``, ``nur_in_a``, ``nur_in_b``.
    Mehrfache Schlüssel werden als Mehrfachmenge verglichen.
    """
    ga = defaultdict(list)
    gb = defaultdict(list)
    for z in a:
        ga[_schluessel(z)].append(_betrag(z))
    for z in b:
        gb[_schluessel(z)].append(_betrag(z))

    ergebnis = {"gleich": [], "verschieden": [], "nur_in_a": [], "nur_in_b": []}
    for key in sorted(set(ga) | set(gb)):
        if key not in gb:
            ergebnis["nur_in_a"].append(key)
        elif key not in ga:
            ergebnis["nur_in_b"].append(key)
        elif sorted(ga[key]) == sorted(gb[key]):
            ergebnis["gleich"].append(key)
        else:
            ergebnis["verschieden"].append(
                {
                    "schluessel": key,
                    "a": [format(x, "f") for x in sorted(ga[key])],
                    "b": [format(x, "f") for x in sorted(gb[key])],
                }
            )
    return ergebnis
