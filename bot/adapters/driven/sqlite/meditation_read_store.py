"""Reads meditation sessions with plain SQL (driven adapter for the MeditationReadStore port).

This is the read side. It has its own connection, which refuses to write
(PRAGMA query_only), and reads the tables that the write side
(adapters/driven/sqlalchemy) fills in.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Self

import aiosqlite

from bot.core.domain.meditation import SessionStatus
from bot.core.ports.driven.meditation_read_store import MeditationReadStore, MeditationRecord

_GET_SESSION = """
    SELECT session_id, guild_id, channel_id, moderator_id, duration_minutes,
           status, created_at, starts_at, ended_at, ended_by
      FROM meditation_sessions
     WHERE session_id = ?
"""


class SqliteMeditationReadStore(MeditationReadStore):
    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._db = connection

    @classmethod
    async def open(cls, path: Path | str) -> Self:
        """Open the database file, which create_schema must already have created."""
        connection = await aiosqlite.connect(path)
        try:
            await connection.execute("PRAGMA query_only = ON")
        except BaseException:
            await connection.close()
            raise
        return cls(connection)

    async def close(self) -> None:
        await self._db.close()

    async def get(self, session_id: str) -> MeditationRecord | None:
        async with self._db.execute(_GET_SESSION, (session_id,)) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return None
        (
            session_id,
            guild_id,
            channel_id,
            moderator_id,
            duration_minutes,
            status,
            created_at,
            starts_at,
            ended_at,
            ended_by,
        ) = row
        return MeditationRecord(
            session_id=session_id,
            guild_id=guild_id,
            channel_id=channel_id,
            moderator_id=moderator_id,
            duration_minutes=duration_minutes,
            status=SessionStatus(status),
            created_at=_utc(created_at),
            starts_at=_utc(starts_at) if starts_at is not None else None,
            ended_at=_utc(ended_at) if ended_at is not None else None,
            ended_by=ended_by,
        )


def _utc(stored: str) -> datetime:
    """Read a time the write side stored: UTC, as text without a time zone (see dbscript.sql)."""
    return datetime.fromisoformat(stored).replace(tzinfo=UTC)
