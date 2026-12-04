from sqlalchemy import ForeignKey, false
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.models.base import Base
from backend.app.models.enums import Kind, enum_type


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))
    default_kind: Mapped[Kind] = mapped_column(enum_type(Kind, "kind"))
    color: Mapped[str | None]
    icon: Mapped[str | None]
    archived: Mapped[bool] = mapped_column(default=False, server_default=false())
