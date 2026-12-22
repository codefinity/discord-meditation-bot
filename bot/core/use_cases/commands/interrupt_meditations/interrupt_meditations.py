"""End the meditations the bot can no longer guide, and unlock their channels."""

import logging

from bot.core.domain.meditation import SessionStatus
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.meditation_repository import MeditationRepository
from bot.core.ports.driven.narrator import Narrator
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.housekeeping import InterruptMeditationsUseCase
from bot.core.use_cases.ending import end_session, unlock_channel

log = logging.getLogger(__name__)


class InterruptMeditations(InterruptMeditationsUseCase):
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

    async def execute(self) -> None:
        for session in await self._repository.list_unfinished():
            try:
                if session.status.is_open:
                    await end_session(
                        repository=self._repository,
                        platform=self._platform,
                        narrator=self._narrator,
                        clock=self._clock,
                        session_id=session.session_id,
                        status=SessionStatus.INTERRUPTED,
                    )
                else:
                    # It ended, but unlocking its channel failed, or the bot
                    # stopped before it could.
                    await unlock_channel(
                        repository=self._repository, platform=self._platform, session=session
                    )
            except Exception:
                # Carry on, so one failing session does not leave the others locked.
                log.exception("Could not interrupt meditation %s", session.session_id)
