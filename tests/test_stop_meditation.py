"""The timer's Stop button: the member who started a meditation ends it early."""

import asyncio

import pytest

from bot.core.domain.errors import MeditationNotRunning, NotYourMeditation
from bot.core.domain.meditation import SessionStatus
from tests.fakes import (
    CHANNEL_ID,
    EVERYONE_ID,
    MEMBER_ID,
    MODERATOR_ID,
    OTHER_MEMBER_ID,
    begin_locked,
    start,
    stop,
)


def started_and_locked(bot) -> str:
    """A meditation that has begun: its channel is locked."""

    async def scenario():
        session_id = await start(bot)
        await begin_locked(bot, session_id)
        return session_id

    return asyncio.run(scenario())


def test_the_member_who_started_it_can_stop_it(bot):
    session_id = started_and_locked(bot)

    asyncio.run(stop(bot, session_id, actor_id=MODERATOR_ID))

    session = bot.repository.sessions[session_id]
    assert session.status is SessionStatus.STOPPED
    assert session.ended_by == MODERATOR_ID
    assert session.lock is None
    assert bot.platform.connect(CHANNEL_ID)[EVERYONE_ID] is None  # @everyone may join again
    assert bot.narrator.events[-1][1] == "leave"


def test_a_meditation_can_be_cancelled_during_its_preparation(bot):
    session_id = asyncio.run(start(bot))

    asyncio.run(stop(bot, session_id))

    assert bot.repository.sessions[session_id].status is SessionStatus.STOPPED


@pytest.mark.parametrize("actor_id", [MEMBER_ID, OTHER_MEMBER_ID], ids=["in the channel", "elsewhere"])
def test_nobody_else_can_stop_it(bot, actor_id):
    session_id = started_and_locked(bot)

    with pytest.raises(NotYourMeditation) as refused:
        asyncio.run(stop(bot, session_id, actor_id=actor_id))

    assert refused.value.moderator_id == MODERATOR_ID  # who can
    session = bot.repository.sessions[session_id]
    assert session.status is SessionStatus.IN_PROGRESS
    assert bot.platform.connect(CHANNEL_ID)[EVERYONE_ID] is False  # still locked
    assert bot.narrator.events == []


def test_a_meditation_can_be_stopped_only_once(bot):
    session_id = started_and_locked(bot)
    asyncio.run(stop(bot, session_id))

    with pytest.raises(MeditationNotRunning):
        asyncio.run(stop(bot, session_id))


def test_anyone_clicking_stop_on_an_ended_meditation_is_told_it_has_ended(bot):
    session_id = started_and_locked(bot)
    asyncio.run(stop(bot, session_id))

    with pytest.raises(MeditationNotRunning):
        asyncio.run(stop(bot, session_id, actor_id=MEMBER_ID))


def test_an_unknown_meditation_cannot_be_stopped(bot):
    with pytest.raises(MeditationNotRunning):
        asyncio.run(stop(bot, "0" * 32))
