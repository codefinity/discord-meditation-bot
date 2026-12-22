"""Discord UI for meditations: the /meditate command, the timer, and the timer's Start and Stop buttons.

The timer is one message in the voice channel's text chat. It first asks
members to mute themselves and set Do Not Disturb, and waits for the
moderator to press Start. It then counts down the time left to mute and the
preparation, shows the meditation's progress, and finally how it ended. It is redrawn every few
seconds by editing only that message: Discord limits how often a bot can
edit messages, so it cannot be redrawn every second.
"""

import asyncio
import logging
import math
import re
from datetime import datetime, timedelta
from typing import Any

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.messages import client_of, refuse, reply, report_failure
from bot.core.domain.errors import DomainError
from bot.core.domain.meditation import (
    DURATION_CHOICES,
    MUTE_TIME,
    PREPARATION_TIME,
    START_TIME_LIMIT,
    SessionStatus,
)
from bot.core.ports.driving.commands.meditation import (
    StartCountdownRequest,
    StartMeditationRequest,
    StopMeditationRequest,
)
from bot.core.ports.driving.queries.meditation import (
    GetMeditationTimerRequest,
    GetMeditationTimerUseCase,
    MeditationTimer,
)

log = logging.getLogger(__name__)

# How often the timer is redrawn, and how many squares its bar has.
WAITING_CHECK = 1  # seconds: how often a timer waiting for Start checks whether it was pressed
PREPARATION_STEP = 3  # seconds: one square of the bar
PREPARATION_SQUARES = 10
MUTE_SQUARES = round(MUTE_TIME / timedelta(seconds=PREPARATION_STEP))  # one square every 3 seconds
MUTE_SQUARE = "\N{LARGE RED SQUARE}"
MEDITATION_STEP = 10  # seconds
SQUARES_PER_PART = 4  # The bar shows the meditation's three parts in three colours.
PART_SQUARES = ("\N{LARGE BLUE SQUARE}", "\N{LARGE PURPLE SQUARE}", "\N{LARGE GREEN SQUARE}")
EMPTY_SQUARE = "\N{BLACK LARGE SQUARE}"
# While the guide finishes the closing words after the time is up.
FINISHING_STEP = 2  # seconds

PREPARATION_SECONDS = int(PREPARATION_TIME.total_seconds())
MUTE_SECONDS = int(MUTE_TIME.total_seconds())
MUTED = "\N{SPEAKER WITH CANCELLATION STROKE}"


@app_commands.command(name="meditate", description="Start a guided breathing meditation in your voice channel.")
@app_commands.describe(duration="How long the meditation lasts")
@app_commands.choices(
    duration=[app_commands.Choice(name=f"{minutes} minutes", value=minutes) for minutes in DURATION_CHOICES]
)
@app_commands.guild_only()
async def meditate(interaction: discord.Interaction, duration: app_commands.Choice[int]) -> None:
    # Starting takes a few requests to Discord, which can take longer than the
    # 3 seconds Discord allows for a reply.
    await interaction.response.defer(ephemeral=True, thinking=True)
    client = client_of(interaction)
    request = StartMeditationRequest(
        guild_id=interaction.guild_id or 0,
        actor_id=interaction.user.id,
        duration_minutes=duration.value,
    )
    try:
        started = await client.use_cases.start_meditation.execute(request)
    except DomainError as error:
        await refuse(interaction, error)
        return

    ready = f"Your {duration.value}-minute meditation is ready in <#{started.channel_id}>."
    then = f"The meditation begins {PREPARATION_SECONDS} seconds later."
    if await client.begin_session(started):
        await reply(interaction, f"{ready} When everyone is ready, press **Start** on its timer there. {then}")
    else:
        # Without the timer, this reply is the only place for its buttons.
        await reply(
            interaction,
            f"{ready} I couldn't post its timer in that channel's chat, though. "
            "Check that I can send messages and embed links there.\n\n"
            f"When everyone is ready, press **Start** here. {then}",
            view=timer_buttons(started.session_id, SessionStatus.WAITING),
        )


async def post_timer(channel: discord.VoiceChannel, timer: MeditationTimer) -> discord.Message:
    """Post the timer, with its buttons, in the voice channel's text chat."""
    return await channel.send(
        embed=timer_embed(timer),
        view=timer_buttons(timer.session_id, timer.status),
        allowed_mentions=discord.AllowedMentions.none(),
    )


def timer_buttons(session_id: str, status: SessionStatus) -> discord.ui.View | None:
    """The timer's buttons: Start and Stop while it waits for Start, then Stop until it ends."""
    if not status.is_open:
        return None
    view = discord.ui.View(timeout=None)
    if status is SessionStatus.WAITING:
        view.add_item(StartButton(session_id))
    view.add_item(StopButton(session_id))
    # The buttons registered in setup_hook handle clicks on every timer,
    # including timers posted before a restart. Stopped, the view is sent but
    # discord.py does not keep it in memory, one per message.
    view.stop()
    return view


async def keep_timer(
    message: discord.Message, session_id: str, get_timer: GetMeditationTimerUseCase
) -> None:
    """Redraw the timer until its session ends or the message is deleted."""
    shown: SessionStatus | None = None
    while True:
        timer = await get_timer.execute(GetMeditationTimerRequest(session_id))
        if timer is None:
            return
        # While it waits for Start, the timer looks the same (Discord counts
        # down the time left to press it by itself), so it is checked, not redrawn.
        if timer.status is not SessionStatus.WAITING or shown is not SessionStatus.WAITING:
            if not await show_timer(message, timer):
                return
        shown = timer.status
        if not timer.status.is_open:
            return
        await asyncio.sleep(seconds_until_redraw(timer))


async def show_timer(message: discord.Message, timer: MeditationTimer) -> bool:
    """Redraw the timer, with the buttons for its status. Return False if its message has been deleted."""
    try:
        await message.edit(embed=timer_embed(timer), view=timer_buttons(timer.session_id, timer.status))
    except discord.NotFound:
        return False
    except (discord.HTTPException, discord.RateLimited):
        log.warning("Could not redraw the timer in message %s", message.id, exc_info=True)
    return True


def seconds_until_redraw(timer: MeditationTimer) -> float:
    """How long until the next redraw: on whole steps of the time left, so the clock shows round numbers."""
    if timer.status is SessionStatus.WAITING or timer.starts_at is None or timer.ends_at is None:
        return WAITING_CHECK
    if timer.status is SessionStatus.PREPARING:
        left = (timer.starts_at - timer.as_of).total_seconds()
        # Once the time is up, the meditation begins within moments.
        return _until_next_step(left, PREPARATION_STEP) if left > 0 else 1.0
    left = (timer.ends_at - timer.as_of).total_seconds()
    return _until_next_step(left, MEDITATION_STEP) if left > 0 else FINISHING_STEP


def _until_next_step(left: float, step: int) -> float:
    next_left = (math.ceil(left / step) - 1) * step  # the time left at the next redraw
    return max(left - next_left, 0.05)


def timer_embed(timer: MeditationTimer) -> discord.Embed:
    """The timer as it looks at timer.as_of."""
    if timer.status is SessionStatus.WAITING:
        return _waiting_embed(timer)
    if timer.status is SessionStatus.PREPARING and timer.starts_at is not None:
        return _preparation_embed(timer, timer.starts_at)
    if timer.status is SessionStatus.IN_PROGRESS and timer.starts_at is not None:
        return _meditation_embed(timer, timer.starts_at)
    return _ended_embed(timer)


def _getting_ready(timer: MeditationTimer, *, then: str, rules: str) -> discord.Embed:
    """The timer before the meditation begins, with what happens next, and the rules of the channel."""
    return discord.Embed(
        title="\N{PERSON IN LOTUS POSITION} Get ready to meditate",
        description=(
            f"A **{timer.duration_minutes}-minute** guided breathing meditation "
            f"{then} in this channel.\n\n"
            "\N{SPEAKER WITH CANCELLATION STROKE} **Mute your microphone.**\n"
            "\N{NO ENTRY} **Set your status to Do Not Disturb.**\n\n"
            f"{rules}"
        ),
        colour=discord.Colour.gold(),
    )


def _waiting_embed(timer: MeditationTimer) -> discord.Embed:
    embed = _getting_ready(
        timer,
        then="will begin",
        rules=(
            f"Once Start is pressed, nobody else can join this channel, and everyone has {MUTE_SECONDS} seconds "
            "to mute. Anyone who isn't muted by then, or who unmutes later, is removed from the channel."
        ),
    )
    embed.add_field(
        name="Waiting for Start",
        value=(
            f"When everyone is ready, <@{timer.moderator_id}> presses **Start**, "
            f"and the meditation begins {PREPARATION_SECONDS} seconds later. "
            f"If it isn't started {discord.utils.format_dt(timer.start_by, 'R')}, it's cancelled."
        ),
        inline=False,
    )
    return embed


def _preparation_embed(timer: MeditationTimer, starts_at: datetime) -> discord.Embed:
    left = max(starts_at - timer.as_of, timedelta(0))
    filled = min(math.ceil(left / PREPARATION_TIME * PREPARATION_SQUARES), PREPARATION_SQUARES)
    bar = PART_SQUARES[0] * filled + EMPTY_SQUARE * (PREPARATION_SQUARES - filled)
    embed = _getting_ready(timer, then="is about to begin", rules="Nobody else can join this channel until it ends.")
    embed.add_field(**_mute_field(timer), inline=False)
    embed.add_field(name="Starting in", value=f"{bar}  **{_clock(left)}**", inline=False)
    return embed


def _mute_field(timer: MeditationTimer) -> dict[str, str]:
    """The time left to mute, as a red bar that empties, then the rule that everyone stays muted."""
    mute_left = timer.mute_by - timer.as_of if timer.mute_by is not None else timedelta(0)
    if mute_left <= timedelta(0):
        return {"name": f"{MUTED} Stay muted", "value": "Anyone who unmutes is removed from the channel."}
    filled = min(math.ceil(mute_left / MUTE_TIME * MUTE_SQUARES), MUTE_SQUARES)
    bar = MUTE_SQUARE * filled + EMPTY_SQUARE * (MUTE_SQUARES - filled)
    return {
        "name": f"{MUTED} Mute your microphone now",
        "value": f"{bar}  **{_clock(mute_left)}**\nAnyone who isn't muted then is removed from the channel.",
    }


def _meditation_embed(timer: MeditationTimer, starts_at: datetime) -> discord.Embed:
    duration = timedelta(minutes=timer.duration_minutes)
    ends_at = starts_at + duration
    elapsed = min(max(timer.as_of - starts_at, timedelta(0)), duration)
    part = min(int(elapsed / duration * 3), 2)  # 0, 1 or 2
    embed = discord.Embed(
        title="\N{PERSON IN LOTUS POSITION} Meditation in progress",
        description=(
            f"Part {part + 1} of 3 · **{timer.section or 'Getting started'}**\n"
            f"Ends at {discord.utils.format_dt(ends_at, 't')} "
            f"({discord.utils.format_dt(ends_at, 'R')})\n\n"
            f"{MUTED} Stay muted: anyone who unmutes is removed from the channel."
        ),
        colour=discord.Colour.purple(),
    )
    embed.add_field(
        name="Time left",
        value=f"{progress_bar(elapsed, duration)}  **{_clock(duration - elapsed)}**",
        inline=False,
    )
    return embed


def progress_bar(elapsed: timedelta, duration: timedelta) -> str:
    """A bar that fills from the left as the meditation goes on, one colour for each third."""
    total = SQUARES_PER_PART * 3
    filled = min(math.floor(elapsed / duration * total), total)
    return "".join(
        PART_SQUARES[square // SQUARES_PER_PART] if square < filled else EMPTY_SQUARE
        for square in range(total)
    )


def _ended_embed(timer: MeditationTimer) -> discord.Embed:
    # The time it ran, if it began.
    ran = None
    if timer.starts_at is not None and (timer.ended_at is None or timer.ended_at > timer.starts_at):
        ran = (timer.ended_at or timer.as_of) - timer.starts_at
    # The channel was locked from the moment Start was pressed.
    reopened = " The channel is open again." if timer.starts_at is not None else ""
    match timer.status:
        case SessionStatus.COMPLETED:
            title = "\N{PERSON WITH FOLDED HANDS} Meditation complete"
            description = f"The {timer.duration_minutes}-minute meditation has ended.{reopened}"
            colour = discord.Colour.green()
        case SessionStatus.STOPPED if ran is not None:
            title = "Meditation ended early"
            description = f"<@{timer.ended_by}> ended the meditation after {_clock(ran)}.{reopened}"
            colour = discord.Colour.greyple()
        case SessionStatus.STOPPED:
            title = "Meditation cancelled"
            description = f"<@{timer.ended_by}> cancelled the meditation before it began.{reopened}"
            colour = discord.Colour.greyple()
        case SessionStatus.EXPIRED:
            title = "Meditation cancelled"
            minutes = int(START_TIME_LIMIT.total_seconds() // 60)
            description = f"Start wasn't pressed within {minutes} minutes, so the meditation was cancelled."
            colour = discord.Colour.greyple()
        case SessionStatus.ABANDONED:
            title = "Meditation ended"
            description = f"Everyone left the channel, so the meditation ended.{reopened}"
            colour = discord.Colour.greyple()
        case _:
            title = "Meditation interrupted"
            description = f"The meditation stopped because the bot stopped.{reopened}"
            colour = discord.Colour.greyple()
    return discord.Embed(title=title, description=description, colour=colour)


def _clock(time: timedelta) -> str:
    """The time as minutes and seconds, such as 19:55. A part second counts as a whole one."""
    minutes, seconds = divmod(math.ceil(max(time.total_seconds(), 0)), 60)
    return f"{minutes}:{seconds:02}"


class StartButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"meditation:start:(?P<session_id>[0-9a-f]{32})",
):
    """The timer's Start button. Its custom ID holds the session it starts, so old timers never start a newer one."""

    def __init__(self, session_id: str) -> None:
        super().__init__(
            discord.ui.Button(
                label="Start",
                emoji="\N{BLACK RIGHT-POINTING TRIANGLE}",
                style=discord.ButtonStyle.success,
                custom_id=f"meditation:start:{session_id}",
            )
        )
        self.session_id = session_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> "StartButton":
        return cls(match["session_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            await self._start(interaction)
        except Exception as error:
            await report_failure(interaction, error)

    async def _start(self, interaction: discord.Interaction) -> None:
        client = client_of(interaction)
        request = StartCountdownRequest(session_id=self.session_id, actor_id=interaction.user.id)
        try:
            started = await client.use_cases.start_countdown.execute(request)
        except DomainError as error:
            await refuse(interaction, error)
            return

        # Answer by changing the message the button is on, at once: the
        # countdown appears, and Start goes away.
        changes: dict[str, Any] = {"view": timer_buttons(self.session_id, SessionStatus.PREPARING)}
        if interaction.message is not None and interaction.message.embeds:
            # The timer. keep_timer redraws it from now on.
            timer = await client.use_cases.get_meditation_timer.execute(
                GetMeditationTimerRequest(self.session_id)
            )
            if timer is not None:
                changes["embed"] = timer_embed(timer)
        else:
            # The private reply that stands in for a timer that could not be posted.
            changes["content"] = f"The meditation begins {discord.utils.format_dt(started.starts_at, 'R')}."
        await interaction.response.edit_message(**changes)


class StopButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"meditation:stop:(?P<session_id>[0-9a-f]{32})",
):
    """The timer's Stop button. Its custom ID holds the session it stops, so old timers never stop a newer one."""

    def __init__(self, session_id: str) -> None:
        super().__init__(
            discord.ui.Button(
                label="Stop",
                emoji="\N{BLACK SQUARE FOR STOP}",
                style=discord.ButtonStyle.secondary,
                custom_id=f"meditation:stop:{session_id}",
            )
        )
        self.session_id = session_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> "StopButton":
        return cls(match["session_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            await self._stop(interaction)
        except Exception as error:
            await report_failure(interaction, error)

    async def _stop(self, interaction: discord.Interaction) -> None:
        # Unlocking the channel and leaving it can take more than 3 seconds.
        await interaction.response.defer(ephemeral=True, thinking=True)
        client = client_of(interaction)
        request = StopMeditationRequest(session_id=self.session_id, actor_id=interaction.user.id)
        try:
            await client.use_cases.stop_meditation.execute(request)
        except DomainError as error:
            await refuse(interaction, error)
            return
        await client.finish_session(self.session_id, message=interaction.message)
        await reply(interaction, "You stopped the meditation.")
