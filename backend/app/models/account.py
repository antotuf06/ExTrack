from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base
from backend.app.models.enums import AccountType, enum_type


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Unique: config.yaml refers to accounts by name.
    name: Mapped[str] = mapped_column(unique=True)
    type: Mapped[AccountType] = mapped_column(enum_type(AccountType, "account_type"))
    institution: Mapped[str | None]
    iban_masked: Mapped[str | None]
    provider_ref: Mapped[str | None]
