"""create_schema: a new database, and a database made by the first version of dbscript.sql brought up to date."""

import asyncio
import sqlite3
from datetime import UTC, datetime

import pytest

from bot.adapters.driven.sqlalchemy.meditation_repository import SqlAlchemyMeditationRepository
from bot.adapters.driven.sqlite.schema import SCHEMA_VERSION, create_schema
from bot.core.domain.errors import MeditationAlreadyRunning
from bot.core.domain.meditation import SessionStatus, new_session

# The tables as the first version of dbscript.sql made them, before Start.
VERSION_1 = """
CREATE TABLE meditation_sessions (
    session_id        VARCHAR(32) NOT NULL PRIMARY KEY,
    guild_id          BIGINT      NOT NULL,
    channel_id        BIGINT      NOT NULL,
    moderator_id      BIGINT      NOT NULL,
    duration_minutes  INTEGER     NOT NULL CHECK (duration_minutes IN (20, 30, 45, 60)),
    status            VARCHAR(16) NOT NULL CHECK (status IN (
                          'preparing', 'in_progress',
                          'completed', 'stopped', 'abandoned', 'interrupted')),
    created_at        TIMESTAMP   NOT NULL,
    starts_at         TIMESTAMP   NOT NULL,
    ended_at          TIMESTAMP,
    ended_by          BIGINT,
    CHECK (starts_at >= created_at),
    CHECK (ended_at IS NULL OR ended_at >= created_at),
    CHECK ((ended_at IS NULL) = (status IN ('preparing', 'in_progress')))
);
CREATE UNIQUE INDEX ix_meditation_sessions_open_guild_id
    ON meditation_sessions (guild_id)
    WHERE ended_at IS NULL;
CREATE TABLE channel_lock_permissions (
    session_id        VARCHAR(32) NOT NULL
                          REFERENCES meditation_sessions (session_id) ON DELETE CASCADE,
    target_id         BIGINT      NOT NULL,
    target_kind       VARCHAR(8)  NOT NULL CHECK (target_kind IN ('everyone', 'role', 'member')),
    previous_connect  BOOLEAN,
    PRIMARY KEY (session_id, target_id)
);
INSERT INTO meditation_sessions VALUES
    ('a', 1, 10, 100, 20, 'completed', '2026-12-01 18:00:00.000000', '2026-12-01 18:00:30.000000',
     '2026-12-01 18:20:30.000000', NULL),
    ('b', 1, 10, 100, 30, 'in_progress', '2026-12-02 18:00:00.000000', '2026-12-02 18:00:30.000000',
     NULL, NULL);
INSERT INTO channel_lock_permissions VALUES ('b', 1, 'everyone', NULL), ('b', 60, 'role', 1);
"""


def rows(path, sql):
    with sqlite3.connect(path) as db:
        return db.execute(sql).fetchall()


def version_1_database(path):
    with sqlite3.connect(path) as db:
        db.executescript(VERSION_1)
    return rows(path, "SELECT * FROM meditation_sessions ORDER BY session_id")


def test_a_new_database_records_its_version(tmp_path):
    asyncio.run(create_schema(tmp_path / "bot.db"))

    assert rows(tmp_path / "bot.db", "PRAGMA user_version") == [(SCHEMA_VERSION,)]


def test_a_version_1_database_keeps_its_rows_and_takes_the_new_statuses(tmp_path):
    path = tmp_path / "bot.db"
    sessions = version_1_database(path)

    asyncio.run(create_schema(path))

    assert rows(path, "PRAGMA user_version") == [(SCHEMA_VERSION,)]
    assert rows(path, "SELECT * FROM meditation_sessions ORDER BY session_id") == sessions
    assert rows(path, "SELECT * FROM channel_lock_permissions ORDER BY target_id") == [
        ("b", 1, "everyone", None),
        ("b", 60, "role", 1),
    ]
    tables = {name for (name,) in rows(path, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert tables == {"meditation_sessions", "channel_lock_permissions"}
    # The lock rows still belong to the sessions, and still go with them.
    assert [row[2] for row in rows(path, "PRAGMA foreign_key_list(channel_lock_permissions)")] == [
        "meditation_sessions"
    ]
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys = ON")
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        db.execute("DELETE FROM meditation_sessions WHERE session_id = 'b'")
        assert db.execute("SELECT COUNT(*) FROM channel_lock_permissions").fetchone() == (0,)


def test_after_the_update_a_meditation_can_wait_for_start_and_a_server_still_has_one_at_a_time(tmp_path):
    path = tmp_path / "bot.db"
    version_1_database(path)  # Session 'b' is still open in server 1.
    waiting = new_session(
        session_id="c" * 32, guild_id=2, channel_id=20, moderator_id=200, duration_minutes=45,
        now=datetime(2026, 12, 23, 18, 0, tzinfo=UTC),
    )

    async def scenario():
        await create_schema(path)
        repository = SqlAlchemyMeditationRepository.open(path)
        try:
            await repository.add(waiting)
            with pytest.raises(MeditationAlreadyRunning):
                await repository.add(new_session(
                    session_id="d" * 32, guild_id=1, channel_id=10, moderator_id=100, duration_minutes=20,
                    now=datetime(2026, 12, 23, 18, 0, tzinfo=UTC),
                ))
            return await repository.get(waiting.session_id)
        finally:
            await repository.close()

    assert asyncio.run(scenario()) == waiting
    assert waiting.status is SessionStatus.WAITING


def test_updating_again_changes_nothing(tmp_path):
    path = tmp_path / "bot.db"
    version_1_database(path)
    asyncio.run(create_schema(path))
    before = rows(path, "SELECT sql FROM sqlite_master ORDER BY name"), rows(path, "SELECT * FROM meditation_sessions")

    asyncio.run(create_schema(path))

    assert (rows(path, "SELECT sql FROM sqlite_master ORDER BY name"), rows(path, "SELECT * FROM meditation_sessions")) == before
