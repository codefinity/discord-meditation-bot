"""Any member starts a meditation in their voice channel with /meditate, and becomes its moderator."""

import uuid

from bot.core.domain.errors import CannotSpeakInChannel, MeditationAlreadyRunning, NotInVoiceChannel
from bot.core.domain.meditation import clean_duration, new_session
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.meditation_repository import MeditationRepository
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.meditation import (
    MeditationStarted,
    StartMeditationRequest,
    StartMeditationUseCase,
)


class StartMeditation(StartMeditationUseCase):
    def __init__(
        self,
        *,
        platform: VoicePlatform,
        repository: MeditationRepository,
        clock: Clock,
    ) -> None:
        self._platform = platform
        self._repository = repository
        self._clock = clock

    async def execute(self, request: StartMeditationRequest) -> MeditationStarted:
        duration_minutes = clean_duration(request.duration_minutes)

        channel_id = await self._platform.voice_channel_of(
            guild_id=request.guild_id, member_id=request.actor_id
        )
        if channel_id is None:
            raise NotInVoiceChannel
        # Discord drops the audio of a member who may not speak, without an
        # error, so the meditation would run in silence with the channel locked.
        if not await self._platform.bot_can_speak(channel_id):
            raise CannotSpeakInChannel(channel_id)

        # The bot can be in one voice channel per server, so it guides one
        # meditation per server at a time. The database enforces it too.
        running = await self._repository.get_open_in_guild(request.guild_id)
        if running is not None:
            raise MeditationAlreadyRunning(running.channel_id)

        session = new_session(
            session_id=uuid.uuid4().hex,
            guild_id=request.guild_id,
            channel_id=channel_id,
            moderator_id=request.actor_id,
            duration_minutes=duration_minutes,
            now=self._clock.now(),
        )
        await self._repository.add(session)
        return MeditationStarted(
            session_id=session.session_id, channel_id=channel_id, start_by=session.start_by
        )
