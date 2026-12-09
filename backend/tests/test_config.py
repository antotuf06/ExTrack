from datetime import date

import pytest
from pydantic import ValidationError

from backend.app.config import Settings


def test_default_cutoff_is_first_of_month(monkeypatch) -> None:
    monkeypatch.delenv("CUTOFF_DATE", raising=False)
    assert Settings(_env_file=None).cutoff_date.day == 1


def test_cutoff_first_of_month_accepted(monkeypatch) -> None:
    monkeypatch.setenv("CUTOFF_DATE", "2027-03-01")
    assert Settings(_env_file=None).cutoff_date == date(2027, 3, 1)


@pytest.mark.parametrize("value", ["2027-03-15", "2026-08-31", "2027-01-02"])
def test_cutoff_not_first_of_month_rejected(monkeypatch, value: str) -> None:
    monkeypatch.setenv("CUTOFF_DATE", value)
    with pytest.raises(ValidationError, match="primo giorno di un mese"):
        Settings(_env_file=None)
