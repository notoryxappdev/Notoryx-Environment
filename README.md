# NOTORYX ENVIRONMENT

**Status:** Project foundation / research  
**Role:** Environmental and infrastructure sensing for resilient mesh deployments.

## Mission

Collect and distribute useful local environmental and infrastructure observations—such as weather, water level, temperature, and power status—when conventional connectivity is unavailable or unreliable.

## Design goals

- Support modular sensor inputs and documented hardware profiles.
- Timestamp measurements and include units, calibration state, and sensor provenance.
- Operate with low power and intermittent connectivity.
- Provide configurable local thresholds and alert policies.
- Avoid presenting stale or unverified readings as current conditions.
- Keep alert payloads compact for constrained networks.

## Initial architecture

1. **Sensor adapters:** hardware-specific acquisition modules.
2. **Measurement model:** value, unit, timestamp, sensor identity, location precision, quality, and calibration metadata.
3. **Local processing:** validation, threshold evaluation, buffering, and retention.
4. **Mesh transport:** protocol-specific output adapters with rate limits and priority rules.
5. **Operator interface:** sensor health, last-seen time, thresholds, and alert history.

## Candidate sensor categories

- Weather: temperature, humidity, pressure, wind, and precipitation where supported.
- Water: level, rise rate, and flood-threshold observations.
- Infrastructure: enclosure temperature, door/tamper state, and equipment health.
- Power: supply voltage, battery state, and charging status, coordinated with NOTORYX POWER.

## Milestones

- [ ] Select an initial sensor platform and document its interface.
- [ ] Define the versioned measurement schema and units policy.
- [ ] Implement local validation and timestamped storage.
- [ ] Add one sensor adapter and simulated-data tests.
- [ ] Define compact alert messages, priorities, and rate limits.
- [ ] Test offline operation, recovery, and stale-data handling.

## Safety and reliability

Environmental readings are informational, not certified life-safety instruments. Alerting must identify sensor faults and stale data. Emergency use requires independent validation and appropriate certified equipment.

## Integration

ENVIRONMENT can publish selected observations to supported mesh adapters and provide geospatial observations to NOTORYX ATLAS.

## Current state

This repository is a newly created project foundation. No sensor hardware support or operational alerting is implemented yet.
