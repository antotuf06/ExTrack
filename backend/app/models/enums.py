"""Domain enums (design §7). The database stores the values, never the member names."""

from enum import StrEnum

from sqlalchemy import Enum


class AccountType(StrEnum):
    BANK = "bank"
    CARD = "card"
    CASH = "cash"
    BROKER = "broker"


class Kind(StrEnum):
    RECURRING = "recurring"
    EXTRAORDINARY = "extraordinary"


class DatePrecision(StrEnum):
    DAY = "day"
    MONTH = "month"


class TransactionStatus(StrEnum):
    BOOKED = "booked"
    PENDING = "pending"


class TransactionSource(StrEnum):
    EXCEL_IMPORT = "excel_import"
    BANK_PDF = "bank_pdf"
    BANK_CSV = "bank_csv"
    OPEN_BANKING = "open_banking"
    MANUAL = "manual"


def enum_type(enum_cls: type[StrEnum], name: str) -> Enum:
    """Non-native enum stored as its values, guarded by a named CHECK constraint.

    The explicit ``name`` is required: the "ck" naming convention uses it.
    """
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )
