"""A voice channel that exists only in memory (driven adapter for the VoicePlatform port), for recording without Discord.

The channel is open to everyone and always has a listener in it, who is
muted, so the meditation runs to its end. Locking and unlocking it change
nothing.
"""

from collections.abc import Iterable

from bot.core.domain.channel_lock import ConnectPermission, TargetKind
from bot.core.ports.driven.voice_platform import VoicePlatform

GUILD_ID = 1
CHANNEL_ID = 2
LISTENER_ID = 3  # the member who "started" the recorded meditation
BOT_ID = 4


class OfflineVoicePlatform(VoicePlatform):
    async def bot_member_id(self) -> int:
        return BOT_ID

    async def voice_channel_of(self, *, guild_id: int, member_id: int) -> int | None:
        return CHANNEL_ID

    async def bot_can_speak(self, channel_id: int) -> bool:
        return True

    async def count_people(self, channel_id: int) -> int | None:
        return 1

    async def unmuted_people(self, channel_id: int) -> list[int]:
        return []  # The listener is muted.

    async def remove_unmuted(self, channel_id: int, member_id: int) -> bool:
        return False

    async def get_connect_permissions(self, channel_id: int) -> tuple[ConnectPermission, ...] | None:
        return (ConnectPermission(GUILD_ID, TargetKind.EVERYONE, None),)

    async def set_connect_permissions(self, channel_id: int, permissions: Iterable[ConnectPermission]) -> None:
        pass
