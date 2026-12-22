"""The member who started a meditation ends it early with the Stop button on its timer."""

from bot.core.domain.errors import MeditationNotRunning, NotYourMeditation
from bot.core.domain.meditation import SessionStatus
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.meditation_repository import MeditationRepository
from bot.core.ports.driven.narrator import Narrator
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.meditation import StopMeditationRequest, StopMeditationUseCase
from bot.core.use_cases.ending import end_session


class StopMeditation(StopMeditationUseCase):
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

    async def execute(self, request: StopMeditationRequest) -> None:
        session = await self._repository.get(request.session_id)
        if session is None or not session.status.is_open:
            raise MeditationNotRunning
        # Anyone can start a meditation, so only the member who started it
        # (the user's choice) may stop it for everyone.
        if request.actor_id != session.moderator_id:
            raise NotYourMeditation(session.moderator_id)
        ended = await end_session(
            repository=self._repository,
            platform=self._platform,
            narrator=self._narrator,
            clock=self._clock,
            session_id=request.session_id,
            status=SessionStatus.STOPPED,
            ended_by=request.actor_id,
        )
        if not ended:
            raise MeditationNotRunning
