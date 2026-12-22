"""The work the bot does by itself: ending meditations nobody is left in, and after a restart."""

import asyncio

from bot.core.domain.channel_lock import ChannelLock, ConnectPermission, TargetKind
from bot.core.domain.meditation import SessionStatus, new_session
from tests.fakes import (
    BOT_ID,
    CHANNEL_ID,
    EVERYONE_ID,
    GUILD_ID,
    MEMBER_ID,
    MODERATOR_ID,
    NOW,
    OTHER_CHANNEL_ID,
    start,
)

LOCK = ChannelLock(previous=(ConnectPermission(EVERYONE_ID, TargetKind.EVERYONE, None),))


def locked(bot, session_id: str, *, begun: bool = True) -> None:
    """Lock the channel of a session whose Start was pressed, and unless begun is False, make it in progress."""
    asyncio.run(bot.repository.save_lock(session_id, LOCK))
    if begun:
        asyncio.run(bot.repository.begin(session_id))
    bot.platform.permissions[CHANNEL_ID][EVERYONE_ID] = ConnectPermission(
        EVERYONE_ID, TargetKind.EVERYONE, False
    )


# --- EndAbandonedMeditation ---


def test_the_meditation_ends_when_the_last_person_leaves(bot):
    session_id = asyncio.run(start(bot))
    locked(bot, session_id)
    bot.platform.voice[BOT_ID] = CHANNEL_ID  # The bot does not count.
    del bot.platform.voice[MODERATOR_ID]
    del bot.platform.voice[MEMBER_ID]

    ended = asyncio.run(bot.end_abandoned.execute(CHANNEL_ID))

    assert ended == session_id
    assert bot.repository.sessions[session_id].status is SessionStatus.ABANDONED
    assert bot.platform.connect(CHANNEL_ID)[EVERYONE_ID] is None
    assert bot.narrator.events[-1][1] == "leave"


def test_the_meditation_goes_on_while_anyone_is_left(bot):
    session_id = asyncio.run(start(bot))
    del bot.platform.voice[MODERATOR_ID]  # The moderator may leave.

    assert asyncio.run(bot.end_abandoned.execute(CHANNEL_ID)) is None
    assert bot.repository.sessions[session_id].status is SessionStatus.PREPARING


def test_a_deleted_channel_ends_its_meditation(bot):
    session_id = asyncio.run(start(bot))
    del bot.platform.permissions[CHANNEL_ID]

    assert asyncio.run(bot.end_abandoned.execute(CHANNEL_ID)) == session_id
    assert bot.repository.sessions[session_id].status is SessionStatus.ABANDONED


def test_leaving_a_channel_without_a_meditation_does_nothing(bot):
    bot.platform.add_channel(OTHER_CHANNEL_ID)

    assert asyncio.run(bot.end_abandoned.execute(OTHER_CHANNEL_ID)) is None
    assert bot.narrator.events == []


# --- InterruptMeditations ---


def test_meditations_left_open_are_interrupted_and_their_channels_unlocked(bot):
    session_id = asyncio.run(start(bot))
    locked(bot, session_id)

    asyncio.run(bot.interrupt.execute())

    session = bot.repository.sessions[session_id]
    assert session.status is SessionStatus.INTERRUPTED
    assert session.lock is None
    assert bot.platform.connect(CHANNEL_ID)[EVERYONE_ID] is None


def test_a_meditation_interrupted_during_the_preparation_has_its_channel_unlocked(bot):
    # The channel is locked as soon as Start is pressed, 30 seconds before the meditation begins.
    session_id = asyncio.run(start(bot))
    locked(bot, session_id, begun=False)

    asyncio.run(bot.interrupt.execute())

    session = bot.repository.sessions[session_id]
    assert session.status is SessionStatus.INTERRUPTED
    assert session.lock is None
    assert bot.platform.connect(CHANNEL_ID)[EVERYONE_ID] is None


def test_a_meditation_that_ended_with_its_channel_still_locked_is_unlocked(bot):
    session_id = asyncio.run(start(bot))
    locked(bot, session_id)
    asyncio.run(bot.repository.end(session_id, status=SessionStatus.COMPLETED, ended_at=NOW))

    asyncio.run(bot.interrupt.execute())

    session = bot.repository.sessions[session_id]
    assert session.status is SessionStatus.COMPLETED  # unchanged
    assert session.lock is None
    assert bot.platform.connect(CHANNEL_ID)[EVERYONE_ID] is None


def test_one_failing_meditation_does_not_stop_the_others(bot):
    # Two servers, each with a meditation left open; the first one's unlock fails.
    first = asyncio.run(start(bot))
    locked(bot, first)
    second = new_session(
        session_id="b" * 32,
        guild_id=GUILD_ID + 1,
        channel_id=OTHER_CHANNEL_ID,
        moderator_id=MODERATOR_ID,
        duration_minutes=20,
        now=NOW,
    )
    asyncio.run(bot.repository.add(second))
    calls = []

    async def fail_once(channel_id, permissions):
        calls.append(channel_id)
        if len(calls) == 1:
            raise PermissionError("Missing Permissions")

    bot.platform.set_connect_permissions = fail_once

    asyncio.run(bot.interrupt.execute())

    assert bot.repository.sessions[first].lock is not None  # kept, to try again next time
    assert bot.repository.sessions[second.session_id].status is SessionStatus.INTERRUPTED
