"""Driver contract for the Python collector runtime."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from collections.abc import AsyncIterator

from induhub.collector.models import Frame, Reading, TagConfig


class DriverError(RuntimeError):
    """A protocol operation failed."""


class Driver(ABC):
    """One protocol connection for one collector instance.

    Drivers own protocol semantics only. Scheduling, batching boundaries,
    retries, buffering, metrics and publishing belong to the runtime.
    """

    protocol = ""

    def __init__(self, trace_limit: int = 200) -> None:
        self.frames: deque[Frame] = deque(maxlen=max(1, trace_limit))

    @abstractmethod
    async def connect(self) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...

    @abstractmethod
    async def read(self, tags: list[TagConfig]) -> list[Reading]: ...

    async def write(self, writes: list[dict]) -> list[dict]:
        raise DriverError(f"{self.protocol} write is not enabled")

    supports_subscription = False
    force_subscription = False

    async def subscribe(
        self, tags: list[TagConfig]
    ) -> AsyncIterator[list[Reading]]:
        raise DriverError(f"{self.protocol} subscription is not supported")
        yield []

    def drain_frames(self) -> list[Frame]:
        frames = list(self.frames)
        self.frames.clear()
        return frames
