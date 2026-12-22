"""Creates the database and its tables from dbscript.sql, and brings an older database up to date."""

from pathlib import Path

import aiosqlite

SCHEMA_PATH = Path(__file__).with_name("dbscript.sql")

SCHEMA_VERSION = 2
"""The version of dbscript.sql, which a database records in PRAGMA user_version.

1. The first schema. Its databases have user_version 0.
2. The 'waiting' and 'expired' statuses, and starts_at NULL until the moderator presses Start.
"""

# Version 1 to 2. SQLite cannot change a table's constraints, so the old
# meditation_sessions is renamed out of the way, dbscript.sql makes the new
# one, and the rows are copied across, all in one transaction
# (https://sqlite.org/lang_altertable.html#otheralter). With foreign keys off
# and legacy_alter_table on, renaming leaves channel_lock_permissions
# referring to meditation_sessions, which is then the new table. The old index
# is dropped, so that dbscript.sql makes it again on the new table.
_SET_VERSION_1_ASIDE = """
PRAGMA foreign_keys = OFF;
PRAGMA legacy_alter_table = ON;
BEGIN;
DROP INDEX ix_meditation_sessions_open_guild_id;
ALTER TABLE meditation_sessions RENAME TO meditation_sessions_version_1;
"""
_COPY_VERSION_1 = """
INSERT INTO meditation_sessions
    (session_id, guild_id, channel_id, moderator_id, duration_minutes,
     status, created_at, starts_at, ended_at, ended_by)
SELECT session_id, guild_id, channel_id, moderator_id, duration_minutes,
       status, created_at, starts_at, ended_at, ended_by
  FROM meditation_sessions_version_1;
DROP TABLE meditation_sessions_version_1;
"""
_SET_VERSION = f"\nPRAGMA user_version = {SCHEMA_VERSION};\n"


async def create_schema(path: Path | str) -> None:
    """Create the database file and its tables, or bring an older database's tables up to date.

    Both the write side and the read side use the tables, so main.py runs this
    before it opens either of them.
    """
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    async with aiosqlite.connect(path) as db:
        if await _version(db) < 2 and await _has_table(db, "meditation_sessions"):
            script = _SET_VERSION_1_ASIDE + schema + _COPY_VERSION_1 + _SET_VERSION + "COMMIT;\n"
        else:
            script = schema + _SET_VERSION
        try:
            await db.executescript(script)
        except BaseException:
            if db.in_transaction:
                await db.rollback()
            raise


async def _version(db: aiosqlite.Connection) -> int:
    async with db.execute("PRAGMA user_version") as cursor:
        row = await cursor.fetchone()
    return row[0] if row is not None else 0


async def _has_table(db: aiosqlite.Connection, name: str) -> bool:
    async with db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)) as cursor:
        return await cursor.fetchone() is not None
