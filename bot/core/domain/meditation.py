"""A guided meditation session, and the rules for starting one."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from bot.core.domain.channel_lock import ChannelLock
from bot.core.domain.errors import InvalidDuration

# The lengths, in minutes, a moderator can choose from (the user's choice).
DURATION_CHOICES = (20, 30, 45, 60)

# The time between the moderator pressing Start and the start of the
# meditation, for members to mute themselves and set their status to Do Not
# Disturb (the user's choice).
PREPARATION_TIME = timedelta(seconds=30)

# How long the members have, after Start is pressed, to mute their microphones.
# Then anyone in the channel who is not muted is removed from it, and so is
# anyone who unmutes, until the meditation ends (the user's choice).
MUTE_TIME = timedelta(seconds=15)
assert MUTE_TIME <= PREPARATION_TIME, "everyone must be muted before the meditation begins"

# How long the moderator has to press Start after /meditate. A server has one
# meditation at a time, so one that is never started would stop anyone else
# from starting another; it is cancelled after this long.
START_TIME_LIMIT = timedelta(minutes=10)


class SessionStatus(StrEnum):
    WAITING = "waiting"  # /meditate was used, and the moderator has not pressed Start yet
    PREPARING = "preparing"  # Start was pressed, members are getting ready, and the channel is locked
    IN_PROGRESS = "in_progress"  # the meditation is running, and the channel is locked
    COMPLETED = "completed"  # it ran to the end
    STOPPED = "stopped"  # its moderator ended it early
    ABANDONED = "abandoned"  # everyone left the voice channel, or it was deleted
    INTERRUPTED = "interrupted"  # the bot stopped, restarted or failed while it ran
    EXPIRED = "expired"  # nobody pressed Start within START_TIME_LIMIT

    @property
    def is_open(self) -> bool:
        """Whether the session has not ended yet."""
        return self in OPEN_STATUSES


OPEN_STATUSES = frozenset({SessionStatus.WAITING, SessionStatus.PREPARING, SessionStatus.IN_PROGRESS})


@dataclass(frozen=True)
class MeditationSession:
    """A meditation a member started in a voice channel."""

    session_id: str
    guild_id: int
    channel_id: int
    """The voice channel the meditation is in: the one the moderator was in."""
    moderator_id: int
    """The member who started it with /meditate, the meditation's moderator. Anyone can be one."""
    duration_minutes: int
    created_at: datetime
    """When the moderator used /meditate, in UTC."""
    starts_at: datetime | None = None
    """When the meditation itself begins, after the preparation, in UTC. None until the moderator presses Start."""
    status: SessionStatus = SessionStatus.WAITING
    ended_at: datetime | None = None
    ended_by: int | None = None
    """The moderator, if they stopped it early."""
    lock: ChannelLock | None = None
    """What the bot changed to lock the channel, until it has put it back."""

    @property
    def duration(self) -> timedelta:
        return timedelta(minutes=self.duration_minutes)

    @property
    def start_by(self) -> datetime:
        """When the meditation is cancelled if the moderator has not pressed Start."""
        return self.created_at + START_TIME_LIMIT

    @property
    def ends_at(self) -> datetime | None:
        """When the meditation is due to end, if nobody stops it. None until the moderator presses Start."""
        return self.starts_at + self.duration if self.starts_at is not None else None

    @property
    def mute_by(self) -> datetime | None:
        """When everyone in the channel must be muted. None until the moderator presses Start."""
        return mute_deadline(self.starts_at)

    def requires_mute(self, now: datetime) -> bool:
        """Whether anyone in the channel who is not muted is removed from it now: from mute_by until the end."""
        if self.status is SessionStatus.IN_PROGRESS:
            return True
        return self.status is SessionStatus.PREPARING and self.mute_by is not None and now >= self.mute_by


def mute_deadline(starts_at: datetime | None) -> datetime | None:
    """When everyone must be muted in a meditation that begins at starts_at: MUTE_TIME after Start was pressed.

    Pressing Start sets starts_at PREPARATION_TIME later. None if Start was not pressed.
    """
    return starts_at - PREPARATION_TIME + MUTE_TIME if starts_at is not None else None


def new_session(
    *,
    session_id: str,
    guild_id: int,
    channel_id: int,
    moderator_id: int,
    duration_minutes: int,
    now: datetime,
) -> MeditationSession:
    """A session that waits, from now, for its moderator to press Start. Raises InvalidDuration."""
    return MeditationSession(
        session_id=session_id,
        guild_id=guild_id,
        channel_id=channel_id,
        moderator_id=moderator_id,
        duration_minutes=clean_duration(duration_minutes),
        created_at=now,
    )


def clean_duration(minutes: int) -> int:
    """Return the length in minutes if it is on offer, or raise InvalidDuration."""
    if minutes not in DURATION_CHOICES:
        raise InvalidDuration
    return minutes
