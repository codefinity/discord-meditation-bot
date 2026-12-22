"""The read side: SqliteMeditationReadStore reads, with plain SQL, what the write side wrote."""

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from bot.adapters.driven.sqlalchemy.meditation_repository import SqlAlchemyMeditationRepository
from bot.adapters.driven.sqlite.meditation_read_store import SqliteMeditationReadStore
from bot.adapters.driven.sqlite.schema import create_schema
from bot.core.domain.channel_lock import ChannelLock
from bot.core.domain.meditation import SessionStatus, new_session
from bot.core.ports.driven.meditation_read_store import MeditationRecord

NOW = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)
SESSION = new_session(
    session_id="a" * 32,
    guild_id=1234567890123456789,
    channel_id=2234567890123456789,
    moderator_id=3234567890123456789,
    duration_minutes=60,
    now=NOW,
)


def test_the_read_side_sees_each_change_the_write_side_makes(tmp_path):
    path = tmp_path / "bot.db"
    ended_at = NOW + timedelta(minutes=61)

    async def scenario():
        await create_schema(path)
        repository = SqlAlchemyMeditationRepository.open(path)
        read_store = await SqliteMeditationReadStore.open(path)
        try:
            seen = []
            await repository.add(SESSION)
            seen.append(await read_store.get(SESSION.session_id))
            await repository.start_countdown(SESSION.session_id, NOW + timedelta(minutes=2, seconds=30))  # pressed at 2:00
            seen.append(await read_store.get(SESSION.session_id))
            await repository.begin(SESSION.session_id, ChannelLock(previous=()))
            seen.append(await read_store.get(SESSION.session_id))
            await repository.end(
                SESSION.session_id, status=SessionStatus.STOPPED, ended_at=ended_at, ended_by=7
            )
            seen.append(await read_store.get(SESSION.session_id))
            return seen
        finally:
            await read_store.close()
            await repository.close()

    waiting, preparing, in_progress, stopped = asyncio.run(scenario())

    assert waiting == MeditationRecord(
        session_id=SESSION.session_id,
        guild_id=SESSION.guild_id,
        channel_id=SESSION.channel_id,
        moderator_id=SESSION.moderator_id,
        duration_minutes=60,
        status=SessionStatus.WAITING,
        created_at=NOW,
        starts_at=None,
        ended_at=None,
        ended_by=None,
    )
    assert waiting.created_at.tzinfo is UTC
    assert (preparing.status, preparing.starts_at) == (SessionStatus.PREPARING, NOW + timedelta(minutes=2, seconds=30))
    assert in_progress.status is SessionStatus.IN_PROGRESS
    assert (stopped.status, stopped.ended_at, stopped.ended_by) == (SessionStatus.STOPPED, ended_at, 7)
    assert stopped.starts_at.tzinfo is UTC


def test_an_unknown_session_reads_as_none(tmp_path):
    async def scenario():
        await create_schema(tmp_path / "bot.db")
        read_store = await SqliteMeditationReadStore.open(tmp_path / "bot.db")
        try:
            return await read_store.get("0" * 32)
        finally:
            await read_store.close()

    assert asyncio.run(scenario()) is None


def test_the_read_side_cannot_write(tmp_path):
    async def scenario():
        await create_schema(tmp_path / "bot.db")
        read_store = await SqliteMeditationReadStore.open(tmp_path / "bot.db")
        try:
            await read_store._db.execute("DELETE FROM meditation_sessions")
        finally:
            await read_store.close()

    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        asyncio.run(scenario())
