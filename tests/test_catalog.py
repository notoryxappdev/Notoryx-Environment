from notoryx_environment.catalog import SensorCatalog
from notoryx_environment.descriptors import SensorDescriptor


def descriptor(name="Outdoor weather", *, sensor_id="weather-01"):
    return SensorDescriptor(
        sensor_id=sensor_id,
        display_name=name,
        metrics=("temperature", "humidity"),
        units=("C", "%"),
        hardware_family="RAK-WisBlock",
        firmware_version="1.2.0",
        location_label="North ridge",
        tags=("outdoor", "weather"),
    )


def test_catalog_persists_descriptors_across_instances(tmp_path):
    path = tmp_path / "inventory.sqlite3"
    SensorCatalog(path).upsert(descriptor())
    loaded = SensorCatalog(path).get("weather-01")
    assert loaded == descriptor()


def test_upsert_replaces_existing_descriptor(tmp_path):
    catalog = SensorCatalog(tmp_path / "inventory.sqlite3")
    catalog.upsert(descriptor())
    catalog.upsert(descriptor("North ridge weather station"))
    assert catalog.get("weather-01").display_name == "North ridge weather station"
    assert len(catalog.list_sensors()) == 1


def test_list_is_sorted_and_remove_reports_existence(tmp_path):
    catalog = SensorCatalog(tmp_path / "inventory.sqlite3")
    catalog.upsert(descriptor(sensor_id="z-sensor"))
    catalog.upsert(descriptor(sensor_id="a-sensor"))
    assert [item.sensor_id for item in catalog.list_sensors()] == ["a-sensor", "z-sensor"]
    assert catalog.remove("a-sensor") is True
    assert catalog.remove("a-sensor") is False
    assert catalog.get("a-sensor") is None


def test_catalog_rejects_memory_database():
    import pytest

    with pytest.raises(ValueError, match="file-backed"):
        SensorCatalog(":memory:")
