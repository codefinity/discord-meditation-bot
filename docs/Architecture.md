# Architecture to be followed

The bot follows the architecture of the temporary voice channel bot (`discord-create-new-channel-bot`): hexagonal, with a light form of CQRS. One change: in CQRS, the write side uses SQLAlchemy, and the read side uses plain SQL.

## Hexagonal Architecture

The core holds the business logic and defines ports (interfaces) for everything it needs from outside. Adapters connect the core to the outside world:

```
Discord -> Driving adapters -> Core -> Driven adapters -> Discord, voice, database, clock
```

The core never imports `discord`, `sqlalchemy`, `aiosqlite`, `sqlite3` or `edge_tts`.

## Driving Adapters

All input comes from Discord, through discord.py. There is no REST API.

Discord adapter (`adapters/driving/discord/`), which calls the core only through driving ports:
- The slash command `/meditate` and the timer's Start and Stop buttons, in `ui/meditation.py`, together with the timer itself.
- Event handlers in `client.py`:
  - A member leaves a voice channel (`on_voice_state_update`), which may end its meditation.
  - A person joins a voice channel or changes their voice state, such as unmuting (`on_voice_state_update`), which runs `RemoveUnmutedPeople`: once everyone must be muted, it removes them if they aren't.
  - A channel is deleted (`on_guild_channel_delete`), likewise.
  - The bot connects for the first time (`on_ready`), which interrupts the meditations a previous run left behind.
  - The bot shuts down (`close`), which interrupts its own.
- Timers: for each meditation, the client runs two asyncio tasks: one runs the `RunMeditation` command, which guides the meditation from start to end; the other redraws the timer, asking the `GetMeditationTimer` query what to show.

## Core

- `domain/`: the rules, as plain Python.
  - `meditation.py`: the `MeditationSession` entity, its statuses, the lengths on offer, the 30-second preparation, the 15 seconds after Start to mute (`MUTE_TIME`, and when muting is required), and the 10 minutes the moderator has to press Start.
  - `script.py`: what the guide says, section by section, and when each section starts. The user's words are data here, not code.
  - `channel_lock.py`: which Connect permissions to change to lock a channel, and how to put them back.
  - `errors.py`: the `DomainError`s, the requests the bot refuses.
- `ports/`: the interfaces the core defines. Every method is async, because discord.py runs on asyncio and a blocking call would stall every other event. The one exception is `Clock.now()`, which never blocks.
  - `driving/`: what the core offers to driving adapters, one port per use case with its request type, split into commands and queries.
    - `commands/meditation.py`: `StartMeditation` (`/meditate`), `StartCountdown` (the Start button), `RunMeditation`, `StopMeditation`.
    - `commands/housekeeping.py`: `EndAbandonedMeditation`, `RemoveUnmutedPeople`, `InterruptMeditations`.
    - `queries/meditation.py`: `GetMeditationTimer`, and its read model `MeditationTimer`.
  - `driven/`: what the core needs from outside.
    - `MeditationRepository`: the write side. Saves sessions and changes their state.
    - `MeditationReadStore`: the read side. Reads sessions for the queries.
    - `VoicePlatform`: reads voice channels in Discord (who is in which, how many people, who isn't muted), changes their Connect permissions, and removes members who aren't muted.
    - `Narrator`: the guide's voice: joins a voice channel, speaks a line, rings the bell, leaves.
    - `Clock`: the time, and waiting until a given time. The tests use a clock that jumps instead of waiting, so a whole meditation runs in an instant.
- `use_cases/`: one folder per use case, split like the driving ports. `ending.py` holds how a session ends (record it, unlock the channel, leave), which every command that ends a session shares; `muting.py` holds removing the people who aren't muted, shared by `RunMeditation` (when the 15 seconds to mute are up) and `RemoveUnmutedPeople` (after that).

Anyone may start a meditation, and becomes its moderator; only the moderator may press its Start or Stop button. Everyone can click them, so `StartCountdown` and `StopMeditation` check who clicked in the core, from the member ID the UI passes, not in the UI.

## Commands and Queries

The core uses a light form of CQRS: use cases that change something (commands) are kept apart from use cases that only read (queries), and so is their storage. There are no events and no command bus: the `UseCases` container given to the Discord client plays the part of a bus.

- **Write side**: commands go through `MeditationRepository`, implemented with **SQLAlchemy** (`adapters/driven/sqlalchemy/`): ORM models mapped onto the tables, an async engine, and sessions. Changes of state are single conditional `UPDATE` statements (`start_countdown` only while waiting for Start, `save_lock` and `begin` only while preparing, `end` only while open, or only while waiting when the time to press Start runs out), so when two things try to change a session at once (Start and the time running out, Stop, everyone leaving, the meditation ending), only one succeeds, and only it unlocks the channel. A command returns at most what the caller needs to reply: `StartMeditation` the new session, `EndAbandonedMeditation` the session it ended.
- **Read side**: queries go through `MeditationReadStore`, implemented with **plain SQL** over its own aiosqlite connection (`adapters/driven/sqlite/`), which refuses to write (`PRAGMA query_only`). It returns `MeditationRecord`s, which the query turns into read models (frozen dataclasses defined with the query's port, such as `MeditationTimer`), never domain entities.
- Both sides use the same tables. `dbscript.sql` defines them, and `main.py` runs it (`schema.create_schema`) before opening either side. A database records the schema's version in `PRAGMA user_version`, and `create_schema` brings an older one up to date, keeping its rows. There is no separate read database: one SQLite file is enough, and the read side sees each change as soon as the write side commits it.
- The UI does not decide what the timer shows from Discord or the database itself. It asks `GetMeditationTimer`, which also says which section is under way, so that rule lives in the core.

## Driven Adapters

- Discord (`adapters/driven/discord/`): `voice_platform.py` implements `VoicePlatform` and `narrator.py` implements `Narrator`, with discord.py. They are kept apart from the event handlers in `adapters/driving/discord/`, even though both use discord.py.
- Audio (`adapters/driven/audio/`): `library.py` finds the guide's recordings, which come with the code in the `audio` folder (or `AUDIO_FOLDER`): one MP3 file per line of the script, named after its words, and `bell.mp3`. The narrator plays them through FFmpeg. The bot uses no text to speech. `making.py` makes the recordings for `make_audio.py`, with edge-tts and the bell from `bell.py` (sine waves); edge-tts is a dev dependency, so nothing the bot runs imports `making.py`.
- SQLAlchemy (`adapters/driven/sqlalchemy/`): the write side, `MeditationRepository`.
- SQLite (`adapters/driven/sqlite/`): the read side, `MeditationReadStore`, and the schema, `dbscript.sql`. Either side can be replaced with a Postgres adapter without any change to the core.
- System (`adapters/driven/system/`): `Clock`, with the real time and `asyncio.sleep`.

## Composition Root

`main.py` reads `.env`, builds the adapters, passes them to the use cases and starts the bot. It is the only file that knows that SQLite, SQLAlchemy and FFmpeg are in use. It checks that every recording is in the audio folder before the bot starts. The use cases need a `VoicePlatform` and a `Narrator`, which need the client, so `main.py` creates the client first and then sets `client.use_cases`.

`record.py` is a second composition root, for recording the meditation to MP3 files without Discord. It runs the same `RunMeditation` with other driven adapters (`adapters/driven/recording/`): a `VirtualClock` that jumps instead of waiting, an `OfflineVoicePlatform` with one open channel that exists only in memory, and a `RecordingNarrator` that notes when each sound starts and moves the clock on by its length. The session goes through the real SQLAlchemy repository, on a temporary database. Then `mixdown.py` lays the sounds on a silent track and FFmpeg encodes it. So a recording follows exactly the timing the bot uses in Discord, without a second copy of the rules.

## Data Ownership

Discord owns the current state of each voice channel: its permissions and who is in it. The database stores only what Discord does not know:
- each meditation: where, who started it, its length, when it started and ended, and how it ended;
- while a channel is locked, what each Connect permission the bot changed was before, so the bot can put it back even after a restart. These rows are deleted once the channel is unlocked.

The bot does not store who took part in a meditation.

## Keeping Discord and the Database in Step

- **Locking**: `RunMeditation` locks the channel as soon as it sees that Start was pressed (it checks once a second), during the preparation; `begin` then only marks the meditation in progress. The lock is saved (`save_lock`) before it is applied, so that if the bot stops in between, it still puts the channel back. If the meditation ends while the lock is being applied, `RunMeditation` puts the channel back again, in case whoever ended it unlocked it before the lock landed. Applying the lock is shielded from cancellation, because the client cancels a meditation's run as soon as it ends, which could otherwise be part-way through locking. If applying the lock fails part-way, `RunMeditation` puts back the part it made.
- **Ending**: the end is recorded first, then the channel unlocked, then the lock forgotten. If unlocking fails, the lock is kept, and `InterruptMeditations` tries again when the bot next starts.
- **Shutting down**: `MeditationClient.close` cancels its meditations and runs `InterruptMeditations`, which ends them as interrupted and unlocks their channels. On Linux, `main.py` turns SIGTERM (`systemctl stop`) into the same clean shutdown.
- **Restarting**: on its first `on_ready`, the client runs `InterruptMeditations` for whatever a previous run left behind, such as after a crash. Later `on_ready`s (after Discord drops the connection) do not, because the meditations running then must go on.
- **Everyone leaving**: `on_voice_state_update` runs `EndAbandonedMeditation` for the channel a member left; `on_guild_channel_delete` runs it for a deleted channel.

## Folder Layout

```
bot/
  core/
    domain/         # meditation.py, script.py, channel_lock.py, errors.py
    ports/
      driving/
        commands/   # meditation.py, housekeeping.py
        queries/    # meditation.py
      driven/       # MeditationRepository, MeditationReadStore, VoicePlatform, Narrator, Clock
    use_cases/      # ending.py, shared by use cases
      commands/     # one folder per command
      queries/      # one folder per query
  adapters/
    driving/
      discord/      # client.py (event handlers), use_cases.py (the UseCases the client is given)
        ui/         # meditation.py (/meditate, timer, Stop), messages.py
    driven/
      discord/      # VoicePlatform and Narrator implementations
      audio/        # the guide's recordings (library.py), and making them (making.py, bell.py)
      sqlalchemy/   # write side: MeditationRepository
      sqlite/       # read side: MeditationReadStore; dbscript.sql
      system/       # Clock
      recording/    # VirtualClock, OfflineVoicePlatform, RecordingNarrator, mixdown (for record.py)
main.py             # composition root: the bot
record.py           # composition root: the meditation recorded to MP3 files
make_audio.py       # makes the guide's recordings in the audio folder (a tool; not part of the bot)
audio/              # the guide's recordings, one per line, and the bell
```

## Database

SQLite. Postgres later, through new driven adapters: a SQLAlchemy engine for Postgres on the write side (the models do not change), and a read store with Postgres's driver on the read side.
