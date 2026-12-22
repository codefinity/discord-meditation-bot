"""Port for the guide's voice: joining a voice channel and speaking or ringing the bell in it.

Every line is spoken in the same voice. How the voice is made (text to
speech, recordings) is up to the implementation.
"""

from abc import ABC, abstractmethod


class Narrator(ABC):
    @abstractmethod
    async def join(self, channel_id: int) -> None:
        """Connect to the voice channel, so the first line is not delayed. Does nothing if already there."""

    @abstractmethod
    async def say(self, channel_id: int, text: str) -> None:
        """Speak the line in the voice channel, joining it first if need be, and return once it is said."""

    @abstractmethod
    async def ring_bell(self, channel_id: int) -> None:
        """Ring the bell in the voice channel, joining it first if need be, and return once it has faded."""

    @abstractmethod
    async def leave(self, channel_id: int) -> None:
        """Stop speaking and leave the voice channel. Does nothing if not there."""
