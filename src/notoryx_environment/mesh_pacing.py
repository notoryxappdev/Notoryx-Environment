"""Local send pacing for mesh transports.

Pacing limits how often this process hands frames to a transport. It never
sleeps: a send that comes too early raises ``PacingDeferredError`` with the time
to wait, and the frame is not offered to the radio.

Limits are always supplied by the caller. This module does not calculate
airtime and does not establish compliance with any duty cycle or radio rule.
State is kept in memory, so a restart begins with no send history.
"""
from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite
from threading import Lock

from .mesh_transport import (
    MeshTransport, SendReceipt, TransportError, validate_mesh_transport,
)


def _positive_number(name: str, value: object) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not isfinite(value)
        or value <= 0
    ):
        raise ValueError(f"{name} must be a positive finite number")


@dataclass(frozen=True)
class PacingPolicy:
    """Minimum gap between sends, with an optional cap per sliding window.

    ``max_sends`` and ``window_seconds`` must be given together. With both, at
    most ``max_sends`` sends start in any period of ``window_seconds``.
    """

    min_interval_seconds: float
    max_sends: int | None = None
    window_seconds: float | None = None

    def __post_init__(self) -> None:
        _positive_number("min_interval_seconds", self.min_interval_seconds)
        if (self.max_sends is None) != (self.window_seconds is None):
            raise ValueError("max_sends and window_seconds must be set together")
        if self.max_sends is not None:
            if type(self.max_sends) is not int or self.max_sends < 1:
                raise ValueError("max_sends must be a positive integer")
            _positive_number("window_seconds", self.window_seconds)


class PacingDeferredError(TransportError):
    """Raised when a send is too early. The frame was not transmitted."""

    def __init__(self, retry_after_seconds: float) -> None:
        super().__init__(
            f"send deferred by pacing for {retry_after_seconds:g} seconds", retryable=True
        )
        self.retry_after_seconds = retry_after_seconds


class SendPacer:
    """Thread-safe send schedule. Share one pacer between transports on one radio."""

    def __init__(
        self, policy: PacingPolicy, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        if not isinstance(policy, PacingPolicy):
            raise TypeError("policy must be a PacingPolicy")
        self.policy = policy
        self._clock = clock
        self._lock = Lock()
        self._now: float | None = None
        self._last: float | None = None
        self._window: deque[float] = deque()

    def _read_clock(self) -> float:
        now = self._clock()
        if not isfinite(now):
            raise ValueError("clock must return a finite number")
        # A clock that steps back must not open extra send slots.
        self._now = now if self._now is None else max(now, self._now)
        return self._now

    def _delay(self, now: float) -> float:
        ready = now
        if self._last is not None:
            ready = max(ready, self._last + self.policy.min_interval_seconds)
        if self.policy.max_sends is not None:
            while self._window and self._window[0] + self.policy.window_seconds <= now:
                self._window.popleft()
            if len(self._window) >= self.policy.max_sends:
                ready = max(ready, self._window[0] + self.policy.window_seconds)
        return ready - now

    def delay_seconds(self) -> float:
        """Return the wait before the next send, without using a send slot."""
        with self._lock:
            return self._delay(self._read_clock())

    def reserve(self) -> float:
        """Use a send slot and return 0, or return the wait and use nothing."""
        with self._lock:
            now = self._read_clock()
            delay = self._delay(now)
            if delay > 0:
                return delay
            self._last = now
            if self.policy.max_sends is not None:
                self._window.append(now)
            return 0.0


class PacedMeshTransport:
    """Wrap a transport so every send attempt obeys a ``SendPacer``.

    Failed attempts still use their slot, because the frame may have reached
    the radio before the failure was reported.
    """

    def __init__(self, transport: MeshTransport, pacer: SendPacer) -> None:
        validate_mesh_transport(transport)
        if not isinstance(pacer, SendPacer):
            raise TypeError("pacer must be a SendPacer")
        self._transport = transport
        self._pacer = pacer

    @property
    def name(self) -> str:
        """Name of the wrapped transport."""
        return self._transport.name

    @property
    def max_payload_bytes(self) -> int:
        """Frame limit of the wrapped transport."""
        return self._transport.max_payload_bytes

    def send(self, payload: bytes) -> SendReceipt:
        """Send now, or raise ``PacingDeferredError`` without sending."""
        delay = self._pacer.reserve()
        if delay > 0:
            raise PacingDeferredError(delay)
        return self._transport.send(payload)
