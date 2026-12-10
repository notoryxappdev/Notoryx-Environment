from datetime import datetime, timezone

import pytest

from notoryx_environment.calibration import Calibration
from notoryx_environment.calibration_store import CalibrationStore

AT = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def test_selects_only_matching_active_calibration(tmp_path):
    store = CalibrationStore(tmp_path / "calibrations.sqlite3")
    active = Calibration("active", "s1", "temperature", "C", 1.1, 2,
                         datetime(2026, 12, 6, 10, tzinfo=timezone.utc),
                         datetime(2026, 12, 6, 13, tzinfo=timezone.utc))
    store.save(active)
    store.save(Calibration("other-metric", "s1", "humidity", "%"))
    store.save(Calibration("other-sensor", "s2", "temperature", "C"))
    assert store.select_active("s1", "temperature", "C", at=AT) == active


def test_selection_respects_half_open_validity_boundaries(tmp_path):
    store = CalibrationStore(tmp_path / "calibrations.sqlite3")
    store.save(Calibration("ended", "s1", "temperature", "C", valid_until=AT))
    assert store.select_active("s1", "temperature", "C", at=AT) is None
    store.save(Calibration("starts", "s1", "temperature", "C", valid_from=AT))
    assert store.select_active("s1", "temperature", "C", at=AT).calibration_id == "starts"


def test_overlapping_active_profiles_are_rejected(tmp_path):
    store = CalibrationStore(tmp_path / "calibrations.sqlite3")
    store.save(Calibration("cal-a", "s1", "temperature", "C"))
    store.save(Calibration("cal-b", "s1", "temperature", "C"))
    with pytest.raises(ValueError, match="multiple active"):
        store.select_active("s1", "temperature", "C", at=AT)


def test_selection_validates_scope_and_aware_timestamp(tmp_path):
    store = CalibrationStore(tmp_path / "calibrations.sqlite3")
    with pytest.raises(ValueError, match="sensor_id"):
        store.select_active(" ", "temperature", "C", at=AT)
    with pytest.raises(ValueError, match="timezone"):
        store.select_active("s1", "temperature", "C", at=datetime(2026, 12, 6))
