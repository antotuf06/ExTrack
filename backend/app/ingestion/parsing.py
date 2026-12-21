"""Italian amounts and text to domain values (design D29). Amounts never go through float.

Error messages are in Italian because they end up in the dry run report. They quote the
text received, which may hold a description or an IBAN: never log them. This module logs
nothing.
"""

import re
import unicodedata
from decimal import Decimal

_MAX_QUOTED = 40
_MAX_CENTS_NOISE = Decimal("0.0001")  # 0.000001 euros: float noise, not a real decimal

_SIGN = "[+\\-\u2212]"  # \u2212 is the typographic minus sign
_AMOUNT = re.compile(
    rf"""
    # Each run of spaces follows a sign or a symbol: two adjacent runs would be quadratic.
    (?: (?: (?P<sign>{_SIGN}) \s* )? (?: € \s* )? | € \s* (?P<sign_after_symbol>{_SIGN}) \s* )
    (?:
        # A dot is a decimal separator only when it is the only separator.
        (?P<dot_units>[0-9]+) \. (?P<dot_decimals>[0-9]{{1,2}})
      | (?P<units>[1-9][0-9]{{0,2}} (?:\.[0-9]{{3}})+ | [0-9]+) (?: , (?P<decimals>[0-9]{{1,2}}) )?
    )
    (?: \s* € )?
    """,
    re.VERBOSE,
)
_MONTHS = (
    "gennaio",
    "febbraio",
    "marzo",
    "aprile",
    "maggio",
    "giugno",
    "luglio",
    "agosto",
    "settembre",
    "ottobre",
    "novembre",
    "dicembre",
)


def _quote(text: str) -> str:
    return f"«{text[:_MAX_QUOTED]}…»" if len(text) > _MAX_QUOTED else f"«{text}»"


def parse_amount_it(text: str) -> int:
    """Convert an amount written in Italian format to integer cents.

    Decimals may follow a comma or, when it is the only separator, a dot. Three digits
    after a dot are always a thousands group.

    Accepted: "1.234,56", "1234,56", "12.50" (1250), "1.234" (123400), "€ 12", "12 €",
    "-3,5", "-€ 12", "€ -12". Spaces are allowed only at the edges and around the sign
    and the symbol, including U+00A0 and U+202F.

    Rejected with ValueError: "", "abc", "1,234.56", "12,345", "1.2345,00", "1 234,56",
    ",50", "12,50-", "(12,50)", "12,50 EUR".
    """
    match = _AMOUNT.fullmatch(text.strip())
    if match is None or text.count("€") > 1:
        raise ValueError(f"Importo non valido: {_quote(text)} (formato atteso: 1.234,56)")
    units = match["dot_units"] or match["units"].replace(".", "")
    decimals = match["dot_decimals"] or match["decimals"] or ""
    cents = int(units) * 100 + int(decimals.ljust(2, "0"))
    is_negative = (match["sign"] or match["sign_after_symbol"]) in ("-", "\u2212")
    return -cents if is_negative else cents


def cents_from_number(value: int | float | Decimal) -> int:
    """Convert a numeric cell to integer cents. openpyxl returns floats for decimal cells.

    Accepted: 12 (1200), 12.5 (1250), 12.299999999999999 (1230, binary float noise).

    Rejected with ValueError: 12.345 and 50 / 3 (more than two real decimals, D29),
    booleans, NaN, infinity and any other type (text goes to parse_amount_it).
    """
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
        raise ValueError(f"Importo non valido: «{value}»")
    amount = Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
    if not amount.is_finite():
        raise ValueError(f"Importo non valido: «{value}»")
    exact_cents = amount * 100
    cents = exact_cents.to_integral_value()
    if abs(exact_cents - cents) > _MAX_CENTS_NOISE:
        raise ValueError(f"Importo con più di due decimali: «{value}»")
    return int(cents)


def normalize_text(text: str) -> str:
    """Text used to compare descriptions: lower case, single spaces, no outer spaces.

    "  CAFFÈ\\u00a0Roma " and "caffè roma" are equal; "caffe", "caffè" and "caffe'" are not.
    Never use it to change ``description_raw``.

    ``dedup_hash`` is stored and computed on this result (D26): changing what this function
    returns requires recomputing the hashes in the database, or a reimport creates duplicates.
    Looser matching for the rules must be built on top of it, not here (D29).
    """
    folded = unicodedata.normalize("NFC", text).casefold()
    return " ".join(unicodedata.normalize("NFC", folded).split())


def parse_month_it(name: str) -> int:
    """Convert a full Italian month name to its number, ignoring case and outer spaces.

    Accepted: "Gennaio" (1), " DICEMBRE " (12).

    Rejected with ValueError: "", "gen", "March", "Marzo 2026".
    """
    try:
        return _MONTHS.index(normalize_text(name)) + 1
    except ValueError:
        raise ValueError(f"Mese non riconosciuto: {_quote(name)}") from None
