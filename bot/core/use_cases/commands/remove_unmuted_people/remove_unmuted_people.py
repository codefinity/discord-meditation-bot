"""Remove anyone who unmutes, or joins unmuted, from a meditation's channel once everyone must be muted."""

from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.meditation_repository import MeditationRepository
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.housekeeping import RemoveUnmutedPeopleUseCase
from bot.core.use_cases.muting import remove_unmuted_people


class RemoveUnmutedPeople(RemoveUnmutedPeopleUseCase):
    def __init__(self, *, platform: VoicePlatform, repository: MeditationRepository, clock: Clock) -> None:
        self._platform = platform
        self._repository = repository
        self._clock = clock

    async def execute(self, channel_id: int) -> list[int]:
        session = await self._repository.get_open_in_channel(channel_id)
        if session is None or not session.requires_mute(self._clock.now()):
            return []  # No meditation, or the members still have time to mute.
        return await remove_unmuted_people(self._platform, channel_id)
