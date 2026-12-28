"""Feature contract and validation shared by collection, storage and ML."""
from datetime import datetime, timezone
import math

import numpy as np
import pandas as pd

FEATURE_NAMES = [
    "cpu_percent", "memory_rss_mb", "thread_count", "process_age_seconds",
    "disk_read_bps", "disk_write_bps",
]


def utc_now():
    return datetime.now(timezone.utc)


def utc_iso(value=None):
    value = value or utc_now()
    if value.tzinfo is None:
        raise ValueError("Timestamps must be timezone-aware.")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def counter_rate(current, previous, elapsed):
    """Missing first observation, invalid interval or reset stays missing."""
    if current is None or previous is None or elapsed <= 0:
        return None
    if not all(math.isfinite(v) and v >= 0 for v in (current, previous, elapsed)):
        return None
    delta = current - previous
    return delta / elapsed if delta >= 0 else None


def feature_frame(rows):
    frame = pd.DataFrame(rows).reindex(columns=FEATURE_NAMES)
    for name in FEATURE_NAMES:
        frame[name] = pd.to_numeric(frame[name], errors="coerce")
    return frame.replace([np.inf, -np.inf], np.nan).where(lambda values: values >= 0)


def validate_sample(row):
    """Reject invalid required data; keep unknown rates explicitly nullable."""
    try:
        timestamp = datetime.fromisoformat(row["collected_at_utc"])
        if timestamp.tzinfo is None or timestamp.utcoffset().total_seconds() != 0:
            return False
        if type(row["pid"]) is not int or row["pid"] < 0:
            return False
        if not isinstance(row["process_name"], str) or not row["process_name"]:
            return False
        for name in FEATURE_NAMES:
            value = row.get(name)
            if value is None and name in {"cpu_percent", "disk_read_bps", "disk_write_bps"}:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                return False
        return True
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return False
