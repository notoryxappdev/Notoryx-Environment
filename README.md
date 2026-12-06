# NOTORYX ENVIRONMENT

**Status:** Early functional offline-first monitoring core  
**Role:** Environmental and infrastructure sensing for resilient mesh deployments.

ENVIRONMENT collects and processes local observations—such as weather, water level, temperature, and power status—for deployments where conventional connectivity may be unavailable or unreliable.

## Implemented today

- Immutable measurement model with sensor identity, metric, value, unit, timestamp, quality, and optional calibration metadata.
- Deterministic simulated sensor for repeatable development and tests.
- Range validation for out-of-range and non-finite readings.
- Timestamp freshness checks with timezone-aware timestamps and future-time rejection.
- Hardware-independent sensor protocol for future ESP32 and RAK WisBlock adapters.
- Local processing pipeline: read, validate, freshness-check, persist, and optionally alert.
- Compact threshold alerts that suppress stale, invalid, and non-finite readings.
- Local SQLite persistence and indexed retrieval through the standard library.

This is a library, not yet a packaged end-user app. Physical sensor drivers, mesh transports, a dashboard, and field testing are not implemented.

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

Use normalized ISO 8601 UTC timestamps for reliable chronological ordering. The caller is responsible for supplying the observation timestamp and choosing a writable database location.

## Development checks

```bash
python -m compileall -q src tests
python -m pytest
```

GitHub Actions runs package installation, compilation, and the test suite on pushes and pull requests across supported Python versions.

## Planned work

1. Implement and hardware-test ESP32 and RAK WisBlock sensor adapters.
2. Define a versioned measurement schema and units policy.
3. Add configurable database retention and schema migrations.
4. Define compact mesh messages, priorities, acknowledgements, and rate limits.
5. Add protocol adapters for MeshCore and Meshtastic after transport requirements are verified.
6. Build an operator interface for sensor health, last-seen times, thresholds, and alert history.
7. Complete offline recovery, security, performance, and field validation.

## Candidate sensor categories

- Weather: temperature, humidity, pressure, wind, and precipitation where supported.
- Water: level, rise rate, and flood-threshold observations.
- Infrastructure: enclosure temperature, door/tamper state, and equipment health.
- Power: supply voltage, battery state, and charging status, coordinated with NOTORYX POWER.

## Safety and reliability

Environmental readings are informational, not certified life-safety instruments. Stale, out-of-range, and sensor-fault readings must remain distinguishable and must not be presented as current valid conditions. Do not use this software as the sole basis for emergency decisions.

## Architecture

See [docs/architecture.md](docs/architecture.md) for the current design, data flow, storage behavior, and explicit implementation gaps.
