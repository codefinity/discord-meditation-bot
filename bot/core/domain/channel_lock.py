"""Locking a voice channel while a meditation runs, so nobody can join it, and putting it back afterwards.

A voice channel's permission overwrites decide who may connect to it. The bot
locks the channel by changing the Connect permission of a few overwrites, and
remembers what each of them was, so that it can put back exactly what was
there, whatever the channel's permissions were before.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from enum import StrEnum


class TargetKind(StrEnum):
    """Who a permission overwrite applies to."""

    EVERYONE = "everyone"  # the @everyone role, which every member has
    ROLE = "role"
    MEMBER = "member"


@dataclass(frozen=True)
class ConnectPermission:
    """What one of a channel's permission overwrites says about connecting to it."""

    target_id: int
    kind: TargetKind
    connect: bool | None
    """True if it allows Connect, False if it denies it, None if it leaves it unset."""


@dataclass(frozen=True)
class ChannelLock:
    """The Connect permissions the bot changed to lock a channel, as they were before it changed them."""

    previous: tuple[ConnectPermission, ...]


def lock_channel(
    current: Iterable[ConnectPermission], *, allowed_member_ids: Iterable[int]
) -> tuple[tuple[ConnectPermission, ...], ChannelLock]:
    """Return the changes that stop anyone new from joining the channel, and the lock that undoes them.

    `current` must include the @everyone role, even if the channel has no
    overwrite for it. The changes deny Connect to @everyone and to every role
    or member whose overwrite allows it, and allow it to `allowed_member_ids`
    (the moderator, so they can rejoin, and the bot itself). Members already in
    the channel stay: Discord checks Connect only when someone joins.

    Discord applies a member's own overwrite after their roles', and an allow
    in any of their roles' overwrites beats a deny for @everyone, so these are
    the only overwrites that can let someone in. Members with the Administrator
    permission can still join: no overwrite applies to them.
    """
    by_target = {permission.target_id: permission for permission in current}
    allowed = set(allowed_member_ids)

    # The allowed members come first, so that if the changes stop part-way,
    # the bot has not lost Connect, which it needs to put the rest back.
    allows: list[ConnectPermission] = []
    denies: list[ConnectPermission] = []
    for permission in by_target.values():
        if permission.kind is TargetKind.MEMBER and permission.target_id in allowed:
            if permission.connect is not True:
                allows.append(replace(permission, connect=True))
        elif permission.kind is TargetKind.EVERYONE or permission.connect is True:
            if permission.connect is not False:
                denies.append(replace(permission, connect=False))
        # Any other overwrite does not let anyone in.
    for member_id in sorted(allowed - by_target.keys()):
        allows.append(ConnectPermission(member_id, TargetKind.MEMBER, connect=True))
    changes = allows + denies

    previous = tuple(
        by_target.get(change.target_id, replace(change, connect=None)) for change in changes
    )
    return tuple(changes), ChannelLock(previous=previous)
