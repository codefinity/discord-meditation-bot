# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

This is a Discord bot that guides a breathing meditation in a voice channel, written in Python. Everything in `docs/Features.md` is built and tested, but the bot has not yet been run against a live Discord server. It follows the architecture of the sibling project `discord-create-new-channel-bot`, with one change the user asked for: in CQRS, the write side uses SQLAlchemy and the read side plain SQL. The specification lives in `docs/`; read it before you design anything:

- `docs/Features.md`: the behaviour the bot must have, and the open questions.
- `docs/Architecture.md`: the hexagonal design and CQRS split you must follow.
- `docs/Technology.md`: the stack (Python, discord.py with voice, SQLAlchemy, aiosqlite, FFmpeg, python-dotenv, pytest; edge-tts only as a dev tool).
- `docs/Documents.md`: the user docs required. They are written: `README.md`, `docs/Configure.md` (Discord setup, permissions, `.env`), `docs/Install.md` (run locally) and `docs/Deploy.md` (systemd service on Ubuntu 20.04.6). Keep them in step when behaviour, settings, log messages or permissions change. The invite link in Configure.md encodes the permissions as the integer 288377856 (View Channels, Send Messages, Embed Links, Connect, Speak, Manage Roles, Move Members), with the `bot` and `applications.commands` scopes.

## Commands

The project is managed with **uv**. Python 3.14 is pinned in `.python-version`, and `pyproject.toml` requires `>=3.14`. Running the bot needs FFmpeg on the PATH (or `FFMPEG_PATH`); the tests don't. `record.py` also falls back to the FFmpeg of the `imageio-ffmpeg` dev dependency.

```sh
uv sync                                       # create .venv and install dependencies
uv run main.py                                # run the bot (needs a .env file; see .env.example)
uv run record.py [20 30 45 60]                # record the meditation to recordings/*.mp3 (no Discord needed)
uv run make_audio.py [--remake]               # make the guide's sounds missing from audio/ (edge-tts; needs the internet)
uv run pytest                                 # run all tests
uv run pytest tests/test_run_meditation.py    # run one test file
uv run pytest -k "stopped"                    # run tests whose names match
uv add <pkg>                                  # add a runtime dependency
uv add --dev <pkg>                            # add a dev-only dependency
```

No linter or formatter is configured yet.

## Code layout

```
bot/core/domain/                  meditation.py (MeditationSession, SessionStatus, DURATION_CHOICES, PREPARATION_TIME, START_TIME_LIMIT),
                                  script.py (the user's script as data, and when each section starts),
                                  channel_lock.py (ConnectPermission, ChannelLock, lock_channel), errors.py
bot/core/ports/driving/commands/  meditation.py (StartMeditation, StartCountdown, RunMeditation, StopMeditation),
                                  housekeeping.py (EndAbandonedMeditation, RemoveUnmutedPeople, InterruptMeditations)
bot/core/ports/driving/queries/   meditation.py (GetMeditationTimer, and the MeditationTimer read model)
bot/core/ports/driven/            MeditationRepository (write side), MeditationReadStore (read side), VoicePlatform,
                                  Narrator, Clock
bot/core/use_cases/commands/      one folder per command, implementing its port
bot/core/use_cases/queries/       one folder per query
bot/core/use_cases/ending.py      end_session and unlock_channel, shared by every command that ends a session
bot/core/use_cases/muting.py      remove_unmuted_people, shared by RunMeditation and RemoveUnmutedPeople
bot/adapters/driving/discord/     client.py (event handlers, the two tasks per meditation, shutdown),
                                  use_cases.py (UseCases container given to the client)
bot/adapters/driving/discord/ui/  meditation.py (/meditate, timer embeds and redraws, StopButton),
                                  messages.py (replies; explain() maps every DomainError to text)
bot/adapters/driven/discord/      voice_platform.py (VoicePlatform), narrator.py (Narrator: voice connection + FFmpeg)
bot/adapters/driven/audio/        library.py (AudioLibrary: finds each line's recording in audio/, file_name()),
                                  making.py (edge-tts, SoftenedSpeech, SynthesisedBell, make_sounds; for make_audio.py only), bell.py
bot/adapters/driven/sqlalchemy/   write side: models.py (ORM mapping), meditation_repository.py
bot/adapters/driven/sqlite/       read side: meditation_read_store.py (plain SQL); dbscript.sql and schema.py
bot/adapters/driven/system/       clock.py (SystemClock)
bot/adapters/driven/recording/    for record.py: clock.py (VirtualClock), voice_platform.py (OfflineVoicePlatform),
                                  narrator.py (RecordingNarrator, Clip), mixdown.py (track(), FFmpeg decode/encode_mp3)
main.py                           composition root: reads .env, build_use_cases() wires everything, starts the client
record.py                         second composition root: runs RunMeditation offline and mixes it into MP3 files
make_audio.py                     tool, not part of the bot: makes the recordings in audio/ with edge-tts
audio/                            the guide's recordings (committed): <words-of-the-line>.mp3 and bell.mp3
tests/                            fakes.py (fake ports incl. FakeClock, make_bot(), start/press_start/stop helpers) + conftest.py;
                                  one test file per use case or adapter; the SQL adapters against a real file
```

All ports are async ABCs (except `Clock.now()`). A new use case is either a command or a query, and needs a driving port in `ports/driving/commands/` or `ports/driving/queries/`, an implementation in `use_cases/commands/<name>/` or `use_cases/queries/<name>/`, a field in `UseCases`, wiring in `main.build_use_cases`, and its `DomainError` types in `domain/errors.py` with a message in `ui/messages.explain`. Driving adapters import only driving ports, request types and read models, never use case classes; only the composition roots (`main.py`, `record.py`) import use case classes.

## Architecture

`docs/Architecture.md` has the full design. These are the rules that are easiest to break:

- **The core stays pure.** `bot/core/` must not import `discord`, `sqlalchemy`, `aiosqlite`, `sqlite3` or `edge_tts`. Nothing the bot or `record.py` runs may import `audio/making.py` or `edge_tts`, a dev dependency the server does not install (`uv sync --no-dev`). Test use cases with the fakes in `tests/fakes.py`.
- **CQRS, by the user's choice.** Commands write through `MeditationRepository` (SQLAlchemy ORM); queries read through `MeditationReadStore` (plain SQL, on a connection with `PRAGMA query_only`). Never read for a query through the repository, nor write through the read store. Queries return read models (frozen dataclasses in the query port), not domain entities. No events or command bus.
- **One schema.** `dbscript.sql` defines the tables; `main.py` runs it (`create_schema`) before opening either side. `sqlalchemy/models.py` only maps columns onto those tables, so keep the two in step. `tests/test_sqlalchemy_repository.py` and `tests/test_sqlite_read_store.py` write with one side and check with plain SQL. Times are UTC, stored without a time zone as `'YYYY-MM-DD HH:MM:SS.ffffff'` (SQLAlchemy's SQLite format); the read side parses them with `datetime.fromisoformat` and adds UTC.
- **State changes are conditional UPDATEs.** `start_countdown` works only while waiting for Start, `save_lock` and `begin` only while preparing, `end` only while open (and, with `only_while`, only in that status: expiry ends a session only while it is still waiting, so a Start pressed at the last moment wins), and each returns whether it did. That is how Start, Stop, everyone leaving and the time running out can race safely: only the caller whose `end` succeeded unlocks the channel (`ending.end_session`). Keep it that way rather than load-modify-save.
- **The core owns the timing.** `RunMeditation` starts at `/meditate`, joins voice, and checks the repository once a second (`START_CHECK_INTERVAL`) until the moderator presses Start, ending the session as expired at `start_by` (`START_TIME_LIMIT`, 10 minutes, after `/meditate`). Then it sleeps through the `Clock` port until each section's start (`Section.starts_after`), plays each step through `Narrator`, and checks the session is still in progress before every step. Only section starts are tied to the clock; steps within a section follow one another, and each step decides when the next starts (`next_step_at`): after its `pause`, and for breathing cues no sooner than `lasts` after the cue began. The cues ("Breathe in.", "Breathe out.", "Breathing in.", "Breathing out.", the counts) are timed from their start so they keep a natural breath (the user's request): `INHALE` 3 s (the user asked for 3 s from "Breathe in." to "Breathe out."), `EXHALE` 2 s, `REST` 2 s: a 7 s breath. Every recorded line ends with about 1 s of silence (each cue file is about 1.87 s), so a cue cannot be shorter than that; `test_run_meditation.py` checks the pace. The Discord client only starts the task and redraws the timer.
- **The script is data.** The user's words are in `domain/script.py`, verbatim; `tests/test_script.py` holds the user's text and fails if a word changes. "Moving into the third section of the practice" starts half-way through (`FOLLOWING_THE_BREATH_AT`), the middle of the second third, because the user's format gives it no bell or time; the closing starts `CLOSING_LEAD` (75 s) before the end so it ends on time. `tests/test_run_meditation.py` checks every section finishes before the next one starts for every length, with a fake voice a little slower than normal speech; re-check if you lengthen pauses.
- **Locking is saved before it is applied, and undone exactly.** The channel is locked as soon as `RunMeditation` sees Start pressed (within `START_CHECK_INTERVAL`, 1 s; the user's choice), during the preparation, not when the meditation begins: `RunMeditation._lock_channel`. `lock_channel` computes the changes (allows first, so the bot never loses Connect part-way) and the previous values; `repository.save_lock` saves them (only while preparing); then the platform applies them. At `starts_at`, `repository.begin` only sets the status to in progress. Unlocking sets the previous values back and only then forgets the lock (`release_lock`). If applying fails part-way, `RunMeditation._undo_lock` puts back what was made. Applying runs in a shielded task (`RunMeditation._lock`), because the client cancels the run as soon as Stop or everyone leaving ends the session: if that cancellation cut the locking short, the re-check that puts the channel back after a concurrent unlock would never run. `VoicePlatform.set_connect_permissions` skips values that are already right, which is what makes undoing safe.
- **Shutdown and restart.** `MeditationClient.close` cancels its meditations and runs `InterruptMeditations`, which ends open sessions as interrupted and unlocks channels still locked; `main.run` maps SIGTERM to the same path on Linux. The first `on_ready` runs `InterruptMeditations` for leftovers; later `on_ready`s must not, because meditations are running then.
- **`main.py` is the composition root** (and `record.py`, for recordings; it reuses `main.load_audio_folder` and `main.check_sounds`; `make_audio.py` reuses them too). They are the only places that read `.env` and choose the adapters. The use cases need a `VoicePlatform` and `Narrator` that need the client, so `main.py` creates the client first and then sets `client.use_cases`.

## Domain rules (from `docs/Features.md`)

- **Who:** anyone can start a meditation (`/meditate`) and becomes its moderator (`moderator_id`); there are no moderator roles (the user's choice). Only the moderator can press the timer's Start and Stop buttons (the user's choice): `StartCountdown` and `StopMeditation` raise `NotYourMeditation` for anyone else, checked in the core from the member ID the UI passes. Server admins can limit who uses `/meditate` in Discord's Server Settings > Integrations; the bot has no setting for it.
- **Where:** the voice channel the moderator is in (`VoicePlatform.voice_channel_of`). Stage channels are not supported. `StartMeditation` refuses with `CannotSpeakInChannel` where the bot lacks Speak (`VoicePlatform.bot_can_speak`): Discord drops a muted member's audio without an error. This happened in the first live test, in a channel that denies Speak to @everyone.
- **One per server:** the bot has one voice connection per server, so `StartMeditation` refuses with `MeditationAlreadyRunning` while the server has an open session; a partial unique index on `guild_id WHERE ended_at IS NULL` enforces it in the database too.
- **Lengths:** 20, 30, 45 or 60 minutes (`DURATION_CHOICES`), the slash command's choices; the core validates again (`clean_duration`).
- **Start, then preparation:** `/meditate` makes a `WAITING` session with no `starts_at`; nothing begins until the moderator presses **Start** (the user's choice). Start (`StartCountdown`) sets `starts_at` 30 seconds (`PREPARATION_TIME`) later and the status to `PREPARING`. If Start is not pressed within 10 minutes (`START_TIME_LIMIT`, a default the user has not ruled on), `RunMeditation` ends the session as `EXPIRED`, because a forgotten one would block `/meditate` in the server. The timer asks members to mute themselves and set Do Not Disturb. The bot joins the voice channel at `/meditate`; the channel is locked as soon as Start is pressed (the user's choice), so nobody joins during the preparation.
- **Muting:** from `MUTE_TIME` (15 s) after Start until the end (`MeditationSession.mute_by`, `requires_mute`), everyone in the channel must be muted (the user's choice). `RunMeditation` sleeps until `mute_by` and removes whoever is not muted; after that the client calls `RemoveUnmutedPeople` on every voice state update of a person (not a bot) in a voice channel, which removes anyone who unmutes or joins unmuted. Removing is disconnecting from the voice channel, not kicking from the server (the user's choice), and includes the moderator. Muted means `self_mute`, `self_deaf` or server `mute` (`discord/voice_platform.is_muted`); push-to-talk counts as unmuted. A failed removal is logged and the meditation goes on. Everyone being removed ends the meditation as abandoned, through the usual leave event.
- **Lock:** when Start is pressed, deny Connect to @everyone and every role or member overwrite that allows it; allow it to the moderator who started it and to the bot. Members already in the channel stay. If locking fails, the meditation goes on unlocked.
- **Ending:** completed (time up), stopped (moderator; `ended_by` set), abandoned (no people left, bots don't count, or channel deleted), interrupted (bot stopped, restarted or `RunMeditation` failed unexpectedly), expired (Start not pressed in time). Every ending unlocks the channel (if it was locked: Start was pressed) and leaves voice.
- **Open questions:** `docs/Features.md` lists the questions that are not settled yet. Ask the user instead of guessing.

## discord.py and voice details that matter here

- Voice needs `discord.py[voice]`, which brings PyNaCl and davey (Discord's DAVE end-to-end encryption, required for voice). davey is pinned below 0.2 in `pyproject.toml`: davey 0.2 needs `prepare_transition`/`execute_transition` before a session has a key, discord.py 2.7.1 never calls them, so the session never becomes `ready`, discord.py sends the audio unencrypted, and Discord apps drop it with no error anywhere (the bot plays every line and nobody hears it). Lift the pin only with a discord.py release that supports davey 0.2, and check by ear. FFmpeg must be installed; `narrator.py` plays files with `FFmpegOpusAudio`, so FFmpeg does the Opus encoding.
- `VoiceClient.play` calls `after` from its audio thread; `narrator._play` hands it back to the event loop with `call_soon_threadsafe`. Disconnecting (when a session ends) stops playback, so `say` returns and `RunMeditation` then finds the session ended.
- Permission overwrites are changed one at a time with `channel.set_permissions`, never by rewriting the whole list with `channel.edit(overwrites=...)`: Discord refuses an overwrite that grants or denies a permission the bot lacks, so sending only the overwrites that change keeps the lock working in more channels, and needs only Manage Roles (not Manage Channels). `set_permissions` takes a `Member` or `Role`, not an `Object`; members not in voice are not cached, so `_target` fetches them.
- Discord answers every request about a voice channel the bot cannot Connect to with 403 Missing Access, so the lock always allows the bot, and allows it first.
- Removing a member is `member.move_to(None)`, which needs Move Members; `DiscordVoicePlatform.remove_unmuted` re-checks they are still there and unmuted, skips a member already being removed (the voice event and the check at `mute_by` can race), treats error 40032 (not connected to voice) as already gone, then posts a note naming them in the voice channel's text chat.
- `set_connect_permissions` fetches a channel that is not in the cache, and treats it as gone only on `NotFound`: skipping an unlock for a cache miss would forget the lock and leave the channel locked.
- The Start and Stop buttons are `DynamicItem`s (`meditation:start:<session_id>`, `meditation:stop:<session_id>`) registered in `setup_hook`, so they work after a restart and an old timer can never start or stop a newer meditation. `timer_buttons` gives the buttons for a status (Start and Stop while waiting, then Stop) in a view it has already stopped, so discord.py sends it but does not keep one per message. Start answers by editing the message it is on (`interaction.response.edit_message`), so the countdown appears at once. If the timer cannot be posted, `/meditate`'s private reply carries the buttons instead.
- The timer is redrawn by editing its message: every 3 s during the preparation, every 10 s during the meditation, on whole steps of the time left. Discord limits message edits, so do not redraw every second. While it waits for Start, `keep_timer` reads the timer every second but does not redraw it until its status changes (Discord counts down the `<t:...:R>` time to press Start by itself).
- The client uses only the `guilds` and `voice_states` intents, neither privileged. discord.py caches every member who is in a voice channel.
- `tree.sync()` runs in `setup_hook` on every start (global commands).

## Audio

- **The bot uses no text to speech** (the user's choice): it plays recordings committed in `audio/`, one MP3 per line, named by `library.file_name` from the line's words (`"Breathe in."` is `breathe-in.mp3`), plus `bell.mp3`. Changing a word in `script.py` changes the file name, so the line must be made again: `tests/test_audio_library.py` fails while a line has no file, and `main.check_sounds` stops the bot (and `record.py`) at start-up. `AUDIO_FOLDER` overrides the folder; the default (`main.DEFAULT_AUDIO_FOLDER`) is beside `main.py`, not the working directory. The files are meant to be replaceable with recordings of a person's voice (docs/Configure.md says how); cues must stay under 2 s.
- `make_audio.py` makes the missing files with `making.make_sounds` (4 at once, written to `.part` first, never replacing a file without `--remake`, so own recordings survive) and lists files no line uses. Voice options are command-line flags, not `.env`: `--voice en-US-MichelleNeural`, `--rate +0%`, `--pitch -5Hz` (the user asked for faster narration than the first `-15%`, and a softer voice, hence the lower pitch; they chose Michelle after hearing softened samples of Ava, Jenny and Michelle). `make_audio.parse_rate`/`parse_pitch` check them.
- Each line is softened as it is made (the user asked for a softer, meditative voice): `SoftenedSpeech` wraps `EdgeSpeechSynthesizer` and runs `SOFT_VOICE` (bass +2 dB at 200 Hz, treble -8 dB at 4 kHz, a 2:1 compressor at -24 dB, +3 dB) through FFmpeg into a 64 kbps MP3. The voice comes out at about -22 LUFS, about as loud as the bell (-23.5 LUFS). Use only filters FFmpeg 4.2 has (Ubuntu 20.04): no `deesser`. Changing the filters or the voice needs `make_audio.py --remake`.
- The bell is synthesised in `bell.py` (a singing bowl: inharmonic partials with beating, 9 s, 24 kHz mono WAV); `SynthesisedBell` saves it as a 96 kbps MP3.
- `record.py` records each length to `recordings/meditation-<n>-minutes.mp3` (git-ignored) by running the real `RunMeditation` with the `recording/` adapters, so recordings never need their own copy of the timing. Sounds are decoded to 24 kHz 16-bit mono, laid on a silent track (`mixdown.track`) and piped to FFmpeg (libmp3lame, 48 kbps). A sound that cannot be read fails the recording rather than being skipped. `tests/test_recording.py` checks the timing for every length; its FFmpeg round trip is skipped without `imageio-ffmpeg`.

## Database schema

The schema is in `bot/adapters/driven/sqlite/dbscript.sql`, run on every start-up; it uses `IF NOT EXISTS` throughout and sticks to SQL that Postgres also accepts. `meditation_sessions` has one row per meditation, kept after it ends (`ended_at` is NULL while open; queries for open sessions must filter on it). A CHECK ties `ended_at IS NULL` to the open statuses (`waiting`, `preparing`, `in_progress`); others tie `starts_at` to the status (NULL while waiting and when expired, set once preparing, in progress or completed). `channel_lock_permissions` holds, per session, the Connect value of each overwrite the lock changed, deleted once the channel is unlocked; `ON DELETE CASCADE` needs `PRAGMA foreign_keys = ON`, which the write side sets per connection. Changing an index or constraint in `dbscript.sql` does not alter an existing database, because of `IF NOT EXISTS`: `schema.create_schema` records `SCHEMA_VERSION` in `PRAGMA user_version` and brings an older database up to date (version 1, from before Start, has `user_version` 0; SQLite cannot change constraints, so the table is renamed aside with `legacy_alter_table` on, recreated from `dbscript.sql`, and its rows copied, in one transaction). A schema change needs a new version and a step there; `tests/test_schema.py` migrates a version-1 database.

## Configuration and deployment

- Settings come from `.env` (ignored by git): `DISCORD_TOKEN`, and optionally `FFMPEG_PATH`, `DATABASE_PATH` (default `bot.db`) and `AUDIO_FOLDER` (default: the committed `audio/` beside `main.py`). `.env.example` documents them. `load_settings` exits if a sound is missing or FFmpeg is not found.
- The deployment target is **Ubuntu 20.04.6 LTS**: Python 3.14 through uv (`uv python install`), not apt; FFmpeg from apt. The systemd unit's `TimeoutStopSec=30` gives the bot time to unlock channels on stop.
