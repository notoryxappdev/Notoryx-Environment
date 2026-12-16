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


def test_meshcore_adapter_is_exported_without_its_optional_dependency():
    import subprocess
    import sys

    code = (
        "import sys; import notoryx_environment as env; "
        "assert 'MeshCoreTransport' in env.__all__; assert env.MeshCoreTransport; "
        "assert 'meshcore' not in sys.modules"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
