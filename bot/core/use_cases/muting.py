"""Removing the people who are not muted from a meditation's channel, shared by the commands that do it.

From MUTE_TIME after Start until the meditation ends, everyone in its channel
must be muted (the user's choice). RunMeditation removes whoever is not muted
when the time to mute runs out; RemoveUnmutedPeople removes anyone who
unmutes, or joins unmuted, after that.
"""

import logging

from bot.core.ports.driven.voice_platform import VoicePlatform

log = logging.getLogger(__name__)


async def remove_unmuted_people(platform: VoicePlatform, channel_id: int) -> list[int]:
    """Disconnect everyone in the voice channel who is not muted, and return their IDs.

    A member who cannot be removed is logged, and the others are still removed.
    """
    removed: list[int] = []
    for member_id in await platform.unmuted_people(channel_id):
        try:
            if await platform.remove_unmuted(channel_id, member_id):
                removed.append(member_id)
        except Exception:
            log.exception("Could not remove member %s, who is not muted, from channel %s", member_id, channel_id)
    if removed:
        log.info("Removed %d people who were not muted from channel %s", len(removed), channel_id)
    return removed
