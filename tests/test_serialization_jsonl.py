from notoryx_environment.models import Measurement, Quality
from notoryx_environment.serialization import (
    iter_measurement_jsonl, load_measurements_jsonl,
)


def test_jsonl_round_trip_is_lazy_and_preserves_all_fields():
    source = [
        Measurement("s1", "temperature", 21.5, "C", "2026-12-06T10:00:00Z"),
        Measurement("s2", "humidity", 48, "%", "2026-12-06T10:01:00Z",
                    Quality.STALE, "cal-2"),
    ]
    encoded = iter_measurement_jsonl(iter(source))
    assert iter(encoded) is encoded
    lines = list(encoded)
    decoded = load_measurements_jsonl(iter(lines))
    assert iter(decoded) is decoded
    assert list(decoded) == source


def test_jsonl_skips_blank_lines_and_reports_original_line_number():
    first = Measurement("s1", "temperature", 20, "C", "2026-12-06T10:00:00Z")
    lines = list(iter_measurement_jsonl([first]))
    assert list(load_measurements_jsonl(["", lines[0], "  "])) == [first]
    try:
        list(load_measurements_jsonl([lines[0], "{bad json}"]))
    except ValueError as exc:
        assert "line 2" in str(exc)
    else:
        raise AssertionError("invalid JSONL should fail")


def test_jsonl_rejects_unknown_schema_version():
    line = iter_measurement_jsonl([
        Measurement("s1", "temperature", 20, "C", "2026-12-06T10:00:00Z")
    ])
    import json
    payload = json.loads(next(line))
    payload["schema_version"] = 99
    with __import__("pytest").raises(ValueError, match="line 1"):
        list(load_measurements_jsonl([json.dumps(payload)]))
