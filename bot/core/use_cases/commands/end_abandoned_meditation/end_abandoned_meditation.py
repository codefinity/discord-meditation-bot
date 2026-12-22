"""End a meditation once everyone has left its voice channel, or the channel is deleted."""

from bot.core.domain.meditation import SessionStatus
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.meditation_repository import MeditationRepository
from bot.core.ports.driven.narrator import Narrator
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.housekeeping import EndAbandonedMeditationUseCase
from bot.core.use_cases.ending import end_session


class EndAbandonedMeditation(EndAbandonedMeditationUseCase):
    def __init__(
        self,
        *,
        platform: VoicePlatform,
        repository: MeditationRepository,
        narrator: Narrator,
        clock: Clock,
    ) -> None:
        self._platform = platform
        self._repository = repository
        self._narrator = narrator
        self._clock = clock

    async def execute(self, channel_id: int) -> str | None:
        session = await self._repository.get_open_in_channel(channel_id)
        if session is None:
            return None
        # The bot is in the channel too, but it does not count: there is
        # nobody left to guide. None means the channel was deleted.
        if await self._platform.count_people(channel_id):
            return None
        ended = await end_session(
            repository=self._repository,
            platform=self._platform,
            narrator=self._narrator,
            clock=self._clock,
            session_id=session.session_id,
            status=SessionStatus.ABANDONED,
        )
        return session.session_id if ended else None
