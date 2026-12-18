# NOTORYX ENVIRONMENT architecture

## Current implementation

ENVIRONMENT is a Python 3.11+ offline-first library foundation, not yet a mobile or desktop application. It provides:

- An immutable `Measurement` model with sensor identity, metric, value, unit, observation timestamp, quality, and optional calibration ID.
- A deterministic `SimulatedSensor` for repeatable development and tests.
- Range validation that marks non-finite values as sensor faults and out-of-range values as non-publishable.
- Timestamp freshness evaluation that requires timezone-aware ISO 8601 values and rejects future observations.
- A `Sensor` protocol so simulators and future ESP32/RAK WisBlock hardware adapters can share one processing interface.
- An `EnvironmentMonitor` pipeline that reads, validates, checks freshness, persists, and optionally generates a threshold alert.
- Compact threshold alert payloads and indexed SQLite persistence.
- Size-bounded binary mesh frames (`mesh_payload`): measurements are packed in order into frames that never exceed a caller-supplied byte budget, with strict decoding that rejects truncated, corrupt or unknown frames. Byte budgets are not yet verified against real radio firmware.
- An injectable `MeshTransport` interface (`mesh_transport`): `publish_measurements` withholds readings that are not publishable, packs the rest to the transport's limit, sends in order, and reports what was sent and what was not. An in-memory transport is included for tests.
- Local send pacing (`mesh_pacing`): `PacedMeshTransport` enforces a minimum gap and an optional cap per sliding window. Early sends are deferred without reaching the radio. Limits come from the caller, reset on restart, and are not an airtime or duty cycle calculation.
- Transport retry (`mesh_retry`): `RetryingMeshTransport` repeats retryable failures with a growing delay, within a limit on attempts and on waiting time. It wraps a paced transport so retries obey pacing. A frame that may already have been sent is not repeated unless the caller allows it. Nothing is persisted.
- Durable delivery (`mesh_delivery`): `queue_measurements` stores publishable readings as frames in an `AlertOutbox`, so they survive restarts and outages. `MeshDeliveryWorker.run_once` sends due frames, waits longer after each failure, stops early for pacing, and leaves a frame for an operator after a set number of failures. A frame that may already have been sent is recorded and reported, not sent again, unless the caller allows it. Use an outbox database for frames only.
- Acknowledgements (`mesh_ack`): a receiving station answers with a small acknowledgement frame listing an 8 byte identifier for each frame it stored. `apply_ack` marks those frames delivered in the outbox. With `ack_timeout_seconds` set, the delivery worker sends a frame again when no acknowledgement arrives in time. Acknowledgements are not authenticated, and the radio adapters cannot receive yet, so they cannot travel over a radio today.
- A MeshCore adapter (`meshcore_transport`): `MeshCoreTransport` sends frames of up to 163 bytes as binary channel datagrams through a connected companion radio, using the optional `meshcore` package. Datagrams are not acknowledged. It is tested against the real client code with a fake connection, not on radio hardware.
- A Meshtastic adapter (`meshtastic_transport`): `MeshtasticTransport` broadcasts frames of up to 219 bytes on a private application port through a connected radio, using the optional `meshtastic` package, which is licensed under GPL 3.0 only. No acknowledgements are requested. It is tested against the real library code with a fake connection, not on radio hardware.

## Data flow

1. A sensor adapter implements `read(timestamp) -> Measurement`.
2. `EnvironmentMonitor.process` applies the configured `SensorPolicy` range bounds.
3. The freshness check marks old readings stale; it rejects naive timestamps and future observations rather than silently guessing.
4. Every processed reading, including stale and out-of-range readings, is persisted for diagnostics and history.
5. Threshold alerts are generated only for finite, publishable measurements above the configured threshold.
6. A future transport adapter may publish approved observations to MeshCore or Meshtastic. The `MeshTransport` interface is defined for this, and MeshCore and Meshtastic adapters exist, but no radio transport has been tested on hardware or is represented as operational. A send receipt means a transport accepted a frame, not that another node received it.

## Storage

SQLite is used through Python's standard library. The database is created at the path supplied to `MeasurementStore`; callers are responsible for choosing a writable, durable location and for backup/retention policy. Timestamps are stored as supplied. Use normalized ISO 8601 UTC timestamps for reliable chronological ordering.

## Hardware strategy

The processing core is hardware-independent. The recommended implementation path is a shared `Sensor` protocol with separate adapters for ESP32 and RAK WisBlock platforms. Hardware-specific libraries should remain inside adapter packages; they must not leak into the core dependency set. Hardware-in-the-loop validation is required before declaring a driver supported.

## Quality and safety

Only readings with `Quality.VALID` should be published. Stale, out-of-range, and sensor-fault readings remain distinguishable and are retained locally. These readings are informational and are not certified life-safety measurements. Do not use this library as the sole basis for flood, weather, or infrastructure emergency decisions.

## Not implemented yet

- Physical sensor drivers and hardware-in-the-loop verification for ESP32 and RAK WisBlock.
- Hardware testing of the MeshCore and Meshtastic adapters, receiving frames and acknowledgements in those adapters, and airtime policy.
- Device provisioning, remote configuration, authentication, and operator UI.
- Automated database retention/cleanup and schema migration tooling.
- Production packaging, deployment, and field validation.
