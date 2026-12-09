from datetime import datetime
import uuid

from sqlalchemy import ForeignKey, Index, Integer, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class Resume(Base):
    """An uploaded resume file. The master resume is never modified (PRD 5.2)."""

    __tablename__ = "resumes"
    __table_args__ = (
        Index("uq_resumes_one_master", "user_id", unique=True,
              postgresql_where=text("is_master"), sqlite_where=text("is_master")),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    file_name: Mapped[str] = mapped_column(String(255))
    storage_location: Mapped[str] = mapped_column(String(500))  # path relative to STORAGE_DIR
    file_type: Mapped[str] = mapped_column(String(8))  # pdf | docx
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    is_master: Mapped[bool] = mapped_column(default=False)
    parsed_text: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
