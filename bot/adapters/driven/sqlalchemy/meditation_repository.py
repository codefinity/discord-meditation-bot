"""Stores meditation sessions with SQLAlchemy (driven adapter for the MeditationRepository port).

This is the write side. The read side (adapters/driven/sqlite) reads the same
tables with plain SQL. Changes of state (start_countdown, save_lock, begin, end) are conditional
UPDATE statements, so two callers racing to end a session cannot both
succeed, and only one of them goes on to unlock its channel.
"""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Self, cast

from sqlalchemy import URL, CursorResult, Select, delete, event, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from bot.adapters.driven.sqlalchemy.models import LockPermissionRow, SessionRow
from bot.core.domain.channel_lock import ChannelLock, ConnectPermission
from bot.core.domain.errors import MeditationAlreadyRunning
from bot.core.domain.meditation import MeditationSession, SessionStatus
from bot.core.ports.driven.meditation_repository import MeditationRepository


class SqlAlchemyMeditationRepository(MeditationRepository):
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        # Sessions are returned as domain objects, so rows need not stay
        # loaded after a commit.
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)

    @classmethod
    def open(cls, path: Path | str) -> Self:
        """Use the SQLite database file, which create_schema must already have created."""
        engine = create_async_engine(URL.create("sqlite+aiosqlite", database=str(path)))
        event.listen(engine.sync_engine, "connect", _enforce_foreign_keys)
        return cls(engine)

    async def close(self) -> None:
        await self._engine.dispose()

    async def add(self, session: MeditationSession) -> None:
        try:
            async with self._sessions.begin() as db:
                db.add(_to_row(session))
        except IntegrityError:
            # The unique index on open sessions per server: another session
            # was started in the server since the use case checked.
            running = await self.get_open_in_guild(session.guild_id)
            if running is None:
                raise
            raise MeditationAlreadyRunning(running.channel_id) from None

    async def get(self, session_id: str) -> MeditationSession | None:
        async with self._sessions() as db:
            row = await db.get(SessionRow, session_id)
            return _to_session(row) if row is not None else None

    async def get_open_in_guild(self, guild_id: int) -> MeditationSession | None:
        # Uses the partial unique index ix_meditation_sessions_open_guild_id.
        return await self._first(
            select(SessionRow).where(SessionRow.guild_id == guild_id, SessionRow.ended_at.is_(None))
        )

    async def get_open_in_channel(self, channel_id: int) -> MeditationSession | None:
        return await self._first(
            select(SessionRow).where(
                SessionRow.channel_id == channel_id, SessionRow.ended_at.is_(None)
            )
        )

    async def list_unfinished(self) -> list[MeditationSession]:
        rows = await self._all(
            select(SessionRow)
            .where(or_(SessionRow.ended_at.is_(None), SessionRow.lock_permissions.any()))
            .order_by(SessionRow.created_at)
        )
        return [_to_session(row) for row in rows]

    async def start_countdown(self, session_id: str, starts_at: datetime) -> bool:
        async with self._sessions.begin() as db:
            result = await db.execute(
                update(SessionRow)
                .where(
                    SessionRow.session_id == session_id,
                    SessionRow.status == SessionStatus.WAITING,
                )
                .values(status=SessionStatus.PREPARING, starts_at=starts_at)
                .execution_options(synchronize_session=False)
            )
        return _rowcount(result) == 1

    async def save_lock(self, session_id: str, lock: ChannelLock) -> bool:
        async with self._sessions.begin() as db:
            # An UPDATE that changes nothing: it finds whether the session is
            # still preparing, and takes SQLite's write lock until the rows are
            # added, so the session cannot end in between.
            result = await db.execute(
                update(SessionRow)
                .where(
                    SessionRow.session_id == session_id,
                    SessionRow.status == SessionStatus.PREPARING,
                )
                .values(status=SessionStatus.PREPARING)
                .execution_options(synchronize_session=False)
            )
            if _rowcount(result) != 1:
                return False
            db.add_all(
                LockPermissionRow(
                    session_id=session_id,
                    target_id=permission.target_id,
                    target_kind=permission.kind,
                    previous_connect=permission.connect,
                )
                for permission in lock.previous
            )
        return True

    async def begin(self, session_id: str) -> bool:
        async with self._sessions.begin() as db:
            result = await db.execute(
                update(SessionRow)
                .where(
                    SessionRow.session_id == session_id,
                    SessionRow.status == SessionStatus.PREPARING,
                )
                .values(status=SessionStatus.IN_PROGRESS)
                .execution_options(synchronize_session=False)
            )
        return _rowcount(result) == 1

    async def end(
        self,
        session_id: str,
        *,
        status: SessionStatus,
        ended_at: datetime,
        ended_by: int | None = None,
        only_while: SessionStatus | None = None,
    ) -> bool:
        if status.is_open:
            raise ValueError(f"{status} is not a way for a session to end")
        statement = update(SessionRow).where(SessionRow.session_id == session_id, SessionRow.ended_at.is_(None))
        if only_while is not None:
            statement = statement.where(SessionRow.status == only_while)
        async with self._sessions.begin() as db:
            result = await db.execute(
                statement
                .values(status=status, ended_at=ended_at, ended_by=ended_by)
                .execution_options(synchronize_session=False)
            )
        return _rowcount(result) == 1

    async def release_lock(self, session_id: str) -> None:
        async with self._sessions.begin() as db:
            await db.execute(
                delete(LockPermissionRow)
                .where(LockPermissionRow.session_id == session_id)
                .execution_options(synchronize_session=False)
            )

    async def _first(self, statement: Select[tuple[SessionRow]]) -> MeditationSession | None:
        rows = await self._all(statement.limit(1))
        return _to_session(rows[0]) if rows else None

    async def _all(self, statement: Select[tuple[SessionRow]]) -> Sequence[SessionRow]:
        async with self._sessions() as db:
            return (await db.scalars(statement)).all()


def _to_row(session: MeditationSession) -> SessionRow:
    return SessionRow(
        session_id=session.session_id,
        guild_id=session.guild_id,
        channel_id=session.channel_id,
        moderator_id=session.moderator_id,
        duration_minutes=session.duration_minutes,
        status=session.status,
        created_at=session.created_at,
        starts_at=session.starts_at,
        ended_at=session.ended_at,
        ended_by=session.ended_by,
        lock_permissions=[
            LockPermissionRow(
                target_id=permission.target_id,
                target_kind=permission.kind,
                previous_connect=permission.connect,
            )
            for permission in (session.lock.previous if session.lock is not None else ())
        ],
    )


def _to_session(row: SessionRow) -> MeditationSession:
    lock = None
    if row.lock_permissions:
        lock = ChannelLock(
            previous=tuple(
                ConnectPermission(
                    target_id=permission.target_id,
                    kind=permission.target_kind,
                    connect=permission.previous_connect,
                )
                for permission in row.lock_permissions
            )
        )
    return MeditationSession(
        session_id=row.session_id,
        guild_id=row.guild_id,
        channel_id=row.channel_id,
        moderator_id=row.moderator_id,
        duration_minutes=row.duration_minutes,
        created_at=row.created_at,
        starts_at=row.starts_at,
        status=row.status,
        ended_at=row.ended_at,
        ended_by=row.ended_by,
        lock=lock,
    )


def _rowcount(result: Any) -> int:
    """How many rows an UPDATE changed."""
    return cast(CursorResult[Any], result).rowcount


def _enforce_foreign_keys(dbapi_connection: Any, _: Any) -> None:
    """SQLite ignores foreign keys, and so ON DELETE CASCADE, unless each connection turns them on."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.close()
