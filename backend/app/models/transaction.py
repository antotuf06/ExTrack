from datetime import date, datetime

from sqlalchemy import ForeignKey, Index, String, false, text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base
from backend.app.models.enums import (
    DatePrecision,
    Kind,
    TransactionSource,
    TransactionStatus,
    enum_type,
)
from backend.app.models.types import UTCDateTime, utcnow


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        # Source ids are unique per account: two banks can share a source (D24).
        Index(
            "ix_transactions_account_source_external_id",
            "account_id",
            "source",
            "external_id",
            unique=True,
            sqlite_where=text("external_id IS NOT NULL"),
            postgresql_where=text("external_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    booking_date: Mapped[date] = mapped_column(index=True)
    date_precision: Mapped[DatePrecision] = mapped_column(
        enum_type(DatePrecision, "date_precision"),
        default=DatePrecision.DAY,
        server_default=DatePrecision.DAY.value,
    )
    raw_type: Mapped[str | None]
    balance_after_cents: Mapped[int | None]
    value_date: Mapped[date | None]
    amount_cents: Mapped[int]  # negative = outflow
    currency: Mapped[str] = mapped_column(String(3), default="EUR", server_default="EUR")
    description_raw: Mapped[str]  # source text, never modified
    merchant: Mapped[str | None]
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), index=True)
    kind: Mapped[Kind | None] = mapped_column(enum_type(Kind, "kind"))  # null = inherit
    is_transfer: Mapped[bool] = mapped_column(default=False, server_default=false())
    status: Mapped[TransactionStatus] = mapped_column(
        enum_type(TransactionStatus, "transaction_status"),
        default=TransactionStatus.BOOKED,
        server_default=TransactionStatus.BOOKED.value,
    )
    source: Mapped[TransactionSource] = mapped_column(
        enum_type(TransactionSource, "transaction_source")
    )
    external_id: Mapped[str | None]
    # Not unique: identical expenses in the same day/month are legitimate (design §9).
    dedup_hash: Mapped[str] = mapped_column(index=True)
    category_locked: Mapped[bool] = mapped_column(default=False, server_default=false())
    notes: Mapped[str | None]
    import_batch_id: Mapped[int | None] = mapped_column(ForeignKey("import_batches.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
