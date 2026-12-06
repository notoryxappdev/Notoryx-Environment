import csv
from io import StringIO

from notoryx_environment.csv_export import COLUMNS, write_measurements_csv
from notoryx_environment.models import Measurement, Quality


def sample(sensor_id="sensor-1"):
    return Measurement(sensor_id, "temperature", 21.5, "C",
                       "2026-12-06T12:00:00Z", Quality.VALID, "cal-1")


def test_csv_has_stable_header_and_round_trips_values():
    stream = StringIO()
    assert write_measurements_csv([sample()], stream) == 1
    stream.seek(0)
    rows = list(csv.DictReader(stream))
    assert tuple(rows[0]) == COLUMNS
    assert rows[0]["sensor_id"] == "sensor-1"
    assert rows[0]["value"] == "21.5"
    assert rows[0]["quality"] == "valid"


def test_empty_export_still_writes_header(tmp_path):
    path = tmp_path / "exports" / "history.csv"
    assert write_measurements_csv([], path) == 0
    assert path.read_text(encoding="utf-8").strip() == ",".join(COLUMNS)


def test_spreadsheet_safe_mode_neutralizes_formula_text():
    stream = StringIO()
    write_measurements_csv([sample("=HYPERLINK(1)")], stream, spreadsheet_safe=True)
    assert "'=HYPERLINK(1)" in stream.getvalue()


def test_machine_export_preserves_original_text():
    stream = StringIO()
    write_measurements_csv([sample("=sensor")], stream)
    assert "=sensor" in stream.getvalue()
