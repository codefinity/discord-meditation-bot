"""SQLAlchemy models for the write side, mapped onto the tables in sqlite/dbscript.sql.

dbscript.sql creates the tables and their constraints; these models only map
their columns, so that the repository can work with rows as objects. Keep the
two in step: tests/test_sqlalchemy_repository.py writes through these models
and reads back with plain SQL.
"""

from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import BigInteger, Boolean, DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from bot.core.domain.channel_lock import TargetKind
from bot.core.domain.meditation import SessionStatus


class UtcDateTime(TypeDecorator[datetime]):
    """A UTC time, stored without its time zone (see dbscript.sql), and read back as UTC."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("times must be timezone-aware")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return value.replace(tzinfo=UTC) if value is not None else None


def _text_enum[E: StrEnum](enum: type[E], length: int) -> Enum:
    """Store an enum as its value ('in_progress'), as dbscript.sql's CHECKs expect, not its name."""
    return Enum(
        enum,
        native_enum=False,
        create_constraint=False,
        length=length,
        values_callable=lambda members: [member.value for member in members],
    )


class Base(DeclarativeBase):
    pass


class SessionRow(Base):
    __tablename__ = "meditation_sessions"

    session_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    channel_id: Mapped[int] = mapped_column(BigInteger)
    moderator_id: Mapped[int] = mapped_column(BigInteger)
    duration_minutes: Mapped[int] = mapped_column(Integer)
    status: Mapped[SessionStatus] = mapped_column(_text_enum(SessionStatus, 16))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    starts_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    ended_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    ended_by: Mapped[int | None] = mapped_column(BigInteger)

    # Loaded with the session, in a second query, because the repository
    # returns sessions with their lock.
    lock_permissions: Mapped[list["LockPermissionRow"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="selectin",
        order_by="LockPermissionRow.target_id",
    )


class LockPermissionRow(Base):
    __tablename__ = "channel_lock_permissions"

    session_id: Mapped[str] = mapped_column(
        ForeignKey("meditation_sessions.session_id", ondelete="CASCADE"), primary_key=True
    )
    target_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    target_kind: Mapped[TargetKind] = mapped_column(_text_enum(TargetKind, 8))
    previous_connect: Mapped[bool | None] = mapped_column(Boolean(create_constraint=False))

    session: Mapped["SessionRow"] = relationship(back_populates="lock_permissions")
