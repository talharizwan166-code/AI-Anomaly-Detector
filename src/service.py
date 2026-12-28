"""Background sampling and training without Streamlit calls from worker threads."""
import atexit
from datetime import timedelta
import logging
import os
import threading

from src.collector import ProcessCollector
from src.config import Paths
from src.database import Repository
from src.demo_data import DemoCollector, generate_demo
from src.features import utc_now
from src.model import ModelManager

LOGGER = logging.getLogger(__name__)


class CollectorLock:
    """OS advisory lock shared by app instances, released by the OS after a crash."""
    def __init__(self, path):
        self.path = path
        self.handle = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+b")
        handle.seek(0, 2)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self.handle = handle
        return True

    def release(self):
        if self.handle is None:
            return
        handle, self.handle = self.handle, None
        try:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


class MonitoringService:
    def __init__(self, root, mode="live", collector=None):
        self.paths = Paths(root, mode)
        self.repository = Repository(self.paths.database)
        self.settings = self.repository.load_settings()
        self.model = ModelManager(self.repository, self.paths.models)
        self._collector = collector or (DemoCollector() if mode == "demo" else ProcessCollector())
        self._collector_lock = CollectorLock(self.paths.collector_lock)
        self._guard = threading.RLock()
        self._sample_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._training_thread = None
        self.last_error = None
        self.training_error = None
        self.last_sample_at = None
        self.last_batch_size = 0
        self.last_skipped = 0
        self.repository.prune(self.settings.retention_days)
        atexit.register(self.stop)

    @property
    def running(self):
        with self._guard:
            return self._thread is not None and self._thread.is_alive()

    @property
    def training(self):
        with self._guard:
            return self._training_thread is not None and self._training_thread.is_alive()

    def start(self):
        with self._guard:
            if self.running:
                return False
            if not self._collector_lock.acquire():
                self.last_error = "Another app instance is already collecting in this mode."
                return False
            self._stop.clear()
            self.last_error = None
            self._thread = threading.Thread(target=self._run, name=f"collector-{self.paths.mode}", daemon=True)
            try:
                self._thread.start()
            except Exception:
                self._collector_lock.release()
                raise
            return True

    def stop(self, timeout=10):
        with self._guard:
            self._stop.set()
            thread = self._thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=timeout)
        return not self.running

    def _run(self):
        try:
            while not self._stop.is_set():
                try:
                    self.sample_once()
                except Exception as error:
                    # Log type only: process names/paths and other local details stay out of logs.
                    LOGGER.error("Sampling failed (%s)", type(error).__name__)
                    self.last_error = "Sampling failed. Check available disk space and database access; retrying."
                if self._stop.wait(self.settings.sample_interval):
                    break
        finally:
            self._collector_lock.release()

    def sample_once(self):
        with self._sample_lock:
            rows = self._collector.collect()
            # A model trained by another app instance becomes visible on the next batch.
            latest = self.repository.latest_model()
            current = self.model.metadata
            if latest and (not current or latest["model_version"] != current["model_version"]):
                try:
                    self.model.load_latest()
                except Exception:
                    self.model.load_error = "A saved model could not be loaded; retaining the current model."
            scored = self.model.predict(rows)
            self.repository.insert_samples(scored)
            self.repository.prune(self.settings.retention_days)
            self.last_sample_at = utc_now()
            self.last_batch_size = len(rows)
            self.last_skipped = self._collector.skipped
            self.last_error = None
            return scored

    def update_settings(self, settings):
        self.repository.save_settings(settings)
        with self._guard:
            self.settings = settings
        self.repository.prune(settings.retention_days)

    def seed_demo(self):
        if self.paths.mode != "demo":
            raise ValueError("Synthetic data is only available in demo mode.")
        rows, _ = generate_demo(start=utc_now() - timedelta(minutes=5))
        self.repository.insert_samples(rows)
        return len(rows)

    def start_training(self):
        with self._guard:
            if self.training:
                return False
            self.training_error = None
            self._training_thread = threading.Thread(target=self._train, name="model-training", daemon=True)
            self._training_thread.start()
            return True

    def _train(self):
        try:
            settings = self.settings
            self.repository.prune(settings.retention_days)
            rows = self.repository.samples(limit=max(50_000, settings.min_training_samples))
            self.model.train(rows, settings)
        except ValueError as error:
            self.training_error = str(error)
        except Exception as error:
            LOGGER.error("Training failed (%s)", type(error).__name__)
            self.training_error = "Training failed. Check disk access and installed dependency versions."
