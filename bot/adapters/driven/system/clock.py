"""The real time (driven adapter for the Clock port)."""

import asyncio
from datetime import UTC, datetime

from bot.core.ports.driven.clock import Clock


class SystemClock(Clock):
    def now(self) -> datetime:
        return datetime.now(UTC)

    async def sleep_until(self, moment: datetime) -> None:
        delay = (moment - self.now()).total_seconds()
        if delay > 0:
            await asyncio.sleep(delay)
