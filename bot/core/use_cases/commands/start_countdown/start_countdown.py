"""The member who started a meditation presses Start on its timer: the preparation's countdown begins."""

from bot.core.domain.errors import MeditationAlreadyStarted, MeditationNotRunning, NotYourMeditation
from bot.core.domain.meditation import PREPARATION_TIME, SessionStatus
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.meditation_repository import MeditationRepository
from bot.core.ports.driving.commands.meditation import (
    CountdownStarted,
    StartCountdownRequest,
    StartCountdownUseCase,
)


class StartCountdown(StartCountdownUseCase):
    def __init__(self, *, repository: MeditationRepository, clock: Clock) -> None:
        self._repository = repository
        self._clock = clock

    async def execute(self, request: StartCountdownRequest) -> CountdownStarted:
        session = await self._repository.get(request.session_id)
        if session is None or not session.status.is_open:
            raise MeditationNotRunning
        # Only the member who started it (the user's choice), as for Stop.
        if request.actor_id != session.moderator_id:
            raise NotYourMeditation(session.moderator_id)
        if session.status is not SessionStatus.WAITING:
            raise MeditationAlreadyStarted

        starts_at = self._clock.now() + PREPARATION_TIME
        # Conditional, so a second press, or the time limit running out at the
        # same moment, cannot both succeed.
        if await self._repository.start_countdown(request.session_id, starts_at):
            return CountdownStarted(starts_at=starts_at)
        session = await self._repository.get(request.session_id)
        if session is not None and session.status.is_open:
            raise MeditationAlreadyStarted
        raise MeditationNotRunning
