"""The write side: SqlAlchemyMeditationRepository against a real SQLite file made from dbscript.sql."""

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta, timezone

import pytest

from bot.adapters.driven.sqlalchemy.meditation_repository import SqlAlchemyMeditationRepository
from bot.adapters.driven.sqlite.schema import create_schema
from bot.core.domain.channel_lock import ChannelLock, ConnectPermission, TargetKind
from bot.core.domain.errors import MeditationAlreadyRunning
from bot.core.domain.meditation import SessionStatus, new_session

NOW = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)
STARTS_AT = NOW + timedelta(seconds=30)  # Start pressed at once
SESSION = new_session(
    session_id="a" * 32,
    guild_id=1234567890123456789,  # a realistic 19-digit Discord ID
    channel_id=2234567890123456789,
    moderator_id=3234567890123456789,
    duration_minutes=45,
    now=NOW,
)
LOCK = ChannelLock(
    previous=(
        ConnectPermission(SESSION.guild_id, TargetKind.EVERYONE, None),
        ConnectPermission(60, TargetKind.ROLE, True),
        ConnectPermission(SESSION.moderator_id, TargetKind.MEMBER, False),
    )
)


def with_repository(path, work):
    async def scenario():
        await create_schema(path)
        repository = SqlAlchemyMeditationRepository.open(path)
        try:
            return await work(repository)
        finally:
            await repository.close()

    return asyncio.run(scenario())


def rows(path, sql):
    with sqlite3.connect(path) as db:
        return db.execute(sql).fetchall()


def test_a_session_is_saved_and_read_back_as_it_was(tmp_path):
    async def work(repository):
        await repository.add(SESSION)
        return await repository.get(SESSION.session_id), await repository.get("0" * 32)

    saved, unknown = with_repository(tmp_path / "bot.db", work)

    assert saved == SESSION
    assert saved.created_at.tzinfo is UTC
    assert unknown is None


def test_times_are_stored_in_utc_as_the_schema_says(tmp_path):
    path = tmp_path / "bot.db"
    # The same moment, in another time zone.
    elsewhere = SESSION.created_at.astimezone(timezone(timedelta(hours=-7)))

    async def work(repository):
        await repository.add(new_session(**{**_fields(SESSION), "now": elsewhere}))
        await repository.start_countdown(SESSION.session_id, STARTS_AT.astimezone(elsewhere.tzinfo))

    with_repository(path, work)

    assert rows(path, "SELECT created_at, starts_at FROM meditation_sessions") == [
        ("2026-12-22 18:00:00.000000", "2026-12-22 18:00:30.000000")
    ]


def test_a_server_has_one_open_session_at_a_time(tmp_path):
    other_channel = new_session(**{**_fields(SESSION), "session_id": "b" * 32, "channel_id": 42})

    async def work(repository):
        await repository.add(SESSION)
        with pytest.raises(MeditationAlreadyRunning) as refused:
            await repository.add(other_channel)
        await repository.end(SESSION.session_id, status=SessionStatus.EXPIRED, ended_at=NOW)
        await repository.add(other_channel)  # fine once the first has ended
        return refused.value.channel_id, await repository.get_open_in_guild(SESSION.guild_id)

    channel_id, open_session = with_repository(tmp_path / "bot.db", work)

    assert channel_id == SESSION.channel_id
    assert open_session == other_channel


def test_start_countdown_records_when_it_begins_and_works_only_while_waiting(tmp_path):
    async def work(repository):
        await repository.add(SESSION)
        first = await repository.start_countdown(SESSION.session_id, STARTS_AT)
        second = await repository.start_countdown(SESSION.session_id, STARTS_AT + timedelta(minutes=1))
        return first, second, await repository.get(SESSION.session_id)

    first, second, session = with_repository(tmp_path / "bot.db", work)

    assert (first, second) == (True, False)
    assert session.status is SessionStatus.PREPARING
    assert session.starts_at == STARTS_AT  # The second press changed nothing.


def test_start_countdown_does_nothing_once_the_session_has_ended(tmp_path):
    async def work(repository):
        await repository.add(SESSION)
        await repository.end(SESSION.session_id, status=SessionStatus.EXPIRED, ended_at=NOW)
        return await repository.start_countdown(SESSION.session_id, STARTS_AT), await repository.get(SESSION.session_id)

    started, session = with_repository(tmp_path / "bot.db", work)

    assert started is False
    assert (session.status, session.starts_at) == (SessionStatus.EXPIRED, None)


def test_the_lock_is_saved_only_while_preparing(tmp_path):
    async def work(repository):
        await repository.add(SESSION)
        waiting = await repository.save_lock(SESSION.session_id, LOCK)  # Start not pressed yet
        await repository.start_countdown(SESSION.session_id, STARTS_AT)
        preparing = await repository.save_lock(SESSION.session_id, LOCK)
        return waiting, preparing, await repository.get(SESSION.session_id)

    waiting, preparing, session = with_repository(tmp_path / "bot.db", work)

    assert (waiting, preparing) == (False, True)
    assert session.status is SessionStatus.PREPARING  # The meditation has not begun yet.
    assert set(session.lock.previous) == set(LOCK.previous)


def test_a_session_that_ended_during_the_preparation_saves_no_lock(tmp_path):
    async def work(repository):
        await repository.add(SESSION)
        await repository.start_countdown(SESSION.session_id, STARTS_AT)
        await repository.end(SESSION.session_id, status=SessionStatus.STOPPED, ended_at=NOW, ended_by=7)
        return await repository.save_lock(SESSION.session_id, LOCK), await repository.get(SESSION.session_id)

    saved, session = with_repository(tmp_path / "bot.db", work)

    assert saved is False
    assert session.lock is None


def test_begin_works_only_while_preparing_and_keeps_the_lock(tmp_path):
    async def work(repository):
        await repository.add(SESSION)
        waiting = await repository.begin(SESSION.session_id)  # Start not pressed yet
        await repository.start_countdown(SESSION.session_id, STARTS_AT)
        await repository.save_lock(SESSION.session_id, LOCK)
        first = await repository.begin(SESSION.session_id)
        second = await repository.begin(SESSION.session_id)
        return waiting, first, second, await repository.get(SESSION.session_id)

    waiting, first, second, session = with_repository(tmp_path / "bot.db", work)

    assert (waiting, first, second) == (False, True, False)
    assert session.status is SessionStatus.IN_PROGRESS
    assert set(session.lock.previous) == set(LOCK.previous)


def test_end_works_once_and_keeps_the_lock_until_it_is_released(tmp_path):
    ended_at = NOW + timedelta(minutes=10)

    async def work(repository):
        await repository.add(SESSION)
        await repository.start_countdown(SESSION.session_id, STARTS_AT)
        await repository.save_lock(SESSION.session_id, LOCK)
        await repository.begin(SESSION.session_id)
        first = await repository.end(
            SESSION.session_id, status=SessionStatus.STOPPED, ended_at=ended_at, ended_by=7
        )
        second = await repository.end(SESSION.session_id, status=SessionStatus.COMPLETED, ended_at=NOW)
        ended = await repository.get(SESSION.session_id)
        unfinished = await repository.list_unfinished()
        await repository.release_lock(SESSION.session_id)
        return first, second, ended, unfinished, await repository.list_unfinished()

    first, second, ended, unfinished, after_release = with_repository(tmp_path / "bot.db", work)

    assert (first, second) == (True, False)
    assert (ended.status, ended.ended_at, ended.ended_by) == (SessionStatus.STOPPED, ended_at, 7)
    assert ended.lock is not None
    assert [s.session_id for s in unfinished] == [SESSION.session_id]  # still locked
    assert after_release == []


def test_end_only_while_ends_a_session_only_in_that_status(tmp_path):
    async def work(repository):
        await repository.add(SESSION)
        other = await repository.end(
            SESSION.session_id, status=SessionStatus.EXPIRED, ended_at=NOW, only_while=SessionStatus.PREPARING
        )
        still_open = await repository.get(SESSION.session_id)
        same = await repository.end(
            SESSION.session_id, status=SessionStatus.EXPIRED, ended_at=NOW, only_while=SessionStatus.WAITING
        )
        return other, still_open, same, await repository.get(SESSION.session_id)

    other, still_open, same, ended = with_repository(tmp_path / "bot.db", work)

    assert (other, same) == (False, True)
    assert still_open.status is SessionStatus.WAITING
    assert ended.status is SessionStatus.EXPIRED


def test_open_sessions_are_found_by_server_and_by_channel(tmp_path):
    async def work(repository):
        await repository.add(SESSION)
        found = (
            await repository.get_open_in_guild(SESSION.guild_id),
            await repository.get_open_in_channel(SESSION.channel_id),
            await repository.get_open_in_channel(42),
            await repository.list_unfinished(),
        )
        await repository.end(SESSION.session_id, status=SessionStatus.ABANDONED, ended_at=NOW)
        gone = await repository.get_open_in_channel(SESSION.channel_id)
        return found, gone

    (by_guild, by_channel, elsewhere, unfinished), gone = with_repository(tmp_path / "bot.db", work)

    assert by_guild == by_channel == SESSION
    assert elsewhere is None
    assert unfinished == [SESSION]
    assert gone is None


def test_the_schema_refuses_a_length_that_is_not_on_offer(tmp_path):
    path = tmp_path / "bot.db"
    with_repository(path, lambda repository: asyncio.sleep(0))

    with pytest.raises(sqlite3.IntegrityError), sqlite3.connect(path) as db:
        db.execute(
            "INSERT INTO meditation_sessions"
            " (session_id, guild_id, channel_id, moderator_id, duration_minutes, status, created_at, starts_at)"
            " VALUES ('x', 1, 2, 3, 25, 'preparing', '2026-01-01', '2026-01-01')"
        )


@pytest.mark.parametrize(
    ("status", "starts_at", "ended_at"),
    [
        ("waiting", "2026-01-01 00:00:30", None),  # Start not pressed, so it has no start
        ("expired", "2026-01-01 00:00:30", "2026-01-01 00:10:00"),
        ("preparing", None, None),  # Start pressed, so it has one
        ("completed", None, "2026-01-01 00:20:00"),
        ("waiting", None, "2026-01-01 00:10:00"),  # open, so not ended
    ],
)
def test_the_schema_refuses_a_start_that_does_not_fit_the_status(tmp_path, status, starts_at, ended_at):
    path = tmp_path / "bot.db"
    with_repository(path, lambda repository: asyncio.sleep(0))

    with pytest.raises(sqlite3.IntegrityError), sqlite3.connect(path) as db:
        db.execute(
            "INSERT INTO meditation_sessions"
            " (session_id, guild_id, channel_id, moderator_id, duration_minutes, status, created_at, starts_at,"
            "  ended_at)"
            " VALUES ('x', 1, 2, 3, 20, ?, '2026-01-01', ?, ?)",
            (status, starts_at, ended_at),
        )


def test_creating_the_schema_again_keeps_the_rows(tmp_path):
    path = tmp_path / "bot.db"
    with_repository(path, lambda repository: repository.add(SESSION))
    with_repository(path, lambda repository: asyncio.sleep(0))

    assert len(rows(path, "SELECT * FROM meditation_sessions")) == 1


def test_lock_rows_go_with_their_session(tmp_path):
    path = tmp_path / "bot.db"

    async def work(repository):
        await repository.add(SESSION)
        await repository.start_countdown(SESSION.session_id, STARTS_AT)
        await repository.save_lock(SESSION.session_id, LOCK)
        await repository.begin(SESSION.session_id)

    with_repository(path, work)

    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("DELETE FROM meditation_sessions")
        assert db.execute("SELECT COUNT(*) FROM channel_lock_permissions").fetchone() == (0,)


def _fields(session) -> dict:
    return dict(
        session_id=session.session_id,
        guild_id=session.guild_id,
        channel_id=session.channel_id,
        moderator_id=session.moderator_id,
        duration_minutes=session.duration_minutes,
        now=session.created_at,
    )
