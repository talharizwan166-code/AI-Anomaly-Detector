from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor

import pytest

from src.config import Settings
from src.features import utc_iso, utc_now


def test_roundtrip_nulls_and_parameterized_filters(repository, baseline):
    row = {**baseline[0], "process_name": "worker'; DROP TABLE models; --", "disk_read_bps": None}
    repository.insert_samples([row])
    stored = repository.samples(name="'; DROP")[0]
    assert stored["disk_read_bps"] is None
    assert stored["anomaly_label"] is None
    assert repository.latest_model() is None
    assert repository.samples(name="nonexistent") == []
    assert repository.samples(anomalies_only=True) == []


def test_reject_invalid_batch_atomically(repository, baseline):
    with pytest.raises(ValueError):
        repository.insert_samples([baseline[0], {**baseline[1], "memory_rss_mb": -1}])
    assert repository.count_samples() == 0


def test_settings_persistence_and_corruption_fallback(repository):
    expected = Settings(sample_interval=2, contamination=0.1, retention_days=2, min_training_samples=300)
    repository.save_settings(expected)
    assert repository.load_settings() == expected
    with repository.connect() as connection:
        connection.execute("UPDATE settings SET value = ? WHERE key = ?", ("NaN", "sample_interval"))
        connection.execute("UPDATE settings SET value = ? WHERE key = ?", ('"bad"', "contamination"))
    actual = repository.load_settings()
    assert actual.sample_interval == 5
    assert actual.contamination == 0.05
    assert actual.retention_days == 2


def test_retention_latest_and_24h_summary(repository, baseline):
    current = utc_iso()
    rows = [
        {**baseline[0], "collected_at_utc": utc_iso(utc_now() - timedelta(days=8))},
        {**baseline[1], "collected_at_utc": utc_iso(utc_now() - timedelta(days=2))},
        {**baseline[2], "collected_at_utc": current, "anomaly_label": -1, "anomaly_score": -0.1},
        {**baseline[3], "collected_at_utc": current, "anomaly_label": 1, "anomaly_score": 0.1},
    ]
    repository.insert_samples(rows)
    assert repository.prune(7) == 1
    assert len(repository.latest_batch()) == 2
    stats, chart = repository.history_summary(utc_iso(utc_now() - timedelta(hours=24)))
    assert stats == {"observations": 2, "scored": 2, "anomalies": 1}
    assert len(chart) == 1
    assert chart[0]["cpu_percent"] == pytest.approx(rows[2]["cpu_percent"] + rows[3]["cpu_percent"])


def test_concurrent_batch_writes(repository, baseline):
    with ThreadPoolExecutor(max_workers=3) as executor:
        results = list(executor.map(repository.insert_samples, [baseline[:20]] * 3))
    assert results == [20, 20, 20]
    assert repository.count_samples() == 60
