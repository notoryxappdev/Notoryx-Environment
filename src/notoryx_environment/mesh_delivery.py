"""Durable delivery of measurement frames through an ``AlertOutbox``.

``queue_measurements`` packs readings into frames and stores them, so they
survive a restart or an outage. ``MeshDeliveryWorker.run_once`` then sends
due frames, records each outcome, and schedules failures for later.

Use an outbox database for mesh frames only. Rows that are not frames are
released untouched and reported, never sent.

A delivered frame was accepted by the transport. That is not proof that any
other node received it.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .mesh_pacing import PacingDeferredError
from .mesh_payload import pack_measurements
from .mesh_transport import (
    MeshTransport, SendReceipt, TransportContractError, TransportError,
    validate_mesh_transport,
)
from .models import Measurement
from .outbox import AlertOutbox
from .retry import RetryPolicy

FRAME_PREFIX = "mesh-frame:v1:"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def queue_measurements(
    outbox: AlertOutbox,
    measurements: Iterable[Measurement],
    *,
    max_payload_bytes: int,
    now: datetime | None = None,
) -> list[int]:
    """Store publishable readings as frames and return their outbox IDs.

    Readings that are not publishable are skipped. Queuing the same readings
    again in the same order yields the same frames, which are stored once.
    """
    if not isinstance(outbox, AlertOutbox):
        raise TypeError("outbox must be an AlertOutbox")
    publishable = []
    for measurement in measurements:
        if not isinstance(measurement, Measurement):
            raise TypeError("measurements must contain only Measurement values")
        if measurement.is_publishable():
            publishable.append(measurement)
    frames = pack_measurements(publishable, max_bytes=max_payload_bytes)
    return [
        outbox.enqueue(
            FRAME_PREFIX + hashlib.sha256(frame).hexdigest(),
            FRAME_PREFIX + base64.b64encode(frame).decode("ascii"),
            now=now,
        )
        for frame in frames
    ]


def _decode(payload: object) -> bytes | None:
    if not isinstance(payload, str) or not payload.startswith(FRAME_PREFIX):
        return None
    try:
        frame = base64.b64decode(payload[len(FRAME_PREFIX):], validate=True)
    except (binascii.Error, ValueError):
        return None
    return frame or None


@dataclass(frozen=True)
class DeliveryReport:
    """Outcome of one worker run, as outbox row IDs.

    ``delivered`` frames were accepted by the transport. ``uncertain`` frames
    failed in a way that may still have sent them, and were not sent again.
    ``rescheduled`` frames will be tried later; ``exhausted`` ones reached the
    attempt limit and will not be. ``awaiting`` frames were handed to the
    transport and wait for an acknowledgement. ``foreign`` rows were not frames.
    ``deferred_seconds`` is set when pacing stopped the run early.
    """

    delivered: tuple[int, ...] = ()
    uncertain: tuple[int, ...] = ()
    rescheduled: tuple[int, ...] = ()
    exhausted: tuple[int, ...] = ()
    foreign: tuple[int, ...] = ()
    awaiting: tuple[int, ...] = ()
    deferred_seconds: float | None = None


class MeshDeliveryWorker:
    """Send due frames from an outbox through one transport.

    Failures wait according to ``policy``, counted per frame across runs and
    restarts. Failures that can never succeed wait the policy's longest delay,
    in case the setup changes. After ``max_attempts`` failures a frame is left
    for an operator, listed by ``AlertOutbox.exhausted``.

    A frame whose send may have reached the radio is recorded as delivered
    and reported as uncertain, unless ``resend_uncertain`` is true, in which
    case it is retried and may be broadcast twice.

    With ``ack_timeout_seconds`` set, a frame counts as delivered only when an
    acknowledgement names it (see ``mesh_ack.apply_ack``). Each send, including
    one that may or may not have gone out, uses an attempt, and the frame is
    sent again if no acknowledgement arrives within the timeout. Receivers
    should discard repeated frames by their identifier.
    """

    def __init__(
        self,
        outbox: AlertOutbox,
        transport: MeshTransport,
        policy: RetryPolicy,
        *,
        max_attempts: int,
        lease_seconds: int = 120,
        resend_uncertain: bool = False,
        ack_timeout_seconds: int | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        if not isinstance(outbox, AlertOutbox):
            raise TypeError("outbox must be an AlertOutbox")
        validate_mesh_transport(transport)
        if not isinstance(policy, RetryPolicy):
            raise TypeError("policy must be a RetryPolicy")
        if type(max_attempts) is not int or max_attempts < 1:
            raise ValueError("max_attempts must be a positive integer")
        if type(lease_seconds) is not int or lease_seconds < 1:
            raise ValueError("lease_seconds must be a positive integer")
        if not isinstance(resend_uncertain, bool):
            raise TypeError("resend_uncertain must be a boolean")
        if ack_timeout_seconds is not None and (
            type(ack_timeout_seconds) is not int or ack_timeout_seconds < 1
        ):
            raise ValueError("ack_timeout_seconds must be a positive integer or None")
        self._ack_timeout = ack_timeout_seconds
        self._outbox = outbox
        self._transport = transport
        self._policy = policy
        self._max_attempts = max_attempts
        self._lease = lease_seconds
        self._resend_uncertain = resend_uncertain
        self._clock = clock

    def _now(self) -> datetime:
        now = self._clock()
        if not isinstance(now, datetime) or now.utcoffset() is None:
            raise ValueError("clock must return a timezone-aware datetime")
        return now

    def run_once(self, *, limit: int = 20) -> DeliveryReport:
        """Send up to ``limit`` due frames, oldest first, and report the outcome.

        The lease on each frame is renewed just before it is sent, so
        ``lease_seconds`` must exceed the longest single send, including any
        retry wrapper's waiting. Unexpected exceptions release the unsent
        claims and propagate.
        """
        claims = self._outbox.claim_due(
            now=self._now(), lease_seconds=self._lease, limit=limit,
            max_attempts=self._max_attempts,
        )
        results: dict[str, list[int]] = {
            "delivered": [], "uncertain": [], "rescheduled": [], "exhausted": [],
            "foreign": [], "awaiting": [],
        }
        deferred: float | None = None
        pending = list(claims)
        try:
            while pending:
                item = pending[0]
                item_id, token = int(item["id"]), str(item["claim_token"])
                frame = _decode(item["payload"])
                if frame is None:
                    self._outbox.release_claim(item_id, token, now=self._now())
                    results["foreign"].append(item_id)
                    pending.pop(0)
                    continue
                if not self._outbox.renew_lease(
                    item_id, token, now=self._now(), lease_seconds=self._lease
                ):
                    pending.pop(0)  # The lease expired; another worker may own it.
                    continue
                try:
                    receipt = self._transport.send(frame)
                except PacingDeferredError as exc:
                    deferred = exc.retry_after_seconds
                    break
                except TransportError as exc:
                    pending.pop(0)
                    if exc.maybe_sent and self._ack_timeout is not None:
                        self._await_ack(item_id, token, str(exc) or type(exc).__name__)
                        results["awaiting"].append(item_id)
                        continue
                    if exc.maybe_sent and not self._resend_uncertain:
                        self._outbox.acknowledge(
                            item_id, delivered_at=self._now(), claim_token=token
                        )
                        results["uncertain"].append(item_id)
                        continue
                    attempt = int(item["attempts"]) + 1
                    delay = (
                        self._policy.delay_seconds(attempt) if exc.retryable
                        else float(self._policy.max_delay_seconds)
                    )
                    self._outbox.reschedule(
                        item_id, retry_at=self._now() + timedelta(seconds=delay),
                        error=str(exc) or type(exc).__name__, claim_token=token,
                    )
                    key = "exhausted" if attempt >= self._max_attempts else "rescheduled"
                    results[key].append(item_id)
                    continue
                pending.pop(0)
                if not isinstance(receipt, SendReceipt):
                    raise TransportContractError("transport.send must return a SendReceipt")
                if self._ack_timeout is not None:
                    self._await_ack(item_id, token, "awaiting acknowledgement")
                    results["awaiting"].append(item_id)
                    continue
                self._outbox.acknowledge(item_id, delivered_at=self._now(), claim_token=token)
                results["delivered"].append(item_id)
        finally:
            for item in pending:
                self._outbox.release_claim(
                    int(item["id"]), str(item["claim_token"]), now=self._now()
                )
        return DeliveryReport(
            **{key: tuple(ids) for key, ids in results.items()}, deferred_seconds=deferred
        )

    def _await_ack(self, item_id: int, token: str, note: str) -> None:
        self._outbox.reschedule(
            item_id, retry_at=self._now() + timedelta(seconds=self._ack_timeout),
            error=note, claim_token=token,
        )
