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


def test_mesh_payload_api_is_exported():
    import notoryx_environment as env

    for name in ("PayloadTooLargeError", "encode_measurement", "pack_measurements", "unpack_measurements"):
        assert name in env.__all__
        assert hasattr(env, name)


def test_mesh_transport_api_is_exported():
    import notoryx_environment as env

    for name in (
        "InMemoryMeshTransport",
        "MeshTransport",
        "PublishReport",
        "SendReceipt",
        "TransportContractError",
        "TransportError",
        "publish_measurements",
        "validate_mesh_transport",
    ):
        assert name in env.__all__
        assert hasattr(env, name)


def test_mesh_pacing_api_is_exported():
    import notoryx_environment as env

    for name in ("PacedMeshTransport", "PacingDeferredError", "PacingPolicy", "SendPacer"):
        assert name in env.__all__
        assert hasattr(env, name)
