import pytest

from notoryx_environment.hysteresis import ThresholdState, evaluate_threshold
from notoryx_environment.models import Measurement, Quality


def reading(value, quality=Quality.VALID):
    return Measurement("s1", "temperature", value, "C", "2026-01-01T00:00:00Z", quality)


def test_above_threshold_activates_once_and_uses_recovery_boundary():
    first = evaluate_threshold(reading(31), 30, 2)
    assert first.activated is True
    assert first.alert is not None
    assert first.state.active is True

    remains = evaluate_threshold(reading(29), 30, 2, first.state)
    assert remains.activated is False
    assert remains.state.active is True

    cleared = evaluate_threshold(reading(28), 30, 2, remains.state)
    assert cleared.cleared is True
    assert cleared.state.active is False


def test_below_threshold_mirrors_hysteresis():
    first = evaluate_threshold(reading(4), 5, 1, direction="below")
    assert first.activated is True
    remains = evaluate_threshold(reading(5.5), 5, 1, first.state, direction="below")
    assert remains.state.active is True
    cleared = evaluate_threshold(reading(6), 5, 1, remains.state, direction="below")
    assert cleared.cleared is True


def test_invalid_reading_does_not_clear_or_activate():
    state = ThresholdState(True)
    result = evaluate_threshold(reading(0, Quality.STALE), 30, 2, state)
    assert result.state is state
    assert result.alert is None
    assert not result.cleared


@pytest.mark.parametrize("threshold,hysteresis", [(float("nan"), 1), (1, -1), (1, float("inf"))])
def test_rejects_invalid_threshold_parameters(threshold, hysteresis):
    with pytest.raises(ValueError):
        evaluate_threshold(reading(10), threshold, hysteresis)
