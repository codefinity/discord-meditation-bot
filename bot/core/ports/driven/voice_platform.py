"""Port for what the bot reads from Discord about voice channels, the permissions it changes there, and
removing members who are not muted."""

from abc import ABC, abstractmethod
from collections.abc import Iterable

from bot.core.domain.channel_lock import ConnectPermission


class VoicePlatform(ABC):
    @abstractmethod
    async def bot_member_id(self) -> int:
        """Return the bot's own user ID."""

    @abstractmethod
    async def voice_channel_of(self, *, guild_id: int, member_id: int) -> int | None:
        """Return the voice channel the member is connected to in the server, or None."""

    @abstractmethod
    async def bot_can_speak(self, channel_id: int) -> bool:
        """Whether the bot may speak in the voice channel. Without that, Discord drops its audio silently."""

    @abstractmethod
    async def count_people(self, channel_id: int) -> int | None:
        """Return how many people (not bots) are in the voice channel, or None if it no longer exists."""

    @abstractmethod
    async def unmuted_people(self, channel_id: int) -> list[int]:
        """Return the IDs of the people (not bots) in the voice channel who are not muted.

        Muted means muted or deafened by themselves, or muted by the server.
        Return [] if the channel no longer exists.
        """

    @abstractmethod
    async def remove_unmuted(self, channel_id: int, member_id: int) -> bool:
        """Disconnect the member from the voice channel because they are not muted, and tell the channel why.

        Return False, and do nothing, if they are no longer in the channel or
        are muted now. Raise if Discord refuses, such as for a missing permission.
        """

    @abstractmethod
    async def get_connect_permissions(self, channel_id: int) -> tuple[ConnectPermission, ...] | None:
        """Return what each of the channel's permission overwrites says about Connect.

        The @everyone role is always included, even if the channel has no
        overwrite for it. Return None if the channel no longer exists.
        """

    @abstractmethod
    async def set_connect_permissions(
        self, channel_id: int, permissions: Iterable[ConnectPermission]
    ) -> None:
        """Set the Connect permission of these overwrites in turn, and leave the rest of each alone.

        A connect of None removes the setting; an overwrite left with nothing
        set is removed. A permission that already has the value given is left
        as it is, so passing a ChannelLock's previous permissions undoes
        whatever part of the lock was made. If a change fails, the exception
        is raised and the changes before it stay made. Does nothing if the
        channel no longer exists.
        """
