import pytest

from notoryx_environment.mesh_payload import (
    FRAME_HEADER_BYTES,
    MAX_RECORDS_PER_FRAME,
    PayloadTooLargeError,
    encode_measurement,
    encode_record,
    pack_measurements,
    unpack_measurements,
)
from notoryx_environment.models import Measurement, Quality


def reading(index=0, **changes):
    values = dict(sensor_id="weather-01", metric="temperature", value=21.75 + index,
                  unit="C", observed_at="2026-12-06T11:59:00Z", quality=Quality.VALID,
                  calibration_id=None)
    values.update(changes)
    return Measurement(**values)


def test_round_trip_preserves_every_field():
    original = reading(calibration_id="cal-2026-01", quality=Quality.STALE, value=-3.125)
    assert unpack_measurements(encode_measurement(original, max_bytes=200)) == [original]


@pytest.mark.parametrize("quality", list(Quality))
def test_every_quality_round_trips(quality):
    original = reading(quality=quality)
    assert unpack_measurements(encode_measurement(original, max_bytes=200))[0].quality is quality


def test_offset_timestamps_are_normalized_to_utc():
    original = reading(observed_at="2026-12-06T06:59:00-05:00")
    decoded = unpack_measurements(encode_measurement(original, max_bytes=200))[0]
    assert decoded.observed_at == "2026-12-06T11:59:00Z"


def test_frame_is_much_smaller_than_json():
    from notoryx_environment.serialization import dumps_measurement
    original = reading()
    assert len(encode_measurement(original, max_bytes=200)) < len(dumps_measurement(original)) / 2


def test_single_measurement_over_budget_is_refused():
    original = reading()
    exact = FRAME_HEADER_BYTES + len(encode_record(original))
    assert len(encode_measurement(original, max_bytes=exact)) == exact
    with pytest.raises(PayloadTooLargeError, match="budget"):
        encode_measurement(original, max_bytes=exact - 1)


@pytest.mark.parametrize("budget", [48, 64, 100, 184, 233])
def test_packed_frames_never_exceed_budget_and_keep_order(budget):
    readings = [reading(i, sensor_id=f"sensor-{i:03d}") for i in range(60)]
    frames = pack_measurements(readings, max_bytes=budget)
    assert all(len(frame) <= budget for frame in frames)
    decoded = [m for frame in frames for m in unpack_measurements(frame)]
    assert decoded == readings


def test_packing_fills_frames_before_starting_a_new_one():
    readings = [reading(i) for i in range(10)]
    record = len(encode_record(readings[0]))
    frames = pack_measurements(readings, max_bytes=FRAME_HEADER_BYTES + 3 * record)
    assert [len(unpack_measurements(f)) for f in frames] == [3, 3, 3, 1]


def test_record_count_is_capped_per_frame():
    readings = [reading(i, sensor_id="s", metric="t", unit="C") for i in range(300)]
    frames = pack_measurements(readings, max_bytes=100_000)
    assert [len(unpack_measurements(f)) for f in frames] == [MAX_RECORDS_PER_FRAME, 45]


def test_oversized_member_fails_the_whole_batch():
    readings = [reading(0), reading(1, sensor_id="x" * 200)]
    with pytest.raises(PayloadTooLargeError, match="measurement 1"):
        pack_measurements(readings, max_bytes=100)


def test_empty_input_packs_to_no_frames():
    assert pack_measurements([], max_bytes=100) == []


@pytest.mark.parametrize("budget", [0, 3, -1])
def test_tiny_budgets_are_rejected(budget):
    with pytest.raises(ValueError, match="max_bytes"):
        pack_measurements([reading()], max_bytes=budget)


@pytest.mark.parametrize("budget", [True, 100.0, "100"])
def test_non_integer_budgets_are_rejected(budget):
    with pytest.raises(TypeError, match="max_bytes"):
        encode_measurement(reading(), max_bytes=budget)


@pytest.mark.parametrize("changes, message", [
    (dict(value=float("nan")), "value"),
    (dict(value=float("inf")), "value"),
    (dict(value=True), "value"),
    (dict(sensor_id=""), "sensor_id"),
    (dict(unit="   "), "unit"),
    (dict(metric="m" * 256), "metric"),
    (dict(calibration_id=""), "calibration_id"),
    (dict(observed_at="2026-12-06T11:59:00"), "timezone"),
    (dict(observed_at="2026-12-06T11:59:00.5Z"), "whole seconds"),
    (dict(observed_at="1969-12-31T23:59:59Z"), "time range"),
    (dict(observed_at="not a time"), "ISO 8601"),
])
def test_invalid_measurements_are_rejected(changes, message):
    with pytest.raises(ValueError, match=message):
        encode_record(reading(**changes))


def test_multibyte_text_round_trips():
    original = reading(sensor_id="station-ñ", unit="µg/m³")
    assert unpack_measurements(encode_measurement(original, max_bytes=200)) == [original]


def frame():
    return encode_measurement(reading(calibration_id="cal-1"), max_bytes=200)


@pytest.mark.parametrize("corrupt, message", [
    (lambda f: b"\x00" + f[1:], "not a NOTORYX"),
    (lambda f: f[:1] + b"\x02" + f[2:], "version"),
    (lambda f: f[:2] + b"\x00" + f[3:], "no records"),
    (lambda f: f[:2] + b"\x02" + f[3:], "truncated"),
    (lambda f: f[:-1], "truncated"),
    (lambda f: f + b"\x00", "trailing"),
    (lambda f: f[:3] + bytes([f[3] | 0x80]) + f[4:], "unknown flags"),
    (lambda f: f[:8] + b"\x7f\xf8" + b"\x00" * 6 + f[16:], "finite"),
    (lambda f: b"", "truncated"),
])
def test_corrupt_frames_are_rejected(corrupt, message):
    with pytest.raises(ValueError, match=message):
        unpack_measurements(corrupt(frame()))


def test_invalid_utf8_is_rejected():
    data = bytearray(frame())
    data[3 + 13 + 1] = 0xFF
    with pytest.raises(ValueError, match="UTF-8"):
        unpack_measurements(bytes(data))


def test_payload_must_be_bytes():
    with pytest.raises(TypeError):
        unpack_measurements("not bytes")
