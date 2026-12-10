from datetime import datetime, timezone

import pytest

from notoryx_environment.calibration import Calibration
from notoryx_environment.calibration_store import CalibrationStore

START = datetime(2026, 12, 6, 10, tzinfo=timezone.utc)


def test_calibration_persists_and_reloads_with_validity_window(tmp_path):
    path = tmp_path / "calibrations.sqlite3"
    calibration = Calibration("cal-1", "sensor-1", "temperature", "C", 1.1, -2, START, None)
    CalibrationStore(path).save(calibration)
    reopened = CalibrationStore(path)
    assert reopened.get("cal-1") == calibration
    assert reopened.list_ids(sensor_id="sensor-1") == ("cal-1",)


def test_calibration_upsert_and_delete(tmp_path):
    store = CalibrationStore(tmp_path / "calibrations.sqlite3")
    store.save(Calibration("cal-1", "sensor-1", "temperature", "C"))
    updated = Calibration("cal-1", "sensor-1", "temperature", "C", 2, 3)
    store.save(updated)
    assert store.get("cal-1") == updated
    assert store.delete("cal-1")
    assert not store.delete("cal-1")
    assert store.get("cal-1") is None


def test_store_rejects_invalid_inputs_and_memory_database(tmp_path):
    store = CalibrationStore(tmp_path / "calibrations.sqlite3")
    with pytest.raises(TypeError, match="Calibration"):
        store.save(object())
    with pytest.raises(ValueError, match="file-backed"):
        CalibrationStore(":memory:")
