"""The timer drawn in the voice channel's text chat: waiting for Start, preparation, progress, and how it ended."""

import asyncio
from datetime import UTC, datetime, timedelta

import discord
import pytest

from bot.adapters.driving.discord.ui.meditation import (
    progress_bar,
    seconds_until_redraw,
    timer_buttons,
    timer_embed,
)
from bot.core.domain.meditation import SessionStatus
from bot.core.ports.driving.queries.meditation import MeditationTimer

CREATED_AT = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)  # /meditate
STARTS_AT = CREATED_AT + timedelta(seconds=30)  # if Start is pressed at once
MUTE_BY = CREATED_AT + timedelta(seconds=15)  # everyone must be muted 15 seconds after Start
SESSION_ID = "a" * 32
BLUE, PURPLE, GREEN, RED, EMPTY = "🟦", "🟪", "🟩", "🟥", "⬛"


def timer(status=SessionStatus.PREPARING, *, at: float, minutes=20, ended_after=None, section=None, started=True):
    """The timer `at` seconds after the meditation begins (negative: before).

    Unless started is False, Start was pressed at once after /meditate.
    """
    return MeditationTimer(
        session_id=SESSION_ID,
        channel_id=10,
        moderator_id=100,
        status=status,
        duration_minutes=minutes,
        start_by=CREATED_AT + timedelta(minutes=10),
        starts_at=STARTS_AT if started else None,
        mute_by=MUTE_BY if started else None,
        ends_at=STARTS_AT + timedelta(minutes=minutes) if started else None,
        ended_at=STARTS_AT + timedelta(seconds=ended_after) if ended_after is not None else None,
        ended_by=100 if status is SessionStatus.STOPPED else None,
        as_of=STARTS_AT + timedelta(seconds=at),
        section=section,
    )


@pytest.mark.parametrize(
    ("before_start", "bar", "clock"),
    [
        (30, BLUE * 10, "0:30"),
        (27, BLUE * 9 + EMPTY, "0:27"),
        (15, BLUE * 5 + EMPTY * 5, "0:15"),
        (2.5, BLUE + EMPTY * 9, "0:03"),
        (0, EMPTY * 10, "0:00"),
        (-2, EMPTY * 10, "0:00"),  # a late redraw
    ],
)
def test_the_preparation_counts_down_30_seconds(before_start, bar, clock):
    embed = timer_embed(timer(at=-before_start))
    [field] = [f for f in embed.fields if f.name == "Starting in"]
    assert field.value == f"{bar}  **{clock}**"
    assert embed.colour == discord.Colour.gold()


@pytest.mark.parametrize(
    ("before_start", "bar", "clock"),
    [
        (30, RED * 5, "0:15"),  # Start was just pressed
        (27, RED * 4 + EMPTY, "0:12"),
        (16, RED + EMPTY * 4, "0:01"),
    ],
)
def test_after_start_the_timer_counts_down_15_seconds_to_mute(before_start, bar, clock):
    embed = timer_embed(timer(at=-before_start))
    [mute, starting] = embed.fields
    assert mute.name.endswith("Mute your microphone now")
    assert mute.value == f"{bar}  **{clock}**\nAnyone who isn't muted then is removed from the channel."
    assert starting.name == "Starting in"


@pytest.mark.parametrize("before_start", [15, 3, 0])
def test_once_the_time_to_mute_is_up_the_timer_says_to_stay_muted(before_start):
    embed = timer_embed(timer(at=-before_start))
    [mute, starting] = embed.fields
    assert mute.name.endswith("Stay muted")
    assert mute.value == "Anyone who unmutes is removed from the channel."


@pytest.mark.parametrize(
    ("status", "lock"),
    [
        (
            SessionStatus.WAITING,
            "Once Start is pressed, nobody else can join this channel, and everyone has 15 seconds to mute. "
            "Anyone who isn't muted by then, or who unmutes later, is removed from the channel.",
        ),
        (SessionStatus.PREPARING, "Nobody else can join this channel until it ends."),
    ],
)
def test_before_it_begins_it_asks_members_to_mute_and_says_when_the_channel_is_locked(status, lock):
    description = timer_embed(timer(status, at=-30, started=status is not SessionStatus.WAITING)).description
    assert "Mute your microphone" in description
    assert "Do Not Disturb" in description
    assert description.endswith(lock)


def test_while_it_waits_it_says_who_presses_start_and_until_when():
    embed = timer_embed(timer(SessionStatus.WAITING, at=-60, started=False))
    [field] = embed.fields
    assert field.name == "Waiting for Start"
    assert "<@100> presses **Start**" in field.value
    assert "begins 30 seconds later" in field.value
    # Discord shows the time left to press it, and counts it down by itself.
    start_by = int((CREATED_AT + timedelta(minutes=10)).timestamp())
    assert f"<t:{start_by}:R>, it's cancelled" in field.value
    assert embed.colour == discord.Colour.gold()


@pytest.mark.parametrize(
    ("status", "buttons"),
    [
        (SessionStatus.WAITING, ["start", "stop"]),
        (SessionStatus.PREPARING, ["stop"]),
        (SessionStatus.IN_PROGRESS, ["stop"]),
        (SessionStatus.COMPLETED, None),
        (SessionStatus.EXPIRED, None),
    ],
)
def test_start_is_offered_only_until_it_is_pressed_and_stop_until_the_end(status, buttons):
    async def custom_ids():
        view = timer_buttons(SESSION_ID, status)
        return None if view is None else [item.custom_id for item in view.children]

    expected = None if buttons is None else [f"meditation:{button}:{SESSION_ID}" for button in buttons]
    assert asyncio.run(custom_ids()) == expected


@pytest.mark.parametrize(
    ("minutes_in", "bar"),
    [
        (0, EMPTY * 12),
        (1.67, BLUE + EMPTY * 11),
        (6 + 40 / 60, BLUE * 4 + EMPTY * 8),  # the first third is over
        (10, BLUE * 4 + PURPLE * 2 + EMPTY * 6),
        (13 + 20 / 60, BLUE * 4 + PURPLE * 4 + EMPTY * 4),
        (20, BLUE * 4 + PURPLE * 4 + GREEN * 4),
    ],
)
def test_the_progress_bar_fills_with_a_colour_for_each_third(minutes_in, bar):
    assert progress_bar(timedelta(minutes=minutes_in), timedelta(minutes=20)) == bar


def test_a_running_meditation_shows_its_part_section_and_time_left():
    embed = timer_embed(
        timer(SessionStatus.IN_PROGRESS, at=10 * 60 + 5, section="Following the breath")
    )
    assert embed.description.startswith("Part 2 of 3 · **Following the breath**")
    assert embed.description.endswith("Stay muted: anyone who unmutes is removed from the channel.")
    [field] = embed.fields
    assert field.value.endswith("**9:55**")


@pytest.mark.parametrize(
    ("status", "ended_after", "title"),
    [
        (SessionStatus.COMPLETED, 1200, "Meditation complete"),
        (SessionStatus.STOPPED, 300, "Meditation ended early"),
        (SessionStatus.STOPPED, -10, "Meditation cancelled"),
        (SessionStatus.ABANDONED, 400, "Meditation ended"),
        (SessionStatus.INTERRUPTED, 500, "Meditation interrupted"),
    ],
)
def test_the_timer_shows_how_the_meditation_ended(status, ended_after, title):
    embed = timer_embed(timer(status, at=ended_after, ended_after=ended_after))
    assert embed.title.endswith(title)
    assert embed.fields == []


def test_a_meditation_nobody_started_says_it_was_cancelled():
    embed = timer_embed(timer(SessionStatus.EXPIRED, at=0, ended_after=0, started=False))
    assert embed.title == "Meditation cancelled"
    assert embed.description == "Start wasn't pressed within 10 minutes, so the meditation was cancelled."


def test_a_meditation_stopped_before_start_says_it_was_cancelled():
    embed = timer_embed(timer(SessionStatus.STOPPED, at=0, ended_after=0, started=False))
    assert embed.description == "<@100> cancelled the meditation before it began."


def test_a_meditation_stopped_during_the_preparation_says_the_channel_is_open_again():
    # Start was pressed, so the channel was locked, but the meditation had not begun.
    embed = timer_embed(timer(SessionStatus.STOPPED, at=-10, ended_after=-10))
    assert embed.title == "Meditation cancelled"
    assert embed.description == "<@100> cancelled the meditation before it began. The channel is open again."


def test_an_early_stop_says_who_stopped_it_and_when():
    embed = timer_embed(timer(SessionStatus.STOPPED, at=300, ended_after=300))
    assert embed.description == "<@100> ended the meditation after 5:00. The channel is open again."


@pytest.mark.parametrize(
    ("status", "at", "wait"),
    [
        (SessionStatus.WAITING, -60, 1),  # checked for Start every second, not redrawn
        (SessionStatus.PREPARING, -30, 3),  # 0:30 -> 0:27
        (SessionStatus.PREPARING, -28.5, 1.5),  # back on whole steps
        (SessionStatus.PREPARING, 0.2, 1),  # the meditation begins within moments
        (SessionStatus.IN_PROGRESS, 0, 10),
        (SessionStatus.IN_PROGRESS, 4, 6),
        (SessionStatus.IN_PROGRESS, 1200 + 3, 2),  # the closing words are finishing
    ],
)
def test_the_timer_is_redrawn_on_whole_steps(status, at, wait):
    started = status is not SessionStatus.WAITING
    assert seconds_until_redraw(timer(status, at=at, started=started)) == pytest.approx(wait)
