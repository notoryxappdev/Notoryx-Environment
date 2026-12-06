# NOTORYX ENVIRONMENT architecture

## Current implementation

ENVIRONMENT is currently a Python 3.11+ library foundation, not a mobile or desktop application. It provides:

- An immutable `Measurement` data model with sensor identity, metric, value, unit, observation timestamp, quality, and optional calibration ID.
- A deterministic `SimulatedSensor` for development and repeatable tests.
- Range validation that marks readings outside configured bounds as non-publishable.
- Compact threshold alert payloads for constrained transports.
- A local SQLite `MeasurementStore` for offline persistence and retrieval.

## Data flow

1. A hardware adapter or simulator produces a `Measurement`.
2. The caller validates the reading and assigns an explicit quality state.
3. The caller persists the reading locally.
4. Alert policy evaluates eligible readings and produces a compact alert only when a threshold is crossed.
5. A future transport adapter may publish approved observations to MeshCore or Meshtastic; transport is deliberately not simulated as operational today.

## Storage

SQLite is used through Python's standard library. The database is created at the path supplied to `MeasurementStore`; callers are responsible for choosing a writable, durable location and for backup/retention policy. Timestamps are stored as supplied. Use normalized ISO 8601 UTC timestamps when chronological ordering across time zones is required.

## Quality and safety

Only readings with `Quality.VALID` should be published. Stale, out-of-range, and sensor-fault readings must remain distinguishable. These readings are informational and are not certified life-safety measurements. Do not use this library as the sole basis for flood, weather, or infrastructure emergency decisions.

## Not implemented yet

- Physical sensor drivers and hardware-in-the-loop verification.
- MeshCore and Meshtastic transport adapters, acknowledgements, and airtime/rate-limit policy.
- Device provisioning, remote configuration, authentication, and operator UI.
- Automated stale-reading detection, retention/cleanup, and database migration tooling.
- Production packaging, deployment, and field validation.
