import pytest

from notoryx_environment.alerts import Alert
from notoryx_environment.delivery import AlertDeliveryPolicy, delivery_channels


def alert(severity):
    return Alert("s1", "temperature", 42, "C", severity)


def test_policy_routes_qualifying_alerts_to_configured_channels():
    policy = AlertDeliveryPolicy(("local", "mesh"), "warning")
    assert delivery_channels(alert("warning"), policy) == ("local", "mesh")
    assert delivery_channels(alert("critical"), policy) == ("local", "mesh")
    assert delivery_channels(alert("info"), policy) == ()


def test_policy_can_disable_delivery_and_validate_configuration():
    assert delivery_channels(alert("critical"), AlertDeliveryPolicy(enabled=False)) == ()
    with pytest.raises(ValueError, match="minimum_severity"):
        AlertDeliveryPolicy(minimum_severity="urgent")
    with pytest.raises(ValueError, match="duplicates"):
        AlertDeliveryPolicy(channels=("mesh", "mesh"))
