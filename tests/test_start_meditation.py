"""/meditate: any member starts a meditation in their voice channel, and becomes its moderator."""

import asyncio
from datetime import timedelta

import pytest

from bot.core.domain.errors import (
    CannotSpeakInChannel,
    InvalidDuration,
    MeditationAlreadyRunning,
    NotInVoiceChannel,
)
from bot.core.domain.meditation import SessionStatus
from bot.core.ports.driving.commands.meditation import StartMeditationRequest
from tests.fakes import (
    CHANNEL_ID,
    GUILD_ID,
    MEMBER_ID,
    MODERATOR_ID,
    NOW,
    OTHER_CHANNEL_ID,
    OTHER_MEMBER_ID,
    start,
)


@pytest.mark.parametrize("minutes", [20, 30, 45, 60])
def test_a_member_sets_up_a_meditation_in_their_voice_channel_to_begin_when_they_press_start(bot, minutes):
    session_id = asyncio.run(start(bot, minutes, then_press_start=False))

    session = bot.repository.sessions[session_id]
    assert session.status is SessionStatus.WAITING
    assert (session.guild_id, session.channel_id, session.moderator_id) == (GUILD_ID, CHANNEL_ID, MODERATOR_ID)
    assert session.duration_minutes == minutes
    assert session.created_at == NOW
    assert session.starts_at is None  # until Start is pressed
    assert session.ends_at is None
    assert session.start_by == NOW + timedelta(minutes=10)


def test_it_returns_the_session_its_channel_and_until_when_it_can_be_started(bot):
    request = StartMeditationRequest(guild_id=GUILD_ID, actor_id=MODERATOR_ID, duration_minutes=30)
    started = asyncio.run(bot.start.execute(request))

    assert started.session_id in bot.repository.sessions
    assert started.channel_id == CHANNEL_ID
    assert started.start_by == NOW + timedelta(minutes=10)


def test_any_member_can_start_one_and_becomes_its_moderator(bot):
    # MEMBER_ID has no special role.
    session_id = asyncio.run(start(bot, actor_id=MEMBER_ID))

    assert bot.repository.sessions[session_id].moderator_id == MEMBER_ID


@pytest.mark.parametrize("minutes", [0, 10, 25, 90])
def test_only_the_lengths_on_offer_are_accepted(bot, minutes):
    with pytest.raises(InvalidDuration):
        asyncio.run(start(bot, minutes))


def test_the_member_must_be_in_a_voice_channel(bot):
    del bot.platform.voice[MODERATOR_ID]
    with pytest.raises(NotInVoiceChannel):
        asyncio.run(start(bot))


def test_it_is_refused_where_the_bot_may_not_speak(bot):
    # As in a meditation channel that denies Speak to @everyone, the bot included.
    bot.platform.silenced_channels.add(CHANNEL_ID)

    with pytest.raises(CannotSpeakInChannel) as refused:
        asyncio.run(start(bot))

    assert refused.value.channel_id == CHANNEL_ID
    assert bot.repository.sessions == {}  # Nothing starts, so the channel is never locked.


@pytest.mark.parametrize("pressed_start", [False, True])
def test_a_server_has_one_meditation_at_a_time(bot, pressed_start):
    asyncio.run(start(bot, then_press_start=pressed_start))
    bot.platform.add_channel(OTHER_CHANNEL_ID)
    bot.platform.voice[OTHER_MEMBER_ID] = OTHER_CHANNEL_ID

    with pytest.raises(MeditationAlreadyRunning) as refused:
        asyncio.run(start(bot, actor_id=OTHER_MEMBER_ID))

    assert refused.value.channel_id == CHANNEL_ID  # where the running one is


def test_a_new_meditation_can_start_once_the_last_one_ended(bot):
    first = asyncio.run(start(bot))
    asyncio.run(bot.repository.end(first, status=SessionStatus.COMPLETED, ended_at=NOW))

    second = asyncio.run(start(bot))

    assert second != first
    assert bot.repository.sessions[second].status is SessionStatus.PREPARING
