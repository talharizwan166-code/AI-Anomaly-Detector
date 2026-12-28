import pytest

from src.config import Settings
from src.demo_data import evaluate_synthetic, generate_demo
from src.features import FEATURE_NAMES
from src.model import ModelManager


def test_untrained_and_minimum_validation(repository, tmp_path, baseline):
    manager = ModelManager(repository, tmp_path / "models")
    row = manager.predict(baseline[:1])[0]
    assert row["anomaly_label"] is None and row["anomaly_score"] is None
    with pytest.raises(ValueError, match="at least 200"):
        manager.train(baseline[:199], Settings())
    assert repository.latest_model() is None


def test_training_roundtrip_predictions_and_synthetic_evaluation(repository, tmp_path, baseline):
    manager = ModelManager(repository, tmp_path / "models")
    metadata = manager.train(baseline, Settings())
    assert metadata["training_rows"] == 600
    assert list(manager._pipeline.feature_names_in_) == FEATURE_NAMES
    test_rows, truth = generate_demo(100, seed=99, anomaly_fraction=0.2)
    predictions = manager.predict(test_rows)
    assert any(row["anomaly_label"] == -1 for row in predictions)
    assert all(row["model_version"] == metadata["model_version"] for row in predictions)
    assert all((row["anomaly_score"] < 0) == (row["anomaly_label"] == -1) for row in predictions)
    reloaded = ModelManager(repository, tmp_path / "models")
    assert reloaded.predict(test_rows) == predictions
    evaluation = evaluate_synthetic(reloaded)
    assert evaluation["injected_anomalies"] == 60
    assert evaluation["recall"] >= 0.9
    assert 0 <= evaluation["precision"] <= 1
    assert 0 <= evaluation["f1"] <= 1
    assert sum(label == -1 for label in truth) == 20


def test_all_missing_io_features_are_preserved(repository, tmp_path, baseline):
    for row in baseline:
        row["disk_read_bps"] = row["disk_write_bps"] = None
    manager = ModelManager(repository, tmp_path / "models")
    manager.train(baseline, Settings())
    assert manager._pipeline.named_steps["scaler"].n_features_in_ == 6
    predicted = manager.predict(baseline[:5])
    assert all(row["disk_read_bps"] is None for row in predicted)
    assert all(row["anomaly_label"] in (-1, 1) for row in predicted)


def test_artifact_tampering_fails_before_deserialization(repository, tmp_path, baseline, monkeypatch):
    manager = ModelManager(repository, tmp_path / "models")
    metadata = manager.train(baseline, Settings())
    artifact = tmp_path / "models" / metadata["artifact_path"]
    artifact.write_bytes(b"untrusted replacement")
    monkeypatch.setattr("src.model.joblib.load", lambda *_: pytest.fail("Must not deserialize"))
    with pytest.raises(ValueError, match="integrity"):
        manager.load_latest()


def test_path_traversal_rejected(repository, tmp_path, baseline, monkeypatch):
    manager = ModelManager(repository, tmp_path / "models")
    manager.train(baseline, Settings())
    with repository.connect() as connection:
        connection.execute("UPDATE models SET artifact_path = '../evil.joblib'")
    monkeypatch.setattr("src.model.joblib.load", lambda *_: pytest.fail("Must not deserialize"))
    with pytest.raises(ValueError, match="registered file"):
        manager.load_latest()


def test_deterministic_generator_and_training(repository, tmp_path):
    rows, labels = generate_demo()
    assert (rows, labels) == generate_demo()
    manager = ModelManager(repository, tmp_path / "models")
    manager.train(rows, Settings())
    scores = [row["anomaly_score"] for row in manager.predict(rows[:20])]
    manager.train(rows, Settings())
    assert scores == [row["anomaly_score"] for row in manager.predict(rows[:20])]
