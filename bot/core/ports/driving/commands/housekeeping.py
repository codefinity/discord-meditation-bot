"""Command ports for the work the bot does by itself in response to Discord events."""

from abc import ABC, abstractmethod


class EndAbandonedMeditationUseCase(ABC):
    @abstractmethod
    async def execute(self, channel_id: int) -> str | None:
        """End the voice channel's meditation if nobody is left in the channel, or it no longer exists.

        Call it whenever a member leaves a voice channel, and when a channel is
        deleted. Return the ID of the session it ended, or None.
        """


class InterruptMeditationsUseCase(ABC):
    @abstractmethod
    async def execute(self) -> None:
        """End every meditation that has not ended as interrupted, and unlock every channel still locked.

        Call it when the bot starts, for the meditations a previous run left
        behind, and when it shuts down, for its own. One that fails does not
        stop the others.
        """
