from datetime import datetime, timedelta, timezone

import pytest

from notoryx_environment.retry import RetryPolicy

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def test_retry_delay_grows_exponentially_and_is_capped():
    policy = RetryPolicy(initial_delay_seconds=5, multiplier=2, max_delay_seconds=20)
    assert [policy.delay_seconds(n) for n in range(1, 6)] == [5, 10, 20, 20, 20]


def test_retry_policy_handles_unit_multiplier_and_large_attempts():
    assert RetryPolicy(3, 1, 10).delay_seconds(1000) == 3
    assert RetryPolicy(2, 3, 10).delay_seconds(10000) == 10


def test_retry_policy_calculates_timezone_aware_retry_time():
    policy = RetryPolicy(initial_delay_seconds=5, multiplier=2, max_delay_seconds=60)
    assert policy.next_attempt_at(3, now=NOW) == NOW + timedelta(seconds=20)
    with pytest.raises(ValueError, match="timezone"):
        policy.next_attempt_at(1, now=datetime(2026, 12, 6, 12))


def test_retry_policy_rejects_invalid_configuration_and_attempts():
    with pytest.raises(ValueError, match="positive"):
        RetryPolicy(initial_delay_seconds=0)
    with pytest.raises(ValueError, match="multiplier"):
        RetryPolicy(multiplier=0.5)
    with pytest.raises(ValueError, match="max_delay_seconds"):
        RetryPolicy(initial_delay_seconds=10, max_delay_seconds=5)
    with pytest.raises(ValueError, match="attempt"):
        RetryPolicy().delay_seconds(0)
