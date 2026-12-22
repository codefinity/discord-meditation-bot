"""Guide a meditation: wait for Start, lock the channel at once, remove whoever has not muted in time,
speak the script at its times, and end it."""

import asyncio
import logging
from collections.abc import Awaitable, Sequence
from datetime import timedelta

from bot.core.domain.channel_lock import ChannelLock, ConnectPermission, lock_channel
from bot.core.domain.meditation import MeditationSession, SessionStatus
from bot.core.domain.script import SECTIONS, RingBell, Say, Step
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.meditation_repository import MeditationRepository
from bot.core.ports.driven.narrator import Narrator
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.meditation import RunMeditationUseCase
from bot.core.use_cases.ending import end_session, unlock_channel
from bot.core.use_cases.muting import remove_unmuted_people

log = logging.getLogger(__name__)

# How often the guide checks whether the moderator has pressed Start. The
# channel is locked within this long of the press. (Pressing Start sets when
# the meditation begins, so checking less often would not delay that.)
START_CHECK_INTERVAL = timedelta(seconds=1)


class RunMeditation(RunMeditationUseCase):
    def __init__(
        self,
        *,
        platform: VoicePlatform,
        repository: MeditationRepository,
        narrator: Narrator,
        clock: Clock,
    ) -> None:
        self._platform = platform
        self._repository = repository
        self._narrator = narrator
        self._clock = clock
        self._locking: set[asyncio.Task[bool]] = set()

    async def execute(self, session_id: str) -> None:
        try:
            await self._run(session_id)
        except Exception:
            # Without this, a failure would leave the channel locked and the
            # server unable to start another meditation until a restart.
            # (Cancelling, when the bot shuts down, is not an Exception: the
            # client interrupts its meditations itself then.)
            await self._end(session_id, SessionStatus.INTERRUPTED)
            raise

    async def _run(self, session_id: str) -> None:
        session = await self._repository.get(session_id)
        if session is None or session.status not in (SessionStatus.WAITING, SessionStatus.PREPARING):
            return

        # Joining takes a moment, so it is done while the members get ready.
        await self._attempt("join the voice channel", self._narrator.join(session.channel_id))
        session = await self._wait_for_start(session)
        if session is None or session.starts_at is None:
            return
        # Locked as soon as Start is pressed (the user's choice), so that nobody
        # joins during the preparation either.
        if not await self._lock_channel(session):
            return
        # The members have MUTE_TIME to mute, then whoever is not muted is
        # removed (the user's choice). After that, the client removes anyone
        # who unmutes, through RemoveUnmutedPeople.
        assert session.mute_by is not None
        await self._clock.sleep_until(session.mute_by)
        if not await self._is_open(session_id):
            return  # Stopped, or everyone left, while the members were muting.
        await self._attempt("remove the people who are not muted", self._remove_unmuted(session.channel_id))
        await self._clock.sleep_until(session.starts_at)
        if not await self._repository.begin(session_id):
            return  # Stopped, or everyone left, during the preparation.

        for section in SECTIONS:
            await self._clock.sleep_until(session.starts_at + section.starts_after(session.duration))
            for step in section.steps:
                if not await self._in_progress(session_id):
                    return  # Stopped, or everyone left.
                began = self._clock.now()
                await self._attempt("guide the meditation", self._play(session.channel_id, step))
                await self._clock.sleep_until(step.next_step_at(began=began, ended=self._clock.now()))

        await self._clock.sleep_until(session.starts_at + session.duration)
        await self._end(session_id, SessionStatus.COMPLETED)

    async def _wait_for_start(self, session: MeditationSession) -> MeditationSession | None:
        """Wait until the moderator presses Start, and return the session then.

        Return None if it ended meanwhile, after ending it as expired if
        nobody pressed Start in time.
        """
        while session.status is SessionStatus.WAITING:
            now = self._clock.now()
            if now >= session.start_by:
                # Only while still waiting: Start may have been pressed just now.
                await self._end(session.session_id, SessionStatus.EXPIRED, only_while=SessionStatus.WAITING)
            else:
                await self._clock.sleep_until(min(now + START_CHECK_INTERVAL, session.start_by))
            found = await self._repository.get(session.session_id)
            if found is None:
                return None
            session = found
        return session if session.status is SessionStatus.PREPARING else None

    async def _lock_channel(self, session: MeditationSession) -> bool:
        """Lock the channel of a session whose Start was pressed. Return False if it ended meanwhile."""
        current = await self._platform.get_connect_permissions(session.channel_id)
        if current is None:
            await self._end(session.session_id, SessionStatus.ABANDONED)  # The channel was deleted.
            return False

        # The moderator may rejoin, and the bot must stay able to connect:
        # Discord refuses every request about a voice channel the bot cannot
        # connect to, so it could not even unlock it.
        changes, lock = lock_channel(
            current,
            allowed_member_ids={session.moderator_id, await self._platform.bot_member_id()},
        )
        # The lock is saved before it is applied, so that if the bot stops in
        # between, InterruptMeditations still puts the channel back.
        if not await self._repository.save_lock(session.session_id, lock):
            return False  # Stopped, or everyone left, since Start was pressed.

        # Shielded: when a moderator stops the meditation or everyone leaves,
        # the client cancels this run, and cutting the locking short could
        # leave part of the lock in place after the channel was unlocked.
        locking = asyncio.create_task(self._lock(session, changes, lock))
        self._locking.add(locking)  # The event loop keeps only weak references to tasks.
        locking.add_done_callback(self._locking.discard)
        return await asyncio.shield(locking)

    async def _lock(self, session: MeditationSession, changes: Sequence[ConnectPermission], lock: ChannelLock) -> bool:
        try:
            await self._platform.set_connect_permissions(session.channel_id, changes)
        except Exception:
            # Most likely a missing permission. Members are better served by a
            # meditation in an open channel than by none, so it goes on.
            log.exception("Could not lock channel %s; the meditation goes on", session.channel_id)
            await self._attempt("undo part of a lock", self._undo_lock(session.session_id))

        if not await self._is_open(session.session_id):
            # It ended while the channel was being locked, and whoever ended it
            # may have unlocked the channel before it was locked. Unlock it again.
            await self._attempt(
                "unlock the channel again",
                self._platform.set_connect_permissions(session.channel_id, lock.previous),
            )
            return False
        return True

    async def _undo_lock(self, session_id: str) -> None:
        """Put back whatever part of the lock was made. If this fails, the lock is kept for later."""
        session = await self._repository.get(session_id)
        if session is not None:
            await unlock_channel(repository=self._repository, platform=self._platform, session=session)

    async def _remove_unmuted(self, channel_id: int) -> None:
        await remove_unmuted_people(self._platform, channel_id)

    async def _play(self, channel_id: int, step: Step) -> None:
        match step:
            case Say(text=text):
                await self._narrator.say(channel_id, text)
            case RingBell():
                await self._narrator.ring_bell(channel_id)

    async def _in_progress(self, session_id: str) -> bool:
        session = await self._repository.get(session_id)
        return session is not None and session.status is SessionStatus.IN_PROGRESS

    async def _is_open(self, session_id: str) -> bool:
        session = await self._repository.get(session_id)
        return session is not None and session.status.is_open

    async def _end(self, session_id: str, status: SessionStatus, *, only_while: SessionStatus | None = None) -> None:
        await end_session(
            repository=self._repository,
            platform=self._platform,
            narrator=self._narrator,
            clock=self._clock,
            session_id=session_id,
            status=status,
            only_while=only_while,
        )

    @staticmethod
    async def _attempt(what: str, work: Awaitable[None]) -> None:
        """Do something the meditation can go on without, logging a failure.

        A line the guide cannot say, or a channel the bot cannot lock, should
        not end everyone's meditation.
        """
        try:
            await work
        except Exception:
            log.exception("Could not %s", what)
