"""Versioned Isolation Forest models; only registered local artifacts can load."""
import hashlib
import io
import json
import re
import threading
import uuid

import joblib
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.features import FEATURE_NAMES, feature_frame, utc_iso


class ModelManager:
    def __init__(self, repository, model_dir):
        self.repository = repository
        self.model_dir = model_dir.resolve()
        self.model_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._training_lock = threading.Lock()
        self._pipeline = None
        self._metadata = None
        self.load_error = None
        try:
            self.load_latest()
        except Exception:
            self.load_error = "Saved model could not be verified or loaded. Train a new model."

    @property
    def metadata(self):
        with self._lock:
            return dict(self._metadata) if self._metadata else None

    def load_latest(self):
        metadata = self.repository.latest_model()
        if not metadata:
            return
        version = metadata["model_version"]
        if not re.fullmatch(r"[0-9a-f]{32}", version):
            raise ValueError("Invalid model version.")
        expected = self.model_dir / f"{version}.joblib"
        # No user-supplied paths, symlinks outside the model directory, or uploads.
        if expected.resolve().parent != self.model_dir or metadata["artifact_path"] != expected.name:
            raise ValueError("Model artifact must be a registered file in the local model directory.")
        payload = expected.read_bytes()
        if hashlib.sha256(payload).hexdigest() != metadata["artifact_sha256"]:
            raise ValueError("Model integrity check failed.")
        if json.loads(metadata["feature_names_json"]) != FEATURE_NAMES:
            raise ValueError("Model feature schema is incompatible.")
        # Deserialize the same bytes that were verified, avoiding a file replacement race.
        pipeline = joblib.load(io.BytesIO(payload))
        if not isinstance(pipeline, Pipeline) or list(pipeline.named_steps) != ["imputer", "scaler", "detector"]:
            raise ValueError("Unexpected model pipeline.")
        with self._lock:
            self._pipeline, self._metadata = pipeline, metadata

    def train(self, rows, settings):
        if not self._training_lock.acquire(blocking=False):
            raise ValueError("Training is already in progress.")
        try:
            frame = feature_frame(rows)
            frame = frame.dropna(subset=["memory_rss_mb", "thread_count", "process_age_seconds"])
            if len(frame) < settings.min_training_samples:
                raise ValueError(
                    f"Need at least {settings.min_training_samples:,} valid samples; "
                    f"found {len(frame):,}. Collect more observations first."
                )
            pipeline = Pipeline([
                ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
                ("scaler", StandardScaler()),
                ("detector", IsolationForest(
                    n_estimators=150, contamination=settings.contamination, random_state=42, n_jobs=1,
                )),
            ])
            pipeline.fit(frame)
            version = uuid.uuid4().hex
            target = self.model_dir / f"{version}.joblib"
            temporary = self.model_dir / f".{version}.tmp"
            try:
                joblib.dump(pipeline, temporary)
                temporary.replace(target)
                metadata = {
                    "model_version": version,
                    "trained_at_utc": utc_iso(),
                    "training_rows": len(frame),
                    "feature_names_json": json.dumps(FEATURE_NAMES),
                    "contamination": settings.contamination,
                    "artifact_path": target.name,
                    "artifact_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                }
                self.repository.register_model(metadata)
            except Exception:
                temporary.unlink(missing_ok=True)
                target.unlink(missing_ok=True)
                raise
            with self._lock:
                self._pipeline, self._metadata = pipeline, metadata
                self.load_error = None
            return metadata
        finally:
            self._training_lock.release()

    def predict(self, rows):
        rows = [dict(row) for row in rows]
        if not rows:
            return rows
        with self._lock:
            pipeline, metadata = self._pipeline, self._metadata
        if pipeline is None:
            for row in rows:
                row.update(anomaly_score=None, anomaly_label=None, model_version=None)
            return rows
        frame = feature_frame(rows)
        labels = pipeline.predict(frame)
        scores = pipeline.decision_function(frame)
        for row, label, score in zip(rows, labels, scores):
            row.update(anomaly_score=float(score), anomaly_label=int(label), model_version=metadata["model_version"])
        return rows
