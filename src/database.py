"""SQLite repository: short connections, WAL, parameterized SQL and batch writes."""
from contextlib import contextmanager
from datetime import timedelta
import json
import logging
from pathlib import Path
import sqlite3

from src.config import Settings
from src.features import FEATURE_NAMES, utc_iso, utc_now, validate_sample

LOGGER = logging.getLogger(__name__)
SAMPLE_COLUMNS = [
    "collected_at_utc", "pid", "process_name", *FEATURE_NAMES,
    "anomaly_score", "anomaly_label", "model_version",
]


class Repository:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS process_samples (
                    id INTEGER PRIMARY KEY,
                    collected_at_utc TEXT NOT NULL,
                    pid INTEGER NOT NULL,
                    process_name TEXT NOT NULL,
                    cpu_percent REAL,
                    memory_rss_mb REAL NOT NULL,
                    thread_count INTEGER NOT NULL,
                    process_age_seconds REAL NOT NULL,
                    disk_read_bps REAL,
                    disk_write_bps REAL,
                    anomaly_score REAL,
                    anomaly_label INTEGER CHECK(anomaly_label IN (-1, 1)),
                    model_version TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_samples_time ON process_samples(collected_at_utc);
                CREATE INDEX IF NOT EXISTS idx_samples_pid_time ON process_samples(pid, collected_at_utc);
                CREATE TABLE IF NOT EXISTS models (
                    model_version TEXT PRIMARY KEY,
                    trained_at_utc TEXT NOT NULL,
                    training_rows INTEGER NOT NULL,
                    feature_names_json TEXT NOT NULL,
                    contamination REAL NOT NULL,
                    artifact_path TEXT NOT NULL,
                    artifact_sha256 TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def insert_samples(self, rows):
        rows = list(rows)
        if any(not validate_sample(row) for row in rows):
            raise ValueError("Batch contains invalid process observations.")
        with self.connect() as connection:
            connection.executemany(
                f"INSERT INTO process_samples ({','.join(SAMPLE_COLUMNS)}) "
                f"VALUES ({','.join('?' for _ in SAMPLE_COLUMNS)})",
                [tuple(row.get(column) for column in SAMPLE_COLUMNS) for row in rows],
            )
        return len(rows)

    def count_samples(self):
        with self.connect() as connection:
            return connection.execute("SELECT COUNT(*) FROM process_samples").fetchone()[0]

    def samples(self, since=None, pid=None, anomalies_only=False, name=None, limit=20_000):
        clauses, params = [], []
        if since is not None:
            clauses.append("collected_at_utc >= ?")
            params.append(since)
        if pid is not None:
            clauses.append("pid = ?")
            params.append(int(pid))
        if anomalies_only:
            clauses.append("anomaly_label = -1")
        if name:
            clauses.append("instr(lower(process_name), lower(?)) > 0")
            params.append(name)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.connect() as connection:
            return [dict(row) for row in connection.execute(
                "SELECT * FROM process_samples" + where + " ORDER BY collected_at_utc DESC, id DESC LIMIT ?",
                [*params, int(limit)],
            )]

    def latest_batch(self, since=None):
        since = since or utc_iso(utc_now() - timedelta(hours=24))
        with self.connect() as connection:
            return [dict(row) for row in connection.execute("""
                SELECT * FROM process_samples
                WHERE collected_at_utc = (SELECT MAX(collected_at_utc) FROM process_samples)
                AND collected_at_utc >= ? ORDER BY cpu_percent DESC
            """, (since,))]

    def history_summary(self, since):
        """Aggregate all rows in SQLite, irrespective of UI table limits."""
        with self.connect() as connection:
            stats = dict(connection.execute("""
                SELECT COUNT(*) AS observations,
                    COUNT(anomaly_label) AS scored,
                    COALESCE(SUM(anomaly_label = -1), 0) AS anomalies
                FROM process_samples WHERE collected_at_utc >= ?
            """, (since,)).fetchone())
            # Aggregate totals per sampling timestamp first, then average by minute.
            chart = [dict(row) for row in connection.execute("""
                SELECT substr(collected_at_utc, 1, 16) || ':00+00:00' AS timestamp,
                    AVG(cpu_total) AS cpu_percent, AVG(memory_total) AS memory_rss_mb
                FROM (
                    SELECT collected_at_utc, SUM(cpu_percent) AS cpu_total,
                        SUM(memory_rss_mb) AS memory_total
                    FROM process_samples WHERE collected_at_utc >= ?
                    GROUP BY collected_at_utc
                ) GROUP BY substr(collected_at_utc, 1, 16) ORDER BY timestamp
            """, (since,))]
        return stats, chart

    def prune(self, retention_days):
        cutoff = utc_iso(utc_now() - timedelta(days=retention_days))
        with self.connect() as connection:
            cursor = connection.execute("DELETE FROM process_samples WHERE collected_at_utc < ?", (cutoff,))
            return cursor.rowcount

    def load_settings(self):
        with self.connect() as connection:
            stored = {row["key"]: row["value"] for row in connection.execute("SELECT * FROM settings")}
        values = Settings().as_dict()
        for key, default in values.items():
            if key in stored:
                try:
                    candidate = json.loads(stored[key])
                    Settings(**{**values, key: candidate})
                    values[key] = candidate
                except (TypeError, ValueError, OverflowError):
                    LOGGER.warning("Ignoring invalid setting: %s", key)
        return Settings(**values)

    def save_settings(self, settings):
        settings = Settings(**settings.as_dict())
        with self.connect() as connection:
            connection.executemany(
                "INSERT INTO settings(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [(key, json.dumps(value)) for key, value in settings.as_dict().items()],
            )

    def register_model(self, metadata):
        columns = (
            "model_version", "trained_at_utc", "training_rows", "feature_names_json",
            "contamination", "artifact_path", "artifact_sha256",
        )
        with self.connect() as connection:
            connection.execute(
                f"INSERT INTO models({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                [metadata[key] for key in columns],
            )

    def latest_model(self):
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM models ORDER BY trained_at_utc DESC LIMIT 1").fetchone()
            return dict(row) if row else None
