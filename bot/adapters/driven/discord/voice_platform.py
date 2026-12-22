"""Reads voice channels and changes their permissions in Discord (driven adapter for the VoicePlatform port)."""

from collections.abc import Iterable

import discord

from bot.core.domain.channel_lock import ConnectPermission, TargetKind
from bot.core.ports.driven.voice_platform import VoicePlatform

AUDIT_LOG_REASON = "Meditation"


class DiscordVoicePlatform(VoicePlatform):
    def __init__(self, client: discord.Client) -> None:
        self._client = client

    async def bot_member_id(self) -> int:
        if self._client.user is None:
            raise RuntimeError("The bot has not logged in yet")
        return self._client.user.id

    async def bot_can_speak(self, channel_id: int) -> bool:
        channel = self._client.get_channel(channel_id)
        if not isinstance(channel, discord.VoiceChannel):
            return False
        # Meditation channels often deny Speak to @everyone, which silences
        # the bot too unless its role is allowed to speak there.
        return channel.permissions_for(channel.guild.me).speak

    async def voice_channel_of(self, *, guild_id: int, member_id: int) -> int | None:
        guild = self._client.get_guild(guild_id)
        # discord.py keeps every member who is in a voice channel in its cache,
        # so a member missing from it is not connected to voice.
        member = guild.get_member(member_id) if guild is not None else None
        if member is None or member.voice is None:
            return None
        # Stage channels are left out: only speakers can be heard in them.
        channel = member.voice.channel
        return channel.id if isinstance(channel, discord.VoiceChannel) else None

    async def count_people(self, channel_id: int) -> int | None:
        channel = self._client.get_channel(channel_id)
        if not isinstance(channel, discord.VoiceChannel):
            return None
        return sum(1 for member in channel.members if not member.bot)

    async def get_connect_permissions(self, channel_id: int) -> tuple[ConnectPermission, ...] | None:
        channel = self._client.get_channel(channel_id)
        if not isinstance(channel, discord.VoiceChannel):
            return None
        everyone = channel.guild.default_role
        permissions = [
            ConnectPermission(everyone.id, TargetKind.EVERYONE, channel.overwrites_for(everyone).connect)
        ]
        for target, overwrite in channel.overwrites.items():
            if target.id != everyone.id:
                permissions.append(ConnectPermission(target.id, _kind(target), overwrite.connect))
        return tuple(permissions)

    async def set_connect_permissions(
        self, channel_id: int, permissions: Iterable[ConnectPermission]
    ) -> None:
        channel = self._client.get_channel(channel_id)
        if channel is None:
            # Not in the cache, perhaps because its server is unavailable. Ask
            # Discord: unlocking must not be skipped unless the channel is gone,
            # or the lock would be forgotten and the channel stay locked.
            try:
                channel = await self._client.fetch_channel(channel_id)
            except discord.NotFound:
                return
        if not isinstance(channel, discord.VoiceChannel):
            return  # Deleted: there is nothing left to lock or unlock.

        # One request per overwrite, and only for those that change: Discord
        # refuses an overwrite that grants or denies a permission the bot does
        # not have itself, so the fewer overwrites are sent, the better.
        for permission in permissions:
            target = await _target(channel.guild, permission)
            if target is None:
                continue  # A role that was deleted, or a member who left the server.
            overwrite = channel.overwrites_for(target)
            if overwrite.connect is permission.connect:
                continue
            overwrite.connect = permission.connect
            # An overwrite left with nothing set is removed, as are those the lock added.
            await channel.set_permissions(
                target, overwrite=None if overwrite.is_empty() else overwrite, reason=AUDIT_LOG_REASON
            )


def _kind(target: discord.Role | discord.Member | discord.Object) -> TargetKind:
    is_role = isinstance(target, discord.Role) or (
        isinstance(target, discord.Object) and target.type is discord.Role
    )
    return TargetKind.ROLE if is_role else TargetKind.MEMBER


async def _target(
    guild: discord.Guild, permission: ConnectPermission
) -> discord.Role | discord.Member | None:
    """The role or member the permission is for, or None if they are no longer in the server."""
    match permission.kind:
        case TargetKind.EVERYONE:
            return guild.default_role
        case TargetKind.ROLE:
            return guild.get_role(permission.target_id)
        case TargetKind.MEMBER:
            # Only members in voice are cached.
            member = guild.get_member(permission.target_id)
            if member is not None:
                return member
            try:
                return await guild.fetch_member(permission.target_id)
            except discord.NotFound:
                return None
