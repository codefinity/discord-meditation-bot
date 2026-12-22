"""Fake driven ports, for testing use cases without Discord, a database or waiting."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from bot.core.domain.channel_lock import ChannelLock, ConnectPermission, TargetKind, lock_channel
from bot.core.domain.errors import MeditationAlreadyRunning
from bot.core.domain.meditation import MeditationSession, SessionStatus
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.meditation_read_store import MeditationReadStore, MeditationRecord
from bot.core.ports.driven.meditation_repository import MeditationRepository
from bot.core.ports.driven.narrator import Narrator
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.meditation import (
    StartCountdownRequest,
    StartMeditationRequest,
    StopMeditationRequest,
)
from bot.core.use_cases.commands.end_abandoned_meditation import EndAbandonedMeditation
from bot.core.use_cases.commands.interrupt_meditations import InterruptMeditations
from bot.core.use_cases.commands.remove_unmuted_people import RemoveUnmutedPeople
from bot.core.use_cases.commands.run_meditation import RunMeditation
from bot.core.use_cases.commands.start_countdown import StartCountdown
from bot.core.use_cases.commands.start_meditation import StartMeditation
from bot.core.use_cases.commands.stop_meditation import StopMeditation
from bot.core.use_cases.queries.get_meditation_timer import GetMeditationTimer

NOW = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)
GUILD_ID = 1
EVERYONE_ID = GUILD_ID  # Discord gives the @everyone role the server's ID.
CHANNEL_ID = 10
OTHER_CHANNEL_ID = 11
MEMBER_ROLE_ID = 60
MODERATOR_ID = 100  # the member who starts the meditation
MEMBER_ID = 200  # a member who meditates with them
OTHER_MEMBER_ID = 201
BOT_ID = 999


class FakeClock(Clock):
    """A clock that jumps forward instead of waiting."""

    def __init__(self, now: datetime = NOW) -> None:
        self.current = now

    def now(self) -> datetime:
        return self.current

    async def sleep_until(self, moment: datetime) -> None:
        self.current = max(self.current, moment)
        await asyncio.sleep(0)  # Let other tasks run, as a real wait would.

    def advance(self, time: timedelta) -> None:
        self.current += time


class FakePlatform(VoicePlatform):
    """Discord as a few dictionaries: who is in which voice channel, and each channel's Connect permissions."""

    def __init__(self) -> None:
        self.voice: dict[int, int] = {}  # member ID -> voice channel ID
        self.bots: set[int] = {BOT_ID}
        self.unmuted: set[int] = set()  # members who are not muted; everyone else is
        self.removed: list[int] = []  # members removed for not being muted, in order
        self.remove_error: Exception | None = None  # raised when removing a member
        # channel ID -> target ID -> Connect permission; a channel exists if it is here
        self.permissions: dict[int, dict[int, ConnectPermission]] = {}
        self.changes: list[tuple[ConnectPermission, ...]] = []  # each set_connect_permissions call
        self.set_error: Exception | None = None  # raised by every change
        self.refused_targets: set[int] = set()  # overwrites Discord refuses to change
        self.silenced_channels: set[int] = set()  # channels where the bot may not speak
        self.while_setting: Callable[[], Awaitable[None]] | None = None  # runs once, before applying

    def add_channel(self, channel_id: int, *permissions: ConnectPermission) -> None:
        everyone = ConnectPermission(EVERYONE_ID, TargetKind.EVERYONE, None)
        self.permissions[channel_id] = {p.target_id: p for p in (everyone, *permissions)}

    def connect(self, channel_id: int) -> dict[int, bool | None]:
        """Each target's Connect permission in the channel."""
        return {target: p.connect for target, p in self.permissions[channel_id].items()}

    async def bot_member_id(self):
        return BOT_ID

    async def voice_channel_of(self, *, guild_id, member_id):
        return self.voice.get(member_id)

    async def bot_can_speak(self, channel_id):
        return channel_id in self.permissions and channel_id not in self.silenced_channels

    async def count_people(self, channel_id):
        if channel_id not in self.permissions:
            return None
        return sum(1 for member, c in self.voice.items() if c == channel_id and member not in self.bots)

    async def unmuted_people(self, channel_id):
        return [
            member
            for member, c in self.voice.items()
            if c == channel_id and member not in self.bots and member in self.unmuted
        ]

    async def remove_unmuted(self, channel_id, member_id):
        if self.voice.get(member_id) != channel_id or member_id not in self.unmuted:
            return False
        if self.remove_error is not None:
            raise self.remove_error
        del self.voice[member_id]
        self.removed.append(member_id)
        return True

    async def get_connect_permissions(self, channel_id):
        if channel_id not in self.permissions:
            return None
        return tuple(self.permissions[channel_id].values())

    async def set_connect_permissions(self, channel_id, permissions):
        permissions = tuple(permissions)
        if self.while_setting is not None:
            work, self.while_setting = self.while_setting, None
            await work()
        self.changes.append(permissions)
        if channel_id not in self.permissions:
            return
        # Like Discord: one change at a time, skipping those already made.
        current = self.permissions[channel_id]
        for permission in permissions:
            before = current.get(permission.target_id)
            if (before.connect if before is not None else None) is permission.connect:
                continue
            if self.set_error is not None:
                raise self.set_error
            if permission.target_id in self.refused_targets:
                raise PermissionError("Missing Permissions")
            current[permission.target_id] = permission
            await asyncio.sleep(0)  # Each change is a request to Discord; other tasks run meanwhile.


class FakeNarrator(Narrator):
    """Records what the guide does and when, and moves the clock on by how long it takes."""

    BELL_TIME = timedelta(seconds=9)

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.events: list[tuple[datetime, str, str | None]] = []  # (when, action, line)
        self.failing_lines: set[str] = set()
        self.after_line: dict[str, Callable[[], Awaitable[None]]] = {}

    @staticmethod
    def speaking_time(text: str) -> timedelta:
        """About how long the voice takes to say a line: a little slower than normal speech."""
        return timedelta(seconds=len(text.split()) / 2.0 + 0.5)

    @property
    def lines(self) -> list[str]:
        return [line for _, action, line in self.events if action == "say" and line is not None]

    def times_of(self, action: str, line: str | None = None) -> list[datetime]:
        return [when for when, a, l in self.events if a == action and (line is None or l == line)]

    async def join(self, channel_id):
        self.events.append((self.clock.now(), "join", None))

    async def say(self, channel_id, text):
        self.events.append((self.clock.now(), "say", text))
        if text in self.failing_lines:
            raise RuntimeError(f"Could not say {text!r}")
        self.clock.advance(self.speaking_time(text))
        if text in self.after_line:
            await self.after_line.pop(text)()

    async def ring_bell(self, channel_id):
        self.events.append((self.clock.now(), "bell", None))
        self.clock.advance(self.BELL_TIME)

    async def leave(self, channel_id):
        self.events.append((self.clock.now(), "leave", None))


class FakeRepository(MeditationRepository):
    def __init__(self) -> None:
        self.sessions: dict[str, MeditationSession] = {}
        self.get_failures = 0  # how many of the next get calls raise

    async def add(self, session):
        running = await self.get_open_in_guild(session.guild_id)
        if running is not None:
            raise MeditationAlreadyRunning(running.channel_id)
        self.sessions[session.session_id] = session

    async def get(self, session_id):
        if self.get_failures:
            self.get_failures -= 1
            raise RuntimeError("The database is unavailable")
        return self.sessions.get(session_id)

    async def get_open_in_guild(self, guild_id):
        return next((s for s in self.sessions.values() if s.guild_id == guild_id and s.status.is_open), None)

    async def get_open_in_channel(self, channel_id):
        return next(
            (s for s in self.sessions.values() if s.channel_id == channel_id and s.status.is_open), None
        )

    async def list_unfinished(self):
        return [s for s in self.sessions.values() if s.status.is_open or s.lock is not None]

    async def start_countdown(self, session_id, starts_at):
        session = self.sessions.get(session_id)
        if session is None or session.status is not SessionStatus.WAITING:
            return False
        self.sessions[session_id] = replace(session, status=SessionStatus.PREPARING, starts_at=starts_at)
        return True

    async def save_lock(self, session_id, lock: ChannelLock):
        session = self.sessions.get(session_id)
        if session is None or session.status is not SessionStatus.PREPARING:
            return False
        self.sessions[session_id] = replace(session, lock=lock if lock.previous else None)
        return True

    async def begin(self, session_id):
        session = self.sessions.get(session_id)
        if session is None or session.status is not SessionStatus.PREPARING:
            return False
        self.sessions[session_id] = replace(session, status=SessionStatus.IN_PROGRESS)
        return True

    async def end(self, session_id, *, status, ended_at, ended_by=None, only_while=None):
        session = self.sessions.get(session_id)
        if session is None or not session.status.is_open:
            return False
        if only_while is not None and session.status is not only_while:
            return False
        self.sessions[session_id] = replace(session, status=status, ended_at=ended_at, ended_by=ended_by)
        return True

    async def release_lock(self, session_id):
        self.sessions[session_id] = replace(self.sessions[session_id], lock=None)


class FakeReadStore(MeditationReadStore):
    """The read side, reading what the fake write side holds."""

    def __init__(self, repository: FakeRepository) -> None:
        self.repository = repository

    async def get(self, session_id):
        s = self.repository.sessions.get(session_id)
        if s is None:
            return None
        return MeditationRecord(
            session_id=s.session_id,
            guild_id=s.guild_id,
            channel_id=s.channel_id,
            moderator_id=s.moderator_id,
            duration_minutes=s.duration_minutes,
            status=s.status,
            created_at=s.created_at,
            starts_at=s.starts_at,
            ended_at=s.ended_at,
            ended_by=s.ended_by,
        )


@dataclass
class Bot:
    """The fakes and the use cases built on them, as main.build_use_cases wires them."""

    clock: FakeClock
    platform: FakePlatform
    repository: FakeRepository
    narrator: FakeNarrator
    start: StartMeditation
    start_countdown: StartCountdown
    run: RunMeditation
    stop: StopMeditation
    end_abandoned: EndAbandonedMeditation
    remove_unmuted: RemoveUnmutedPeople
    interrupt: InterruptMeditations
    get_timer: GetMeditationTimer


def make_bot() -> Bot:
    clock = FakeClock()
    platform = FakePlatform()
    repository = FakeRepository()
    narrator = FakeNarrator(clock)
    ports = dict(platform=platform, repository=repository, narrator=narrator, clock=clock)
    return Bot(
        clock=clock,
        platform=platform,
        repository=repository,
        narrator=narrator,
        start=StartMeditation(platform=platform, repository=repository, clock=clock),
        start_countdown=StartCountdown(repository=repository, clock=clock),
        run=RunMeditation(**ports),
        stop=StopMeditation(**ports),
        end_abandoned=EndAbandonedMeditation(**ports),
        remove_unmuted=RemoveUnmutedPeople(platform=platform, repository=repository, clock=clock),
        interrupt=InterruptMeditations(**ports),
        get_timer=GetMeditationTimer(read_store=FakeReadStore(repository), clock=clock),
    )


async def start(
    bot: Bot, duration_minutes: int = 20, *, actor_id: int = MODERATOR_ID, then_press_start: bool = True
) -> str:
    """Use /meditate and, unless then_press_start is False, press Start at once. Return the new session's ID.

    Pressing Start at once, the meditation begins PREPARATION_TIME after /meditate.
    """
    request = StartMeditationRequest(guild_id=GUILD_ID, actor_id=actor_id, duration_minutes=duration_minutes)
    session_id = (await bot.start.execute(request)).session_id
    if then_press_start:
        await press_start(bot, session_id, actor_id=actor_id)
    return session_id


async def press_start(bot: Bot, session_id: str, *, actor_id: int = MODERATOR_ID) -> None:
    """Click the timer's Start button, by default as the member who started the meditation."""
    await bot.start_countdown.execute(StartCountdownRequest(session_id=session_id, actor_id=actor_id))


async def stop(bot: Bot, session_id: str, *, actor_id: int = MODERATOR_ID) -> None:
    """Click the timer's Stop button, by default as the member who started the meditation."""
    await bot.stop.execute(StopMeditationRequest(session_id=session_id, actor_id=actor_id))


async def begin_locked(bot: Bot, session_id: str) -> None:
    """Make a preparing session in progress, with its channel locked as RunMeditation locks it."""
    session = bot.repository.sessions[session_id]
    previous = await bot.platform.get_connect_permissions(session.channel_id)
    changes, lock = lock_channel(previous or (), allowed_member_ids={session.moderator_id, BOT_ID})
    await bot.repository.save_lock(session_id, lock)
    await bot.platform.set_connect_permissions(session.channel_id, changes)
    await bot.repository.begin(session_id)
