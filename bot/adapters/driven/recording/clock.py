"""Time that passes only when told to (driven adapter for the Clock port), for recording a meditation in moments."""

import asyncio
from datetime import datetime, timedelta

from bot.core.ports.driven.clock import Clock


class VirtualClock(Clock):
    """Waiting jumps straight to the moment waited for. The narrator moves the clock on as it speaks."""

    def __init__(self, start: datetime) -> None:
        self._now = start

    def now(self) -> datetime:
        return self._now

    async def sleep_until(self, moment: datetime) -> None:
        self._now = max(self._now, moment)
        await asyncio.sleep(0)  # Let other tasks run, as a real wait would.

    def advance(self, time: timedelta) -> None:
        self._now += time
