"""Reproducible synthetic features, with explicitly labeled held-out anomalies."""
import argparse
from datetime import datetime, timedelta, timezone
import json

import numpy as np
from sklearn.metrics import precision_recall_fscore_support

from src.features import utc_iso, utc_now


def generate_demo(count=600, seed=42, anomaly_fraction=0.0, start=None):
    if count < 1 or not 0 <= anomaly_fraction <= 1:
        raise ValueError("Count must be positive; anomaly fraction must be between 0 and 1.")
    rng = np.random.default_rng(seed)
    # Fixed default makes standalone generation reproducible, including timestamps.
    start = start or datetime(2025, 1, 1, tzinfo=timezone.utc)
    anomaly_count = int(count * anomaly_fraction)
    anomalous_indices = set(rng.choice(count, anomaly_count, replace=False).tolist())
    rows, labels = [], []
    for index in range(count):
        anomalous = index in anomalous_indices
        rows.append({
            "collected_at_utc": utc_iso(start + timedelta(seconds=(index // 20) * 5)),
            "pid": 10_000 + index % 20,
            "process_name": f"demo-worker-{index % 20:02d}",
            "cpu_percent": float(rng.uniform(180, 390) if anomalous else rng.uniform(0.1, 12)),
            "memory_rss_mb": float(rng.uniform(1800, 4800) if anomalous else rng.uniform(30, 220)),
            "thread_count": int(rng.integers(100, 250) if anomalous else rng.integers(2, 15)),
            "process_age_seconds": float(rng.uniform(60, 3600)),
            "disk_read_bps": float(rng.uniform(50e6, 200e6) if anomalous else rng.uniform(0, 300_000)),
            "disk_write_bps": float(rng.uniform(30e6, 120e6) if anomalous else rng.uniform(0, 100_000)),
        })
        labels.append(-1 if anomalous else 1)
    return rows, labels


class DemoCollector:
    def __init__(self):
        self.batch = 0
        self.skipped = 0

    def collect(self):
        self.batch += 1
        rows, _ = generate_demo(
            20, seed=1000 + self.batch, anomaly_fraction=0.15, start=utc_now(),
        )
        return rows


def evaluate_synthetic(model):
    rows, truth = generate_demo(400, seed=2026, anomaly_fraction=0.15)
    predictions = model.predict(rows)
    if any(row["anomaly_label"] is None for row in predictions):
        raise ValueError("Train a model before evaluation.")
    precision, recall, f1, _ = precision_recall_fscore_support(
        truth, [row["anomaly_label"] for row in predictions],
        average="binary", pos_label=-1, zero_division=0,
    )
    return {
        "dataset": "Synthetic held-out observations; not real-world accuracy",
        "rows": len(rows), "injected_anomalies": truth.count(-1),
        "predicted_anomalies": sum(row["anomaly_label"] == -1 for row in predictions),
        "precision": float(precision), "recall": float(recall), "f1": float(f1),
    }


def main():
    from src.config import Paths, Settings, default_root
    from src.database import Repository
    from src.model import ModelManager
    parser = argparse.ArgumentParser(description="Seed and train the isolated synthetic demo.")
    parser.add_argument("--evaluate", action="store_true", help="Evaluate held-out synthetic labels")
    args = parser.parse_args()
    paths = Paths(default_root(), "demo")
    repository = Repository(paths.database)
    rows, _ = generate_demo(start=utc_now() - timedelta(minutes=5))
    repository.insert_samples(rows)
    model = ModelManager(repository, paths.models)
    metadata = model.train(rows, Settings())
    subsequent, _ = generate_demo(100, seed=99, anomaly_fraction=0.2, start=utc_now() - timedelta(seconds=25))
    repository.insert_samples(model.predict(subsequent))
    print(json.dumps(metadata, indent=2))
    if args.evaluate:
        print(json.dumps(evaluate_synthetic(model), indent=2))


if __name__ == "__main__":
    main()
