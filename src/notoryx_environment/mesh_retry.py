"""Bounded, blocking retry for mesh transports.

Retries cover short faults, such as a full send queue, while the caller waits.
Nothing is persisted: a restart or a longer outage needs a durable queue.

Wrap a paced transport, not the other way around, so that every attempt obeys
the pacing limits::

    RetryingMeshTransport(PacedMeshTransport(radio, pacer), RetryPolicy(),
                          max_attempts=3, max_wait_seconds=60)
"""
from __future__ import annotations

import time
from collections.abc import Callable
from math import isfinite

from .mesh_pacing import PacingDeferredError
from .mesh_transport import (
    MeshTransport, SendReceipt, TransportError, validate_mesh_transport,
)
from .retry import RetryPolicy


class RetryingMeshTransport:
    """Wrap a transport so retryable failures are attempted again.

    ``max_attempts`` counts frames offered to the radio. ``max_wait_seconds``
    caps the time one ``send`` spends sleeping, not the time attempts take.
    Waiting for a pacing slot uses the wait limit but is not an attempt.

    A failure marked ``maybe_sent`` is not retried unless ``resend_uncertain``
    is true, because trying again can broadcast the same readings twice.
    """

    def __init__(
        self,
        transport: MeshTransport,
        policy: RetryPolicy,
        *,
        max_attempts: int,
        max_wait_seconds: float,
        resend_uncertain: bool = False,
        sleep: Callable[[float], object] = time.sleep,
    ) -> None:
        validate_mesh_transport(transport)
        if not isinstance(policy, RetryPolicy):
            raise TypeError("policy must be a RetryPolicy")
        if type(max_attempts) is not int or max_attempts < 1:
            raise ValueError("max_attempts must be a positive integer")
        if (
            isinstance(max_wait_seconds, bool)
            or not isinstance(max_wait_seconds, (int, float))
            or not isfinite(max_wait_seconds)
            or max_wait_seconds < 0
        ):
            raise ValueError("max_wait_seconds must be a non-negative finite number")
        if not isinstance(resend_uncertain, bool):
            raise TypeError("resend_uncertain must be a boolean")
        self._transport = transport
        self._policy = policy
        self._max_attempts = max_attempts
        self._max_wait = max_wait_seconds
        self._resend_uncertain = resend_uncertain
        self._sleep = sleep

    @property
    def name(self) -> str:
        """Name of the wrapped transport."""
        return self._transport.name

    @property
    def max_payload_bytes(self) -> int:
        """Frame limit of the wrapped transport."""
        return self._transport.max_payload_bytes

    def send(self, payload: bytes) -> SendReceipt:
        """Send one frame, raising the last failure when retries run out.

        The raised error has ``maybe_sent`` set if any attempt did.
        """
        attempts = 0
        waited = 0.0
        maybe_sent = False
        while True:
            try:
                return self._transport.send(payload)
            except TransportError as exc:
                maybe_sent = maybe_sent or exc.maybe_sent
                if isinstance(exc, PacingDeferredError):
                    delay = exc.retry_after_seconds
                else:
                    attempts += 1
                    delay = self._policy.delay_seconds(attempts)
                if (
                    not exc.retryable
                    or attempts >= self._max_attempts
                    or (exc.maybe_sent and not self._resend_uncertain)
                    or waited + delay > self._max_wait
                ):
                    exc.maybe_sent = maybe_sent
                    raise
            self._sleep(delay)
            waited += delay
