from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base
from backend.app.models.enums import TransactionSource, enum_type
from backend.app.models.types import UTCDateTime, utcnow


class ImportBatch(Base):
    """One import run. Undoing it deletes its transactions and this record (design §7)."""

    __tablename__ = "import_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[TransactionSource] = mapped_column(
        enum_type(TransactionSource, "transaction_source")
    )
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    filename: Mapped[str | None]
    # Not unique: rejecting a re-imported file is service logic (design §9).
    file_sha256: Mapped[str | None] = mapped_column(index=True)
    period_start: Mapped[date | None]
    period_end: Mapped[date | None]
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    rows_read: Mapped[int] = mapped_column(default=0, server_default="0")
    rows_imported: Mapped[int] = mapped_column(default=0, server_default="0")
    rows_duplicate: Mapped[int] = mapped_column(default=0, server_default="0")
    rows_skipped: Mapped[int] = mapped_column(default=0, server_default="0")
    rows_error: Mapped[int] = mapped_column(default=0, server_default="0")
    error_log: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
