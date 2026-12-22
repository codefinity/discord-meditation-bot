"""Port for the write side: storing meditation sessions and changing their state.

The commands use it. Queries use MeditationReadStore instead (see
docs/Architecture.md, Commands and Queries).
"""

from abc import ABC, abstractmethod
from datetime import datetime

from bot.core.domain.channel_lock import ChannelLock
from bot.core.domain.meditation import MeditationSession, SessionStatus


class MeditationRepository(ABC):
    @abstractmethod
    async def add(self, session: MeditationSession) -> None:
        """Save a new session.

        Raises MeditationAlreadyRunning if the server already has an open
        session: a server has at most one at a time.
        """

    @abstractmethod
    async def get(self, session_id: str) -> MeditationSession | None:
        """Return the session, with its channel lock if it still has one, or None if it is unknown."""

    @abstractmethod
    async def get_open_in_guild(self, guild_id: int) -> MeditationSession | None:
        """Return the server's session that has not ended, or None."""

    @abstractmethod
    async def get_open_in_channel(self, channel_id: int) -> MeditationSession | None:
        """Return the voice channel's session that has not ended, or None."""

    @abstractmethod
    async def list_unfinished(self) -> list[MeditationSession]:
        """Return every session that has not ended, or whose channel the bot has not unlocked yet."""

    @abstractmethod
    async def start_countdown(self, session_id: str, starts_at: datetime) -> bool:
        """Record that the moderator pressed Start, and when the meditation begins.

        Only a session that is still waiting for Start can. Return False, and
        change nothing, if it is not (for example, it was started already, or
        it expired).
        """

    @abstractmethod
    async def save_lock(self, session_id: str, lock: ChannelLock) -> bool:
        """Record what the bot is about to change to lock the session's channel, once Start was pressed.

        Only a session that is still preparing can be locked. Return False,
        and save nothing, if it is not (for example, a moderator stopped it).
        """

    @abstractmethod
    async def begin(self, session_id: str) -> bool:
        """Record that the meditation began, at the end of the preparation.

        Only a session that is still preparing can begin. Return False, and
        change nothing, if it is not (for example, a moderator stopped it).
        """

    @abstractmethod
    async def end(
        self,
        session_id: str,
        *,
        status: SessionStatus,
        ended_at: datetime,
        ended_by: int | None = None,
        only_while: SessionStatus | None = None,
    ) -> bool:
        """Record that the session ended, with how it ended.

        Return False, and change nothing, if it had already ended, so that
        only one caller goes on to unlock the channel, or if only_while is
        given and the session's status is another. The lock is kept until
        release_lock.
        """

    @abstractmethod
    async def release_lock(self, session_id: str) -> None:
        """Forget the session's channel lock, once the channel has been put back as it was."""
