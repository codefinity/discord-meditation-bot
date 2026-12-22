"""What the meditation timer shows, read from the read side."""

from datetime import timedelta

from bot.core.domain.meditation import START_TIME_LIMIT, SessionStatus, mute_deadline
from bot.core.domain.script import section_at
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.meditation_read_store import MeditationReadStore
from bot.core.ports.driving.queries.meditation import (
    GetMeditationTimerRequest,
    GetMeditationTimerUseCase,
    MeditationTimer,
)


class GetMeditationTimer(GetMeditationTimerUseCase):
    def __init__(self, *, read_store: MeditationReadStore, clock: Clock) -> None:
        self._read_store = read_store
        self._clock = clock

    async def execute(self, request: GetMeditationTimerRequest) -> MeditationTimer | None:
        record = await self._read_store.get(request.session_id)
        if record is None:
            return None

        now = self._clock.now()
        duration = timedelta(minutes=record.duration_minutes)
        section = None
        if record.status is SessionStatus.IN_PROGRESS and record.starts_at is not None:
            found = section_at(now - record.starts_at, duration)
            section = found.title if found is not None else None

        return MeditationTimer(
            session_id=record.session_id,
            channel_id=record.channel_id,
            moderator_id=record.moderator_id,
            status=record.status,
            duration_minutes=record.duration_minutes,
            start_by=record.created_at + START_TIME_LIMIT,
            starts_at=record.starts_at,
            mute_by=mute_deadline(record.starts_at),
            ends_at=record.starts_at + duration if record.starts_at is not None else None,
            ended_at=record.ended_at,
            ended_by=record.ended_by,
            as_of=now,
            section=section,
        )
