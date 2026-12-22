"""Port for the read side: reading meditation sessions for the queries.

It never changes anything. The commands use MeditationRepository instead
(see docs/Architecture.md, Commands and Queries).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from bot.core.domain.meditation import SessionStatus


@dataclass(frozen=True)
class MeditationRecord:
    """A session as stored, without its channel lock, which no query needs."""

    session_id: str
    guild_id: int
    channel_id: int
    moderator_id: int
    duration_minutes: int
    status: SessionStatus
    created_at: datetime
    starts_at: datetime | None
    ended_at: datetime | None
    ended_by: int | None


class MeditationReadStore(ABC):
    @abstractmethod
    async def get(self, session_id: str) -> MeditationRecord | None:
        """Return the session, or None if it is unknown."""
