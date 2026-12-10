import json

import pytest

from notoryx_environment.monitor import SensorPolicy
from notoryx_environment.site_profiles import PROFILE_SCHEMA_VERSION, SiteProfile


def test_site_profile_round_trips_deterministically():
    profile = SiteProfile(
        "north-ridge",
        {
            "water-2": SensorPolicy(max_age_seconds=90, maximum=5, alert_threshold=4),
            "weather-1": SensorPolicy(minimum=-40, maximum=85),
        },
    )
    encoded = profile.to_json()
    restored = SiteProfile.from_json(encoded)
    assert restored == profile
    assert encoded == restored.to_json()
    assert list(restored.policies) == ["water-2", "weather-1"]


def test_profile_policies_are_read_only():
    profile = SiteProfile("site-a", {"sensor-a": SensorPolicy()})
    with pytest.raises(TypeError):
        profile.policies["sensor-b"] = SensorPolicy()


def test_profile_rejects_unknown_schema_and_fields():
    payload = {
        "schema_version": PROFILE_SCHEMA_VERSION + 1,
        "site_id": "site-a",
        "policies": {},
    }
    with pytest.raises(ValueError, match="schema version"):
        SiteProfile.from_json(json.dumps(payload))
    payload["schema_version"] = PROFILE_SCHEMA_VERSION
    payload["extra"] = True
    with pytest.raises(ValueError, match="unknown top-level"):
        SiteProfile.from_json(json.dumps(payload))


def test_profile_rejects_unknown_policy_fields_and_invalid_values():
    payload = {
        "schema_version": PROFILE_SCHEMA_VERSION,
        "site_id": "site-a",
        "policies": {"sensor-a": {"minimum": 10, "maximum": 1}},
    }
    with pytest.raises(ValueError, match="invalid policy"):
        SiteProfile.from_json(json.dumps(payload))
    payload["policies"]["sensor-a"] = {"unexpected": "value"}
    with pytest.raises(ValueError, match="unknown fields"):
        SiteProfile.from_json(json.dumps(payload))


def test_profile_validates_site_and_sensor_identifiers():
    with pytest.raises(ValueError, match="site_id"):
        SiteProfile(" ", {})
    with pytest.raises(ValueError, match="sensor IDs"):
        SiteProfile("site-a", {" ": SensorPolicy()})
