"""Safe psutil sampling. Never reads arguments, environments or file contents."""
import logging
import time

import psutil

from src.features import counter_rate, utc_iso, utc_now, validate_sample

LOGGER = logging.getLogger(__name__)
PROCESS_ERRORS = (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError)


class ProcessCollector:
    def __init__(self, process_iter=None, monotonic=None):
        self._process_iter = process_iter or psutil.process_iter
        self._monotonic = monotonic or time.monotonic
        self._previous = {}
        self.skipped = 0

    def collect(self):
        now = utc_now()
        timestamp = utc_iso(now)
        rows, next_previous = [], {}
        skipped = 0
        for process in self._process_iter():
            try:
                with process.oneshot():
                    created = process.create_time()
                    identity = (process.pid, created)
                    name = process.name()
                    memory = process.memory_info().rss / (1024 ** 2)
                    threads = process.num_threads()
                    try:
                        cpu_times = process.cpu_times()
                        cpu_total = cpu_times.user + cpu_times.system
                    except PROCESS_ERRORS + (AttributeError, NotImplementedError):
                        cpu_total = None
                    try:
                        counters = process.io_counters()
                        read, write = counters.read_bytes, counters.write_bytes
                    except PROCESS_ERRORS + (AttributeError, NotImplementedError):
                        read = write = None
                sampled = self._monotonic()
                previous = self._previous.get(identity)
                elapsed = sampled - previous[0] if previous else 0
                cpu = counter_rate(cpu_total, previous[1] if previous else None, elapsed)
                row = {
                    "collected_at_utc": timestamp,
                    "pid": process.pid,
                    "process_name": name,
                    "cpu_percent": cpu * 100 if cpu is not None else None,
                    "memory_rss_mb": memory,
                    "thread_count": threads,
                    "process_age_seconds": max(0.0, now.timestamp() - created),
                    "disk_read_bps": counter_rate(read, previous[2] if previous else None, elapsed),
                    "disk_write_bps": counter_rate(write, previous[3] if previous else None, elapsed),
                }
                if validate_sample(row):
                    rows.append(row)
                    next_previous[identity] = (sampled, cpu_total, read, write)
                else:
                    skipped += 1
            except PROCESS_ERRORS + (ValueError, AttributeError, NotImplementedError):
                skipped += 1
        # Forget exited/inaccessible identities rather than retaining an unbounded cache.
        self._previous = next_previous
        self.skipped = skipped
        LOGGER.debug("Collected %d observations; skipped %d processes", len(rows), skipped)
        return rows
