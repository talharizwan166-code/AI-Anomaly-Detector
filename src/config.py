"""Validated configuration. No host details or secrets are persisted."""
from dataclasses import asdict, dataclass
import math
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    sample_interval: float = 5.0
    contamination: float = 0.05
    min_training_samples: int = 200
    retention_days: int = 7

    def __post_init__(self):
        if not math.isfinite(self.sample_interval) or not 1 <= self.sample_interval <= 60:
            raise ValueError("Sampling interval must be between 1 and 60 seconds.")
        if not math.isfinite(self.contamination) or not 0.001 <= self.contamination <= 0.5:
            raise ValueError("Contamination must be between 0.001 and 0.5.")
        if type(self.min_training_samples) is not int or not 20 <= self.min_training_samples <= 100_000:
            raise ValueError("Minimum training samples must be an integer from 20 to 100,000.")
        if type(self.retention_days) is not int or not 1 <= self.retention_days <= 30:
            raise ValueError("Retention must be an integer from 1 to 30 days.")

    def as_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class Paths:
    root: Path
    mode: str = "live"

    def __post_init__(self):
        if self.mode not in {"live", "demo"}:
            raise ValueError("Mode must be live or demo.")

    @property
    def database(self):
        return self.root / "data" / f"{self.mode}.sqlite3"

    @property
    def models(self):
        return self.root / "models" / self.mode

    @property
    def collector_lock(self):
        return self.root / "data" / f"{self.mode}.collector.lock"


def default_root():
    # Used by tests or by operators who want a different private data directory.
    return Path(os.environ.get("ANOMALY_DATA_ROOT", PROJECT_ROOT)).resolve()
