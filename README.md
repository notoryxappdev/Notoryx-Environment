# NOTORYX ENVIRONMENT

**Status:** Early functional Python library foundation  
**Role:** Environmental and infrastructure sensing for resilient mesh deployments.

ENVIRONMENT collects and processes local observations—such as weather, water level, temperature, and power status—for deployments where conventional connectivity may be unavailable or unreliable.

## Implemented today

- Immutable measurement model with sensor identity, metric, value, unit, timestamp, quality, and optional calibration metadata.
- Deterministic simulated sensor for repeatable development and tests.
- Range validation that marks invalid readings as out-of-range or sensor-fault.
- Compact threshold alerts that suppress non-publishable readings.
- Local SQLite persistence and retrieval through the standard library.

This is a library, not yet a packaged end-user app. Physical sensor drivers, mesh transports, a dashboard, and field testing are not implemented.

## Quick start

Requires Python 3.11 or newer. From the repository root:

```bash
python -m pip install -e ".[dev]"
python - <<'PY'
from notoryx_environment import Measurement, MeasurementStore, SimulatedSensor, validate

sensor = SimulatedSensor("weather-01", "temperature", "C", [20.5, 21.0])
reading = validate(sensor.read("2026-12-05T20:00:00Z"), minimum=-40, maximum=85)
store = MeasurementStore("data/environment.sqlite3")
store.save(reading)
print(store.latest("weather-01", "temperature"))
PY
```

Use normalized ISO 8601 UTC timestamps for reliable chronological ordering. The caller is responsible for supplying the timestamp and choosing a writable database location.

## Development checks

```bash
python -m pytest
```

GitHub Actions runs the test suite on pushes and pull requests.

## Planned work

1. Select and document the first physical sensor platform and its interface.
2. Define a versioned measurement schema and units policy.
3. Add stale-reading detection and configurable retention.
4. Implement a hardware adapter with simulated and hardware-in-the-loop tests.
5. Define compact mesh messages, priorities, acknowledgements, and rate limits.
6. Add protocol adapters for MeshCore and Meshtastic after transport requirements are verified.
7. Build an operator interface for sensor health, last-seen times, thresholds, and alert history.
8. Complete offline recovery, security, performance, and field validation.

## Candidate sensor categories

- Weather: temperature, humidity, pressure, wind, and precipitation where supported.
- Water: level, rise rate, and flood-threshold observations.
- Infrastructure: enclosure temperature, door/tamper state, and equipment health.
- Power: supply voltage, battery state, and charging status, coordinated with NOTORYX POWER.

## Safety and reliability

Environmental readings are informational, not certified life-safety instruments. Stale, out-of-range, and sensor-fault readings must remain distinguishable and must not be presented as current valid conditions. Do not use this software as the sole basis for emergency decisions.

## Architecture

See [docs/architecture.md](docs/architecture.md) for the current design, data flow, storage behavior, and explicit implementation gaps.
