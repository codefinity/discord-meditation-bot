"""GetMeditationTimer: what the timer shows, read from the read side."""

import asyncio
from datetime import timedelta

from bot.core.domain.meditation import SessionStatus
from bot.core.ports.driving.queries.meditation import GetMeditationTimerRequest
from tests.fakes import CHANNEL_ID, MODERATOR_ID, NOW, start

STARTS_AT = NOW + timedelta(seconds=30)


def timer(bot, session_id):
    return asyncio.run(bot.get_timer.execute(GetMeditationTimerRequest(session_id)))


def test_an_unknown_meditation_has_no_timer(bot):
    assert timer(bot, "0" * 32) is None


def test_a_preparing_meditation_shows_when_it_begins_and_ends(bot):
    session_id = asyncio.run(start(bot, 30))
    bot.clock.advance(timedelta(seconds=12))

    shown = timer(bot, session_id)

    assert shown.status is SessionStatus.PREPARING
    assert (shown.channel_id, shown.moderator_id, shown.duration_minutes) == (CHANNEL_ID, MODERATOR_ID, 30)
    assert shown.starts_at == STARTS_AT
    assert shown.mute_by == STARTS_AT - timedelta(seconds=15)  # 15 seconds after Start
    assert shown.ends_at == STARTS_AT + timedelta(minutes=30)
    assert shown.as_of == NOW + timedelta(seconds=12)
    assert shown.section is None


def test_a_running_meditation_shows_the_section_under_way(bot):
    session_id = asyncio.run(start(bot, 30))
    asyncio.run(bot.repository.begin(session_id))

    def section_after(minutes: float) -> str | None:
        bot.clock.current = STARTS_AT + timedelta(minutes=minutes)
        return timer(bot, session_id).section

    assert section_after(0) == "Counting after each breath"
    assert section_after(12) == "Counting before each breath"
    assert section_after(16) == "Following the breath"
    assert section_after(25) == "The breath's first point of contact"
    assert section_after(29.5) == "Closing"


def test_an_ended_meditation_shows_how_it_ended(bot):
    session_id = asyncio.run(start(bot))
    ended_at = NOW + timedelta(minutes=5)
    asyncio.run(
        bot.repository.end(session_id, status=SessionStatus.STOPPED, ended_at=ended_at, ended_by=MODERATOR_ID)
    )

    shown = timer(bot, session_id)

    assert (shown.status, shown.ended_at, shown.ended_by, shown.section) == (
        SessionStatus.STOPPED,
        ended_at,
        MODERATOR_ID,
        None,
    )
