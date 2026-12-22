"""Command ports for the work the bot does by itself in response to Discord events."""

from abc import ABC, abstractmethod


class EndAbandonedMeditationUseCase(ABC):
    @abstractmethod
    async def execute(self, channel_id: int) -> str | None:
        """End the voice channel's meditation if nobody is left in the channel, or it no longer exists.

        Call it whenever a member leaves a voice channel, and when a channel is
        deleted. Return the ID of the session it ended, or None.
        """


class RemoveUnmutedPeopleUseCase(ABC):
    @abstractmethod
    async def execute(self, channel_id: int) -> list[int]:
        """Remove everyone who is not muted from the voice channel, if its meditation requires them to be muted.

        From MUTE_TIME after Start until the meditation ends, everyone in its
        channel must be muted. Call it whenever a person's voice state changes
        in a voice channel: when they unmute, or join it unmuted. Return the
        IDs of the members it removed.
        """


class InterruptMeditationsUseCase(ABC):
    @abstractmethod
    async def execute(self) -> None:
        """End every meditation that has not ended as interrupted, and unlock every channel still locked.

        Call it when the bot starts, for the meditations a previous run left
        behind, and when it shuts down, for its own. One that fails does not
        stop the others.
        """
