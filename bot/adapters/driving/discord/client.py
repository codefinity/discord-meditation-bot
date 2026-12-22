"""The Discord client: receives commands and events from Discord and hands them to the core (driving adapter)."""

import asyncio
import logging
from collections.abc import Awaitable, Coroutine
from dataclasses import dataclass
from typing import Any

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.meditation import (
    StartButton,
    StopButton,
    keep_timer,
    meditate,
    post_timer,
    show_timer,
)
from bot.adapters.driving.discord.ui.messages import report_failure
from bot.adapters.driving.discord.use_cases import UseCases
from bot.core.ports.driving.commands.meditation import MeditationStarted
from bot.core.ports.driving.queries.meditation import GetMeditationTimerRequest

log = logging.getLogger(__name__)


@dataclass
class _RunningSession:
    """What the client does for a meditation it is guiding."""

    message: discord.Message | None  # the timer
    run: asyncio.Task[None] | None = None  # RunMeditation
    timer: asyncio.Task[None] | None = None  # redraws the timer


class MeditationClient(discord.Client):
    def __init__(self) -> None:
        intents = discord.Intents.none()
        intents.guilds = True  # servers, channels and roles
        intents.voice_states = True  # who is in which voice channel
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self._use_cases: UseCases | None = None
        self._sessions: dict[str, _RunningSession] = {}
        # asyncio keeps only weak references to tasks, so they are kept here
        # until they finish.
        self._tasks: set[asyncio.Task[Any]] = set()
        self._interrupted_leftovers = False
        self._shutting_down = False

    # The use cases need a VoicePlatform and a Narrator, which need this
    # client, so main.py sets them after creating the client.
    @property
    def use_cases(self) -> UseCases:
        if self._use_cases is None:
            raise RuntimeError("main.py must set use_cases before the bot starts")
        return self._use_cases

    @use_cases.setter
    def use_cases(self, use_cases: UseCases) -> None:
        self._use_cases = use_cases

    async def setup_hook(self) -> None:
        self.tree.add_command(meditate)
        self.tree.error(self._on_command_error)
        # Handle clicks on every timer's buttons, including timers posted
        # before a restart.
        self.add_dynamic_items(StartButton, StopButton)
        commands = await self.tree.sync()
        log.info("Registered the slash commands: %s", ", ".join(f"/{c.name}" for c in commands))

    async def on_ready(self) -> None:
        log.info("Connected to Discord as %s, in %d servers", self.user, len(self.guilds))
        if not self._interrupted_leftovers:
            # Only once: on_ready runs again after Discord drops the connection,
            # and the meditations running then must go on.
            self._interrupted_leftovers = True
            await _log_failure(
                "interrupt the meditations left from before the bot started",
                self.use_cases.interrupt_meditations.execute(),
            )

    async def on_voice_state_update(
        self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState
    ) -> None:
        if before.channel is not None and before.channel != after.channel:
            await self._end_if_abandoned(before.channel.id)
        # Someone joined a channel, or unmuted, deafened, started a stream...:
        # the core removes them if they must be muted and are not.
        if after.channel is not None and not member.bot:
            await self._remove_if_unmuted(after.channel.id)

    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        await self._end_if_abandoned(channel.id)

    async def _end_if_abandoned(self, channel_id: int) -> None:
        try:
            session_id = await self.use_cases.end_abandoned_meditation.execute(channel_id)
        except Exception:
            log.exception("Could not check whether channel %s still has anyone in it", channel_id)
            return
        if session_id is not None:
            await self.finish_session(session_id)

    async def _remove_if_unmuted(self, channel_id: int) -> None:
        try:
            await self.use_cases.remove_unmuted_people.execute(channel_id)
        except Exception:
            log.exception("Could not remove the people who are not muted from channel %s", channel_id)

    async def begin_session(self, started: MeditationStarted) -> bool:
        """Post the timer in the voice channel's text chat and start guiding the meditation.

        Return whether the timer could be posted. The meditation runs either way.
        """
        message = None
        channel = self.get_channel(started.channel_id)
        try:
            if not isinstance(channel, discord.VoiceChannel):
                raise LookupError(f"Voice channel {started.channel_id} not found")
            timer = await self.use_cases.get_meditation_timer.execute(
                GetMeditationTimerRequest(started.session_id)
            )
            if timer is None:
                raise LookupError(f"Meditation {started.session_id} not found")
            message = await post_timer(channel, timer)
        except (discord.HTTPException, LookupError):
            log.exception("Could not post the timer for the meditation in channel %s", started.channel_id)

        running = _RunningSession(message=message)
        self._sessions[started.session_id] = running
        running.run = self._spawn(self._guide(started.session_id))
        if message is not None:
            running.timer = self._spawn(
                _log_failure(
                    "redraw a timer",
                    keep_timer(message, started.session_id, self.use_cases.get_meditation_timer),
                )
            )
        return message is not None

    async def _guide(self, session_id: str) -> None:
        await _log_failure("guide a meditation", self.use_cases.run_meditation.execute(session_id))
        await self.finish_session(session_id)

    async def finish_session(self, session_id: str, *, message: discord.Message | None = None) -> None:
        """Stop guiding and timing a session that has ended, and show how it ended on its timer."""
        running = self._sessions.pop(session_id, None)
        if running is not None:
            for task in (running.run, running.timer):
                if task is not None and task is not asyncio.current_task():
                    task.cancel()
            message = message or running.message
        if message is None:
            return
        try:
            timer = await self.use_cases.get_meditation_timer.execute(GetMeditationTimerRequest(session_id))
        except Exception:
            log.exception("Could not read meditation %s", session_id)
            return
        if timer is not None:
            await show_timer(message, timer)

    async def close(self) -> None:
        # Unlock the channels of the meditations still running, instead of
        # leaving them locked until the bot starts again. Only a client that
        # is running meditations got as far as on_ready, so its cache is full.
        if not self._shutting_down and self._sessions:
            self._shutting_down = True
            for running in self._sessions.values():
                if running.run is not None:
                    running.run.cancel()
            await _log_failure(
                "interrupt the running meditations", self.use_cases.interrupt_meditations.execute()
            )
            for session_id in list(self._sessions):
                await _log_failure("show a meditation's end", self.finish_session(session_id))
        await super().close()

    def _spawn(self, work: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _on_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        original = error.original if isinstance(error, app_commands.CommandInvokeError) else error
        await report_failure(interaction, original)


async def _log_failure(what: str, work: Awaitable[None]) -> None:
    """Run one piece of work, logging a failure so the next piece still runs."""
    try:
        await work
    except Exception:
        log.exception("Could not %s", what)
