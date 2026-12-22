-- Database schema for the meditation bot (SQLite).
--
-- This script is the one definition of the tables. The write side
-- (adapters/driven/sqlalchemy) maps its models onto them, and the read side
-- (adapters/driven/sqlite) reads them with plain SQL.
--
-- Running this script again is harmless: every statement uses IF NOT EXISTS,
-- so the bot runs it each time it starts.
--
-- Discord IDs (snowflakes) are stored as BIGINT. They fit in a signed 64-bit
-- integer, which is what both SQLite and Postgres use for BIGINT.
--
-- Times are in UTC, written by the bot (not by the database) in the format
-- 'YYYY-MM-DD HH:MM:SS.ffffff', so they sort and compare as text.
--
-- The statements are written so that Postgres also accepts them, to make a
-- Postgres adapter easier to add.

-- One row for each meditation a moderator started. The row is kept after the
-- meditation ends, as a record: ended_at is NULL while the session is open
-- (waiting for Start, preparing or in progress). Queries for open sessions
-- must therefore filter on ended_at IS NULL.
--
-- schema.py records this script's version in PRAGMA user_version (now 2) and
-- brings a database made by an older version up to date. Change both together.
CREATE TABLE IF NOT EXISTS meditation_sessions (
    -- NOT NULL is required: SQLite otherwise accepts NULL in a primary key
    -- that is not declared exactly as INTEGER PRIMARY KEY.
    session_id        VARCHAR(32) NOT NULL PRIMARY KEY,     -- random, made by the bot
    guild_id          BIGINT      NOT NULL,                 -- Discord server ID
    channel_id        BIGINT      NOT NULL,                 -- the voice channel it is in
    moderator_id      BIGINT      NOT NULL,                 -- the moderator who started it
    duration_minutes  INTEGER     NOT NULL CHECK (duration_minutes IN (20, 30, 45, 60)),
    status            VARCHAR(16) NOT NULL CHECK (status IN (
                          'waiting', 'preparing', 'in_progress',                            -- open
                          'completed', 'stopped', 'abandoned', 'interrupted', 'expired')),  -- ended
    created_at        TIMESTAMP   NOT NULL,                 -- when /meditate was used
    starts_at         TIMESTAMP,                            -- when the meditation begins: set when the
                                                            -- moderator presses Start, NULL until then
    ended_at          TIMESTAMP,                            -- NULL while it is open
    ended_by          BIGINT,                               -- the moderator who stopped it early
    CHECK (starts_at IS NULL OR starts_at >= created_at),
    CHECK (ended_at IS NULL OR ended_at >= created_at),
    CHECK ((ended_at IS NULL) = (status IN ('waiting', 'preparing', 'in_progress'))),
    -- Start was never pressed for these, and always was for these.
    CHECK (status NOT IN ('waiting', 'expired') OR starts_at IS NULL),
    CHECK (status NOT IN ('preparing', 'in_progress', 'completed') OR starts_at IS NOT NULL)
);

-- The bot is in at most one voice channel per server, so a server has at most
-- one open session. The bot checks this before it starts one; the index
-- enforces it as well, and lets the bot quickly find a server's open session.
-- It covers only open sessions, so it stays small however many ended ones pile up.
CREATE UNIQUE INDEX IF NOT EXISTS ix_meditation_sessions_open_guild_id
    ON meditation_sessions (guild_id)
    WHERE ended_at IS NULL;

-- While a meditation runs, its voice channel is locked: the bot changes the
-- Connect permission of some of the channel's permission overwrites. This
-- table holds what each of them was before, one row per overwrite, so the bot
-- can put the channel back exactly as it was, even after a restart. The rows
-- are deleted once the channel is unlocked.
CREATE TABLE IF NOT EXISTS channel_lock_permissions (
    session_id        VARCHAR(32) NOT NULL
                          REFERENCES meditation_sessions (session_id) ON DELETE CASCADE,
    target_id         BIGINT      NOT NULL,                 -- the role or member the overwrite is for
    target_kind       VARCHAR(8)  NOT NULL CHECK (target_kind IN ('everyone', 'role', 'member')),
    previous_connect  BOOLEAN,                              -- TRUE allow, FALSE deny, NULL not set
    PRIMARY KEY (session_id, target_id)
);
