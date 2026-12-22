"""The timer's Start button: the member who started the meditation begins its 30-second countdown."""

import asyncio
from datetime import timedelta

import pytest

from bot.core.domain.errors import MeditationAlreadyStarted, MeditationNotRunning, NotYourMeditation
from bot.core.domain.meditation import SessionStatus
from bot.core.ports.driving.commands.meditation import StartCountdownRequest
from tests.fakes import MEMBER_ID, MODERATOR_ID, NOW, press_start, start, stop


def test_pressing_start_begins_the_countdown_to_the_meditation(bot):
    session_id = asyncio.run(start(bot, then_press_start=False))
    bot.clock.advance(timedelta(minutes=3))  # everyone takes their time

    started = asyncio.run(
        bot.start_countdown.execute(StartCountdownRequest(session_id=session_id, actor_id=MODERATOR_ID))
    )

    session = bot.repository.sessions[session_id]
    assert session.status is SessionStatus.PREPARING
    assert session.starts_at == NOW + timedelta(minutes=3, seconds=30)  # 30 seconds to get ready
    assert started.starts_at == session.starts_at
    assert session.ends_at == session.starts_at + timedelta(minutes=20)


def test_only_the_member_who_started_it_can_press_start(bot):
    session_id = asyncio.run(start(bot, then_press_start=False))

    with pytest.raises(NotYourMeditation) as refused:
        asyncio.run(press_start(bot, session_id, actor_id=MEMBER_ID))

    assert refused.value.moderator_id == MODERATOR_ID
    assert bot.repository.sessions[session_id].status is SessionStatus.WAITING


def test_start_works_once(bot):
    session_id = asyncio.run(start(bot, then_press_start=False))
    asyncio.run(press_start(bot, session_id))
    starts_at = bot.repository.sessions[session_id].starts_at
    bot.clock.advance(timedelta(seconds=10))

    with pytest.raises(MeditationAlreadyStarted):
        asyncio.run(press_start(bot, session_id))

    assert bot.repository.sessions[session_id].starts_at == starts_at  # The countdown goes on.


def test_start_does_nothing_once_the_meditation_has_ended(bot):
    session_id = asyncio.run(start(bot, then_press_start=False))
    asyncio.run(stop(bot, session_id))

    with pytest.raises(MeditationNotRunning):
        asyncio.run(press_start(bot, session_id))

    with pytest.raises(MeditationNotRunning):
        asyncio.run(press_start(bot, "f" * 32))  # unknown


@pytest.mark.parametrize(
    ("meanwhile", "refusal"),
    [
        (SessionStatus.PREPARING, MeditationAlreadyStarted),  # another press got there first
        (SessionStatus.EXPIRED, MeditationNotRunning),  # the time to press Start ran out
    ],
)
def test_a_press_that_loses_a_race_changes_nothing(bot, meanwhile, refusal):
    session_id = asyncio.run(start(bot, then_press_start=False))
    waiting = bot.repository.sessions[session_id]
    # Between this press reading the session and recording it, the other one wins.
    if meanwhile is SessionStatus.PREPARING:
        asyncio.run(press_start(bot, session_id))
    else:
        asyncio.run(bot.repository.end(session_id, status=meanwhile, ended_at=NOW))
    after = bot.repository.sessions[session_id]
    reads = iter([waiting])
    read = bot.repository.get

    async def read_stale_first(sid):
        return next(reads, None) or await read(sid)

    bot.repository.get = read_stale_first

    with pytest.raises(refusal):
        asyncio.run(press_start(bot, session_id))

    assert bot.repository.sessions[session_id] == after
