"""Port for the time, so the use cases that wait can be tested without waiting."""

from abc import ABC, abstractmethod
from datetime import datetime


class Clock(ABC):
    @abstractmethod
    def now(self) -> datetime:
        """Return the current time, in UTC. Reading the time never blocks, so this is not async."""

    @abstractmethod
    async def sleep_until(self, moment: datetime) -> None:
        """Return at the given time, or straight away if it has passed."""
