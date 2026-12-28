import math

import pytest

from src.config import Paths, Settings
from src.features import FEATURE_NAMES, counter_rate, feature_frame, validate_sample


@pytest.mark.parametrize("current,previous,elapsed,expected", [
    (100, None, 5, None), (None, 100, 5, None), (200, 100, 5, 20),
    (20, 100, 5, None), (100, 100, 5, 0), (200, 100, 0, None),
    (float("inf"), 100, 5, None), (200, 100, float("nan"), None),
])
def test_counter_rates(current, previous, elapsed, expected):
    assert counter_rate(current, previous, elapsed) == expected


def test_feature_schema_excludes_identity_and_cleans_invalid_values():
    frame = feature_frame([{"pid": 11, "process_name": "test", "cpu_percent": -1, "memory_rss_mb": math.inf}])
    assert list(frame.columns) == FEATURE_NAMES
    assert frame.isna().all().all()


def test_missing_optional_metrics_are_valid(baseline):
    sample = {**baseline[0], "cpu_percent": None, "disk_read_bps": None, "disk_write_bps": None}
    assert validate_sample(sample)
    assert not validate_sample({**sample, "memory_rss_mb": None})
    assert not validate_sample({**sample, "cpu_percent": -3})
    assert not validate_sample({**sample, "collected_at_utc": "2025-01-01T12:00:00"})


@pytest.mark.parametrize("changes", [
    {"sample_interval": 0}, {"sample_interval": math.nan}, {"sample_interval": math.inf},
    {"retention_days": 0}, {"retention_days": 1.5}, {"contamination": 0.51},
    {"min_training_samples": 0}, {"min_training_samples": True},
])
def test_invalid_settings_rejected(changes):
    with pytest.raises(ValueError):
        Settings(**changes)


def test_separate_mode_paths(tmp_path):
    assert Paths(tmp_path, "live").database != Paths(tmp_path, "demo").database
    assert Paths(tmp_path, "live").models != Paths(tmp_path, "demo").models
    with pytest.raises(ValueError):
        Paths(tmp_path, "../outside")
