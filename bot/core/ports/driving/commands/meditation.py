"""Command ports for what members do: start a meditation, start its countdown, and stop it early."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class StartMeditationRequest:
    guild_id: int
    actor_id: int
    """The member who used /meditate, who becomes the meditation's moderator."""
    duration_minutes: int


@dataclass(frozen=True)
class MeditationStarted:
    session_id: str
    channel_id: int
    """The voice channel the meditation is in."""
    start_by: datetime
    """When it is cancelled if the moderator has not pressed Start."""


@dataclass(frozen=True)
class StartCountdownRequest:
    session_id: str
    actor_id: int
    """The member who pressed Start."""


@dataclass(frozen=True)
class CountdownStarted:
    starts_at: datetime
    """When the preparation ends and the meditation begins."""


@dataclass(frozen=True)
class StopMeditationRequest:
    session_id: str
    actor_id: int


class StartMeditationUseCase(ABC):
    @abstractmethod
    async def execute(self, request: StartMeditationRequest) -> MeditationStarted:
        """Set up a meditation in the voice channel the member is in, to begin once they press Start.

        RunMeditation guides it. Raises InvalidDuration, NotInVoiceChannel,
        CannotSpeakInChannel, or MeditationAlreadyRunning while the server has
        a meditation that has not ended.
        """


class StartCountdownUseCase(ABC):
    @abstractmethod
    async def execute(self, request: StartCountdownRequest) -> CountdownStarted:
        """The moderator pressed Start: the meditation begins PREPARATION_TIME from now.

        Raises MeditationNotRunning if it has ended, NotYourMeditation unless
        the member who asks started it, or MeditationAlreadyStarted if Start
        was already pressed.
        """


class RunMeditationUseCase(ABC):
    @abstractmethod
    async def execute(self, session_id: str) -> None:
        """Guide the meditation from /meditate to its end, and return then.

        Joins the voice channel at once, then waits for the moderator to press
        Start, and ends the session as expired if they do not within
        START_TIME_LIMIT. As soon as Start is pressed, locks the channel so
        nobody new can join. MUTE_TIME after Start, removes from the channel
        everyone who is not muted. When the preparation is over, speaks each
        section of the script at its time, records the end and unlocks the
        channel. Returns early, without
        doing more, once the session has ended some other way (stopped, or
        everyone left). If something unexpected fails, the session ends as
        interrupted and the channel is unlocked before the error is raised. A
        line the guide cannot say is skipped.
        """


class StopMeditationUseCase(ABC):
    @abstractmethod
    async def execute(self, request: StopMeditationRequest) -> None:
        """End the meditation now, whether it is waiting, preparing or running, and unlock its channel.

        Raises MeditationNotRunning if it has already ended, or NotYourMeditation
        unless the member who asks started it.
        """
