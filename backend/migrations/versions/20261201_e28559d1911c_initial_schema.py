"""initial schema

Revision ID: e28559d1911c
Revises:
Create Date: 2026-12-01 17:28:29.667736
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e28559d1911c"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Enum types written out here so this migration never changes with the app code.
# The CHECK constraints are named by the "ck" convention of the target metadata.
ACCOUNT_TYPE = sa.Enum(
    "bank", "card", "cash", "broker", name="account_type", native_enum=False, create_constraint=True
)
KIND = sa.Enum("recurring", "extraordinary", name="kind", native_enum=False, create_constraint=True)
TRANSACTION_SOURCE = sa.Enum(
    "excel_import",
    "bank_pdf",
    "bank_csv",
    "open_banking",
    "manual",
    name="transaction_source",
    native_enum=False,
    create_constraint=True,
)
DATE_PRECISION = sa.Enum(
    "day", "month", name="date_precision", native_enum=False, create_constraint=True
)
TRANSACTION_STATUS = sa.Enum(
    "booked", "pending", name="transaction_status", native_enum=False, create_constraint=True
)


def upgrade() -> None:
    accounts = op.create_table(
        "accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("type", ACCOUNT_TYPE, nullable=False),
        sa.Column("institution", sa.String(), nullable=True),
        sa.Column("iban_masked", sa.String(), nullable=True),
        sa.Column("provider_ref", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_accounts")),
        sa.UniqueConstraint("name", name=op.f("uq_accounts_name")),
    )
    categories = op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("parent_id", sa.Integer(), nullable=True),
        sa.Column("default_kind", KIND, nullable=False),
        sa.Column("color", sa.String(), nullable=True),
        sa.Column("icon", sa.String(), nullable=True),
        sa.Column("archived", sa.Boolean(), server_default=sa.text("0"), nullable=False),
        sa.ForeignKeyConstraint(
            ["parent_id"], ["categories.id"], name=op.f("fk_categories_parent_id_categories")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
        sa.UniqueConstraint("name", name=op.f("uq_categories_name")),
    )
    op.create_table(
        "import_batches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", TRANSACTION_SOURCE, nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(), nullable=True),
        sa.Column("file_sha256", sa.String(), nullable=True),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("rows_read", sa.Integer(), server_default="0", nullable=False),
        sa.Column("rows_imported", sa.Integer(), server_default="0", nullable=False),
        sa.Column("rows_duplicate", sa.Integer(), server_default="0", nullable=False),
        sa.Column("rows_skipped", sa.Integer(), server_default="0", nullable=False),
        sa.Column("rows_error", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_log", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("fk_import_batches_account_id_accounts")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_batches")),
    )
    op.create_index(
        op.f("ix_import_batches_file_sha256"), "import_batches", ["file_sha256"], unique=False
    )

    op.create_table(
        "transactions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("booking_date", sa.Date(), nullable=False),
        sa.Column("date_precision", DATE_PRECISION, server_default="day", nullable=False),
        sa.Column("raw_type", sa.String(), nullable=True),
        sa.Column("balance_after_cents", sa.Integer(), nullable=True),
        sa.Column("value_date", sa.Date(), nullable=True),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="EUR", nullable=False),
        sa.Column("description_raw", sa.String(), nullable=False),
        sa.Column("merchant", sa.String(), nullable=True),
        sa.Column("category_id", sa.Integer(), nullable=True),
        sa.Column("kind", KIND, nullable=True),
        sa.Column("is_transfer", sa.Boolean(), server_default=sa.text("0"), nullable=False),
        sa.Column("status", TRANSACTION_STATUS, server_default="booked", nullable=False),
        sa.Column("source", TRANSACTION_SOURCE, nullable=False),
        sa.Column("external_id", sa.String(), nullable=True),
        sa.Column("dedup_hash", sa.String(), nullable=False),
        sa.Column("category_locked", sa.Boolean(), server_default=sa.text("0"), nullable=False),
        sa.Column("notes", sa.String(), nullable=True),
        sa.Column("import_batch_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("fk_transactions_account_id_accounts")
        ),
        sa.ForeignKeyConstraint(
            ["category_id"], ["categories.id"], name=op.f("fk_transactions_category_id_categories")
        ),
        sa.ForeignKeyConstraint(
            ["import_batch_id"],
            ["import_batches.id"],
            name=op.f("fk_transactions_import_batch_id_import_batches"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transactions")),
    )
    op.create_index(
        op.f("ix_transactions_booking_date"), "transactions", ["booking_date"], unique=False
    )
    op.create_index(
        op.f("ix_transactions_category_id"), "transactions", ["category_id"], unique=False
    )
    op.create_index(
        op.f("ix_transactions_dedup_hash"), "transactions", ["dedup_hash"], unique=False
    )
    # Partial unique index: (source, external_id) only when the source provides an id.
    op.create_index(
        "ix_transactions_source_external_id",
        "transactions",
        ["source", "external_id"],
        unique=True,
        sqlite_where=sa.text("external_id IS NOT NULL"),
        postgresql_where=sa.text("external_id IS NOT NULL"),
    )

    # Seed data, written out explicitly (never read from config.yaml).
    op.bulk_insert(
        accounts,
        [
            {"id": 1, "name": "Trade Republic", "type": "bank", "institution": "Trade Republic"},
            {"id": 2, "name": "Intesa Sanpaolo", "type": "bank", "institution": "Intesa Sanpaolo"},
            {"id": 3, "name": "Contanti", "type": "cash", "institution": None},
            {"id": 4, "name": "Altra carta", "type": "card", "institution": None},
        ],
    )
    op.bulk_insert(
        categories,
        [
            {"id": 1, "name": "Casa", "parent_id": None, "default_kind": "recurring"},
            {"id": 2, "name": "Affitto", "parent_id": 1, "default_kind": "recurring"},
            {"id": 3, "name": "Cibo", "parent_id": None, "default_kind": "extraordinary"},
            {"id": 4, "name": "Abbonamenti", "parent_id": None, "default_kind": "recurring"},
            {"id": 5, "name": "Varie", "parent_id": None, "default_kind": "extraordinary"},
            # Excluded from spending stats anyway: these transactions have is_transfer = true.
            {"id": 6, "name": "Investimenti", "parent_id": None, "default_kind": "extraordinary"},
        ],
    )


def downgrade() -> None:
    # Reverse dependency order; indexes are dropped with their tables.
    op.drop_table("transactions")
    op.drop_table("import_batches")
    op.drop_table("categories")
    op.drop_table("accounts")
