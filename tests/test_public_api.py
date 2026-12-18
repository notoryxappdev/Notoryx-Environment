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


def test_radio_adapters_are_exported_without_their_optional_dependencies():
    import subprocess
    import sys

    code = (
        "import sys; import notoryx_environment as env\n"
        "for name in ('MeshCoreTransport', 'MeshtasticTransport'):\n"
        "    assert name in env.__all__ and getattr(env, name)\n"
        "assert not {'meshcore', 'meshtastic'} & set(sys.modules)"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_transport_retry_is_exported():
    import notoryx_environment as env

    assert "RetryingMeshTransport" in env.__all__
    assert env.RetryingMeshTransport


def test_delivery_worker_is_exported():
    import notoryx_environment as env

    for name in ("DeliveryReport", "MeshDeliveryWorker", "queue_measurements"):
        assert name in env.__all__ and getattr(env, name)


def test_acknowledgements_are_exported():
    import notoryx_environment as env

    for name in ("apply_ack", "decode_ack", "encode_acks", "frame_id", "is_ack"):
        assert name in env.__all__ and getattr(env, name)
