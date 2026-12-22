"""Notes when each line and bell would be heard, instead of playing it (driven adapter for the Narrator port).

With VirtualClock, RunMeditation guides a whole meditation in moments, and
each sound lands at the time it would be heard in Discord: it takes as long
as the sound itself, as when the bot plays it.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from bot.adapters.driven.recording.clock import VirtualClock
from bot.core.ports.driven.narrator import Narrator

SAMPLE_WIDTH = 2  # bytes: sounds are 16-bit mono samples


class Sounds(Protocol):
    """Where the sounds come from: the bot's AudioLibrary."""

    async def speech(self, text: str) -> Path: ...

    async def bell(self) -> Path: ...


# Reads a sound's file into 16-bit mono samples, at the narrator's sample rate.
type Decoder = Callable[[Path], Awaitable[bytes]]


@dataclass(frozen=True)
class Clip:
    at: datetime
    """When it starts."""
    samples: bytes
    """The sound, as 16-bit mono samples."""
    sound: str
    """What it is: the line, or "the bell"."""


class RecordingNarrator(Narrator):
    def __init__(self, sounds: Sounds, clock: VirtualClock, decode: Decoder, *, sample_rate: int) -> None:
        self._sounds = sounds
        self._clock = clock
        self._decode = decode
        self._sample_rate = sample_rate
        self.clips: list[Clip] = []
        self.failures: list[str] = []
        """The sounds that could not be made. RunMeditation goes on without them; a recording should not."""

    async def join(self, channel_id: int) -> None:
        pass

    async def say(self, channel_id: int, text: str) -> None:
        await self._place(text, lambda: self._sounds.speech(text))

    async def ring_bell(self, channel_id: int) -> None:
        await self._place("the bell", self._sounds.bell)

    async def leave(self, channel_id: int) -> None:
        pass

    async def _place(self, sound: str, file: Callable[[], Awaitable[Path]]) -> None:
        try:
            samples = await self._decode(await file())
        except Exception:
            self.failures.append(sound)
            raise
        self.clips.append(Clip(self._clock.now(), samples, sound))
        self._clock.advance(timedelta(seconds=len(samples) / SAMPLE_WIDTH / self._sample_rate))
