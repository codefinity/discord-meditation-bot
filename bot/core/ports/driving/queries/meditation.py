"""Query ports for what the meditation timer shows."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from bot.core.domain.meditation import SessionStatus


@dataclass(frozen=True)
class GetMeditationTimerRequest:
    session_id: str


@dataclass(frozen=True)
class MeditationTimer:
    """A session as the timer shows it, at a given moment (as_of)."""

    session_id: str
    channel_id: int
    moderator_id: int
    status: SessionStatus
    duration_minutes: int
    start_by: datetime
    """When it is cancelled if the moderator has not pressed Start."""
    starts_at: datetime | None
    """When the meditation begins. None until the moderator presses Start."""
    mute_by: datetime | None
    """When everyone must be muted, or be removed from the channel. None until the moderator presses Start."""
    ends_at: datetime | None
    """When the meditation is due to end. None until the moderator presses Start."""
    ended_at: datetime | None
    ended_by: int | None
    as_of: datetime
    """The moment this describes. The timer draws the time left from it."""
    section: str | None
    """The title of the section under way at as_of, or None before the meditation begins and after it ends."""


class GetMeditationTimerUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetMeditationTimerRequest) -> MeditationTimer | None:
        """Return the session as the timer shows it now, or None if it is unknown. Anyone may ask."""
