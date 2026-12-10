from datetime import datetime, timezone

import pytest

from notoryx_environment.monitor import SensorPolicy
from notoryx_environment.site_profiles import SiteProfile
from notoryx_environment.site_profile_store import SiteProfileStore

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def test_profiles_persist_across_store_instances(tmp_path):
    path = tmp_path / "profiles.sqlite3"
    profile = SiteProfile("ridge", {"water-1": SensorPolicy(maximum=4)})
    SiteProfileStore(path).save(profile, updated_at=NOW)
    reopened = SiteProfileStore(path)
    assert reopened.get("ridge") == profile
    assert reopened.site_ids() == ("ridge",)


def test_save_replaces_existing_profile_atomically(tmp_path):
    store = SiteProfileStore(tmp_path / "profiles.sqlite3")
    store.save(SiteProfile("ridge", {"water-1": SensorPolicy(maximum=4)}), updated_at=NOW)
    replacement = SiteProfile("ridge", {"water-1": SensorPolicy(maximum=3)})
    store.save(replacement, updated_at=NOW)
    assert store.get("ridge") == replacement


def test_delete_reports_existing_profile(tmp_path):
    store = SiteProfileStore(tmp_path / "profiles.sqlite3")
    store.save(SiteProfile("ridge", {}), updated_at=NOW)
    assert store.delete("ridge") is True
    assert store.delete("ridge") is False
    assert store.get("ridge") is None


def test_store_validates_profile_and_timestamp(tmp_path):
    store = SiteProfileStore(tmp_path / "profiles.sqlite3")
    with pytest.raises(TypeError, match="SiteProfile"):
        store.save(object())
    with pytest.raises(ValueError, match="timezone"):
        store.save(SiteProfile("ridge", {}), updated_at=datetime(2026, 12, 6))
    with pytest.raises(ValueError, match="file-backed"):
        SiteProfileStore(":memory:")
