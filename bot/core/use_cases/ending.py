"""Ending a session and unlocking its channel, shared by every command that ends one."""

from bot.core.domain.meditation import MeditationSession, SessionStatus
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.meditation_repository import MeditationRepository
from bot.core.ports.driven.narrator import Narrator
from bot.core.ports.driven.voice_platform import VoicePlatform


async def end_session(
    *,
    repository: MeditationRepository,
    platform: VoicePlatform,
    narrator: Narrator,
    clock: Clock,
    session_id: str,
    status: SessionStatus,
    ended_by: int | None = None,
    only_while: SessionStatus | None = None,
) -> bool:
    """Record the session's end, unlock its channel and leave it. Return False if it had already ended.

    With only_while, end it only if it still has that status, and return
    False otherwise. The end is recorded first, so that the other ways a
    session can end (stopped, everyone left, ran to the end) find it ended
    and leave the channel alone. The lock is forgotten only once the channel
    is unlocked, so if unlocking fails, InterruptMeditations tries again
    when the bot next starts.
    """
    ended_at = clock.now()
    if not await repository.end(
        session_id, status=status, ended_at=ended_at, ended_by=ended_by, only_while=only_while
    ):
        return False
    session = await repository.get(session_id)
    assert session is not None
    try:
        await unlock_channel(repository=repository, platform=platform, session=session)
    finally:
        await narrator.leave(session.channel_id)
    return True


async def unlock_channel(
    *, repository: MeditationRepository, platform: VoicePlatform, session: MeditationSession
) -> None:
    """Put the channel's Connect permissions back as they were before the lock, and forget the lock."""
    if session.lock is None:
        return
    await platform.set_connect_permissions(session.channel_id, session.lock.previous)
    await repository.release_lock(session.session_id)
