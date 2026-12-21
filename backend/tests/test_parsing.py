import json
import time
from decimal import Decimal
from pathlib import Path

import pytest

from backend.app.ingestion.parsing import (
    cents_from_number,
    normalize_text,
    parse_amount_it,
    parse_month_it,
)

# Shared with the frontend parser, so that the two cannot drift apart (D29).
AMOUNTS_FILE = Path(__file__).parent / "fixtures" / "amounts_it.json"
AMOUNTS = json.loads(AMOUNTS_FILE.read_text(encoding="utf-8"))["cases"]
VALID_AMOUNTS = [(c["text"], c["cents"]) for c in AMOUNTS if c["cents"] is not None]
INVALID_AMOUNTS = [c["text"] for c in AMOUNTS if c["cents"] is None]


@pytest.mark.parametrize(("text", "cents"), VALID_AMOUNTS)
def test_amount_text_becomes_exact_cents(text: str, cents: int) -> None:
    result = parse_amount_it(text)
    assert result == cents
    assert type(result) is int


@pytest.mark.parametrize("text", INVALID_AMOUNTS)
def test_invalid_amount_is_rejected_quoting_the_text(text: str) -> None:
    with pytest.raises(ValueError, match="Importo non valido") as error:
        parse_amount_it(text)
    assert f"«{text}»" in str(error.value)


def test_long_text_is_shortened_in_the_error() -> None:
    text = "una descrizione molto lunga finita nella colonna degli importi"
    with pytest.raises(ValueError) as error:
        parse_amount_it(text)
    assert text not in str(error.value)
    assert f"«{text[:40]}…»" in str(error.value)


def test_long_runs_of_spaces_are_rejected_quickly() -> None:
    # Regression: adjacent runs of spaces in the pattern took quadratic time (seconds here).
    start = time.perf_counter()
    for text in ("-" + " " * 10_000 + "x", "€" + " " * 10_000 + "x", "1" + " " * 10_000 + "x"):
        with pytest.raises(ValueError, match="Importo non valido"):
            parse_amount_it(text)
    assert time.perf_counter() - start < 1


@pytest.mark.parametrize(
    ("value", "cents"),
    [
        (12, 1200),
        (0, 0),
        (-3, -300),
        (12.5, 1250),
        (1234.56, 123456),
        (-0.0, 0),
        (Decimal("12.34"), 1234),
        # Binary float noise, as Excel stores it.
        (0.1 + 0.2, 30),
        (12.299999999999999, 1230),
        (1.1 * 3, 330),
    ],
)
def test_numeric_cell_becomes_exact_cents(value: int | float | Decimal, cents: int) -> None:
    result = cents_from_number(value)
    assert result == cents
    assert type(result) is int


@pytest.mark.parametrize("value", [12.345, 50 / 3, 0.001, Decimal("1.005"), 12.30001])
def test_more_than_two_real_decimals_are_rejected(value: float | Decimal) -> None:
    with pytest.raises(ValueError, match="più di due decimali"):
        cents_from_number(value)


@pytest.mark.parametrize(
    "value",
    [True, False, float("nan"), float("inf"), float("-inf"), Decimal("NaN"), "12", "1e3", None],
)
def test_values_that_are_not_amounts_are_rejected(value: object) -> None:
    with pytest.raises(ValueError, match="Importo non valido"):
        cents_from_number(value)


# Literal results on purpose: dedup_hash is stored and depends on them (D26, D29). If one of
# these changes, the hashes already in the database must be recomputed.
@pytest.mark.parametrize(
    ("text", "normalized"),
    [
        ("Esselunga", "esselunga"),
        ("  pane e  latte   ", "pane e latte"),
        ("pane\u00a0e\u202flatte", "pane e latte"),
        ("pane\ne\tlatte", "pane e latte"),
        ("CAFFÈ", "caff\u00e8"),
        ("caffe\u0300", "caff\u00e8"),  # decomposed accent
        ("Caffe'", "caffe'"),
        ("PAGAMENTO POS 12/03 *BAR", "pagamento pos 12/03 *bar"),
        ("", ""),
        ("   ", ""),
    ],
)
def test_normalized_text_is_stable(text: str, normalized: str) -> None:
    assert normalize_text(text) == normalized
    assert normalize_text(normalized) == normalized


def test_accents_and_apostrophes_tell_texts_apart() -> None:
    assert len({normalize_text(t) for t in ("caffe", "caffè", "caffe'")}) == 3


@pytest.mark.parametrize(
    ("name", "month"),
    [
        ("Gennaio", 1),
        ("Febbraio", 2),
        ("Marzo", 3),
        ("Aprile", 4),
        ("Maggio", 5),
        ("Giugno", 6),
        ("Luglio", 7),
        ("Agosto", 8),
        ("Settembre", 9),
        ("Ottobre", 10),
        ("Novembre", 11),
        ("Dicembre", 12),
        ("MARZO", 3),
        ("  marzo\u00a0", 3),
    ],
)
def test_italian_month_name(name: str, month: int) -> None:
    assert parse_month_it(name) == month


# Abbreviations would hide a changed Excel header; the PDF ones come with its parser (D29).
@pytest.mark.parametrize("name", ["", "  ", "March", "gen", "Gen.", "Marzo 2026", "3"])
def test_other_month_names_are_rejected(name: str) -> None:
    with pytest.raises(ValueError, match="Mese non riconosciuto") as error:
        parse_month_it(name)
    assert f"«{name}»" in str(error.value)
