def test_stable_additions_are_available_from_package_namespace():
    from notoryx_environment import (
        AlertOutbox,
        SensorDescriptor,
        apply_migrations,
        validate_sensor_capability,
    )

    assert AlertOutbox.__name__ == "AlertOutbox"
    assert SensorDescriptor.__name__ == "SensorDescriptor"
    assert callable(apply_migrations)
    assert callable(validate_sensor_capability)
