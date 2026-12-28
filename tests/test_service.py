import time

from src.config import Settings
from src.service import CollectorLock, MonitoringService


def wait_until(predicate, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.05)
    raise AssertionError("Timed out waiting for worker")


def test_no_duplicate_collectors_and_clean_restart(tmp_path):
    first = MonitoringService(tmp_path, "demo")
    second = MonitoringService(tmp_path, "demo")
    try:
        assert first.start()
        assert not first.start()
        assert not second.start()
        wait_until(lambda: first.repository.count_samples() >= 20)
        assert first.stop()
        count = first.repository.count_samples()
        time.sleep(0.1)
        assert first.repository.count_samples() == count
        assert second.start()
        wait_until(lambda: second.repository.count_samples() > count)
    finally:
        first.stop()
        second.stop()


def test_end_to_end_demo_training_and_inference(tmp_path):
    service = MonitoringService(tmp_path, "demo")
    assert service.seed_demo() == 600
    assert service.model.metadata is None
    assert service.start_training()
    wait_until(lambda: not service.training)
    assert service.training_error is None
    assert service.model.metadata["training_rows"] == 600
    batch = service.sample_once()
    assert any(row["anomaly_label"] == -1 for row in batch)
    assert len(service.repository.latest_batch()) == 20
    assert service.repository.samples(anomalies_only=True)


def test_insufficient_training_message_and_settings(tmp_path):
    service = MonitoringService(tmp_path, "demo")
    service.start_training()
    wait_until(lambda: not service.training)
    assert "at least 200" in service.training_error
    expected = Settings(sample_interval=2, retention_days=3)
    service.update_settings(expected)
    assert MonitoringService(tmp_path, "demo").settings == expected


def test_sampling_retries_after_transient_failure(tmp_path):
    from src.demo_data import DemoCollector

    class IntermittentCollector(DemoCollector):
        calls = 0

        def collect(self):
            self.calls += 1
            if self.calls == 1:
                raise OSError("Temporary failure")
            return super().collect()

    collector = IntermittentCollector()
    service = MonitoringService(tmp_path, "demo", collector=collector)
    service.update_settings(Settings(sample_interval=1))
    try:
        service.start()
        # A committed batch is observable before the worker completes pruning
        # and publishes its healthy status; wait for that completed cycle.
        wait_until(lambda: service.repository.count_samples() > 0 and service.last_error is None)
        assert collector.calls >= 2
        assert service.running
        assert service.last_error is None
    finally:
        assert service.stop()


def test_cross_process_lock(tmp_path):
    import subprocess
    import sys
    lock_path = tmp_path / "collector.lock"
    lock = CollectorLock(lock_path)
    assert lock.acquire()
    try:
        code = (
            "from pathlib import Path; from src.service import CollectorLock; "
            "import sys; lock=CollectorLock(Path(sys.argv[1])); "
            "print(lock.acquire()); lock.release()"
        )
        result = subprocess.run([sys.executable, "-c", code, str(lock_path)], capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "False"
    finally:
        lock.release()


def test_live_collection_training_and_subsequent_predictions(tmp_path):
    service = MonitoringService(tmp_path, "live")
    # Retain the required default 200-row gate; repeat real snapshots on small hosts.
    for _ in range(200):
        batch = service.sample_once()
        assert batch
        assert all(row["anomaly_label"] is None for row in batch)
        if service.repository.count_samples() >= 200:
            break
        time.sleep(0.02)
    assert service.repository.count_samples() >= 200
    service.start_training()
    wait_until(lambda: not service.training)
    assert service.training_error is None
    scored = service.sample_once()
    assert all(row["anomaly_label"] in (-1, 1) for row in scored)
    assert all(row["anomaly_score"] is not None for row in scored)
    assert all(row["model_version"] == service.model.metadata["model_version"] for row in scored)
    assert all(row["disk_read_bps"] is None or row["disk_read_bps"] >= 0 for row in scored)
