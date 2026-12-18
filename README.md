# NOTORYX ENVIRONMENT

**Status:** Early functional offline-first monitoring core  
**Role:** Environmental and infrastructure sensing for resilient mesh deployments.

ENVIRONMENT collects and processes local observations—such as weather, water level, temperature, and power status—for deployments where conventional connectivity may be unavailable or unreliable.

## Implemented today

- Immutable measurement model with sensor identity, metric, value, unit, timestamp, quality, and optional calibration metadata.
- Deterministic simulated sensor for repeatable development and tests.
- Range validation for out-of-range and non-finite readings.
- Timestamp freshness checks with timezone-aware timestamps and future-time rejection.
- Hardware-independent sensor descriptors and declared-capability validation.
- Sensor registry with per-sensor policies.
- Local processing pipeline: read, validate, freshness-check, persist, and optionally alert.
- Directional threshold alerts, hysteresis, persistent alert history, and deterministic delivery policies.
- Local SQLite persistence, versioned schema migrations, indexed retrieval, backups, diagnostics, and sensor catalog.
- Durable alert outbox with idempotent enqueue, retry scheduling, and explicit acknowledgement. Transport I/O remains external.
- Measurement JSON serialization, CSV export, unit conversion, calibration profiles, aggregation, and time-series bucketing.

This is a library, not yet a packaged end-user app. MeshCore and Meshtastic transport adapters exist but have not been tested on radios. Physical sensor drivers, a dashboard, and field testing are not implemented.

## Quick start

Requires Python 3.11 or newer. From the repository root:

```bash
python -m pip install -e ".[dev]"
python - <<'PY'
from datetime import datetime, timezone
from notoryx_environment import (
    EnvironmentMonitor, MeasurementStore, SensorPolicy, SimulatedSensor,
)

sensor = SimulatedSensor("weather-01", "temperature", "C", [20.5, 21.0])
store = MeasurementStore("data/environment.sqlite3")
monitor = EnvironmentMonitor(store)
result = monitor.process(
    sensor,
    "2026-12-05T20:00:00Z",
    SensorPolicy(minimum=-40, maximum=85, max_age_seconds=300),
    now=datetime(2026, 12, 5, 20, 0, tzinfo=timezone.utc),
)
print(result.measurement)
print(result.alert)
PY
```

The package also exposes `SensorDescriptor`, `validate_sensor_capability`, `AlertOutbox`, and `apply_migrations` from its top-level namespace. Use normalized ISO 8601 UTC timestamps for reliable chronological ordering. The caller is responsible for supplying the observation timestamp and choosing a writable database location.

## Development checks

```bash
python -m compileall -q src tests
python -m pytest
```

GitHub Actions runs package installation, compilation, and the test suite on pushes and pull requests across supported Python versions.

## Planned work

1. Implement and hardware-test ESP32 and RAK WisBlock sensor adapters.
2. Define compact mesh messages, priorities, acknowledgements, and rate limits.
3. Add protocol adapters for MeshCore and Meshtastic after transport requirements are verified.
4. Build an operator interface for sensor health, last-seen times, thresholds, and alert history.
5. Complete offline recovery, security, performance, and field validation.

## Candidate sensor categories

- Weather: temperature, humidity, pressure, wind, and precipitation where supported.
- Water: level, rise rate, and flood-threshold observations.
- Infrastructure: enclosure temperature, door/tamper state, and equipment health.
- Power: supply voltage, battery state, and charging status, coordinated with NOTORYX POWER.

## Safety and reliability

Environmental readings are informational, not certified life-safety instruments. Stale, out-of-range, and sensor-fault readings must remain distinguishable and must not be presented as current valid conditions. Do not use this software as the sole basis for emergency decisions.

## Architecture

See [docs/architecture.md](docs/architecture.md) for the current design, data flow, storage behavior, and explicit implementation gaps.

## Recovery status

This repository was restored on 2026-12-09 after the original host account was lost.

- Git history is intact up to pull request 18.
- The latest commit restores the `v0.2.0-alpha.1` source (191 tests). The individual commits between pull request 18 and alpha.1 were not recoverable, so that work arrives as one commit.
- `docs/architecture.md` dates from pull request 18 and does not yet describe the modules added in alpha.1.
- Later work was not recovered and is being rebuilt. Rebuilt so far: bounded mesh payloads, the transport interface, send pacing, the MeshCore and Meshtastic adapters, transport retry, a durable delivery worker, and acknowledgement tracking. Still to come: transport failover, a receive path in the radio adapters, ESP32 and WisBlock sensor foundations, and simulated end to end mesh tests.

Nothing here has been tested on sensor or radio hardware.
