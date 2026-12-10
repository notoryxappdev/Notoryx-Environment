from notoryx_environment.models import Measurement
from notoryx_environment.storage import MeasurementStore


def test_iterator_streams_all_pages_in_existing_order(tmp_path):
    store = MeasurementStore(tmp_path / "stream.sqlite3")
    for index in range(7):
        store.save(Measurement("s1", "temperature", index, "C", f"2026-12-06T10:00:0{index}Z"))
    expected = store.list_measurements(limit=20)
    assert list(store.iter_measurements(page_size=2)) == expected


def test_iterator_applies_sensor_and_metric_filters(tmp_path):
    store = MeasurementStore(tmp_path / "stream.sqlite3")
    store.save(Measurement("s1", "temperature", 20, "C", "2026-12-06T10:00:00Z"))
    store.save(Measurement("s1", "humidity", 50, "%", "2026-12-06T10:01:00Z"))
    store.save(Measurement("s2", "temperature", 22, "C", "2026-12-06T10:02:00Z"))
    rows = list(store.iter_measurements(page_size=1, sensor_id="s1", metric="temperature"))
    assert len(rows) == 1 and rows[0].value == 20


def test_iterator_validates_page_size(tmp_path):
    import pytest
    store = MeasurementStore(tmp_path / "stream.sqlite3")
    with pytest.raises(ValueError, match="page_size"):
        list(store.iter_measurements(page_size=0))
