"""K1: Beträge lesen."""
from decimal import Decimal

import pytest

from haushaltsdaten.zahlen import lies_betrag


@pytest.mark.parametrize(
    "text, erwartet",
    [
        ("1.234,56", Decimal("1234.56")),
        ("-1.234", Decimal("-1234")),
        ("1.234-", Decimal("-1234")),
        ("0,00", Decimal("0.00")),
        ("1234.5", Decimal("1234.5")),
        ("0.0", Decimal("0.0")),
        ("-2905564.0", Decimal("-2905564.0")),
        ("-2.742.422,78", Decimal("-2742422.78")),
        ("258.986.127-", Decimal("-258986127")),
        ("1234", Decimal("1234")),
        ("12,345", Decimal("12.345")),
        ("\u22121.000,50", Decimal("-1000.50")),
        ("  -5,00  ", Decimal("-5.00")),
    ],
)
def test_gueltige_formate(text, erwartet):
    wert = lies_betrag(text)
    assert isinstance(wert, Decimal)
    assert wert == erwartet


@pytest.mark.parametrize("text", ["12.34.5", "1,2,3", "", "   ", "-", "1 234,56", "1,234.56", "--5", "abc"])
def test_muell_wirft_valueerror(text):
    with pytest.raises(ValueError):
        lies_betrag(text)
