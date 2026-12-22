"""RemoveUnmutedPeople: from 15 seconds after Start until the end, whoever unmutes, or joins unmuted, is removed."""

import asyncio
from datetime import timedelta

from tests.fakes import CHANNEL_ID, MEMBER_ID, MODERATOR_ID, OTHER_CHANNEL_ID, OTHER_MEMBER_ID, start, stop


def remove_unmuted(bot, channel_id: int = CHANNEL_ID) -> list[int]:
    return asyncio.run(bot.remove_unmuted.execute(channel_id))


def test_nobody_is_removed_while_waiting_for_start(bot):
    asyncio.run(start(bot, then_press_start=False))
    bot.platform.unmuted = {MEMBER_ID}
    bot.clock.advance(timedelta(minutes=5))

    assert remove_unmuted(bot) == []
    assert bot.platform.voice[MEMBER_ID] == CHANNEL_ID


def test_members_have_15_seconds_after_start_to_mute(bot):
    asyncio.run(start(bot))  # Start is pressed at once
    bot.platform.unmuted = {MEMBER_ID}

    bot.clock.advance(timedelta(seconds=14))
    assert remove_unmuted(bot) == []

    bot.clock.advance(timedelta(seconds=1))
    assert remove_unmuted(bot) == [MEMBER_ID]
    assert MEMBER_ID not in bot.platform.voice


def test_anyone_who_unmutes_during_the_meditation_is_removed_even_the_moderator(bot):
    session_id = asyncio.run(start(bot))
    asyncio.run(bot.repository.begin(session_id))
    bot.clock.advance(timedelta(minutes=5))
    assert remove_unmuted(bot) == []  # Everyone is muted.

    bot.platform.unmuted = {MODERATOR_ID}

    assert remove_unmuted(bot) == [MODERATOR_ID]
    assert bot.platform.voice[MEMBER_ID] == CHANNEL_ID


def test_someone_who_joins_unmuted_during_the_meditation_is_removed(bot):
    session_id = asyncio.run(start(bot))
    asyncio.run(bot.repository.begin(session_id))
    bot.platform.voice[OTHER_MEMBER_ID] = CHANNEL_ID  # an admin, whom the lock does not stop
    bot.platform.unmuted = {OTHER_MEMBER_ID}

    assert remove_unmuted(bot) == [OTHER_MEMBER_ID]


def test_nobody_is_removed_once_the_meditation_has_ended(bot):
    session_id = asyncio.run(start(bot))
    asyncio.run(bot.repository.begin(session_id))
    asyncio.run(stop(bot, session_id))
    bot.platform.unmuted = {MEMBER_ID}

    assert remove_unmuted(bot) == []


def test_nobody_is_removed_from_a_channel_without_a_meditation(bot):
    asyncio.run(start(bot))
    bot.clock.advance(timedelta(minutes=1))
    bot.platform.voice[OTHER_MEMBER_ID] = OTHER_CHANNEL_ID
    bot.platform.unmuted = {OTHER_MEMBER_ID}

    assert remove_unmuted(bot, OTHER_CHANNEL_ID) == []


def test_one_member_who_cannot_be_removed_does_not_stop_the_others(bot):
    session_id = asyncio.run(start(bot))
    asyncio.run(bot.repository.begin(session_id))
    bot.platform.unmuted = {MODERATOR_ID, MEMBER_ID}
    remove = bot.platform.remove_unmuted

    async def refusing_the_moderator(channel_id, member_id):
        if member_id == MODERATOR_ID:
            raise PermissionError("Missing Permissions")
        return await remove(channel_id, member_id)

    bot.platform.remove_unmuted = refusing_the_moderator

    assert remove_unmuted(bot) == [MEMBER_ID]
