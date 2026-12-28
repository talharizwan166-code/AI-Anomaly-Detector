from contextlib import nullcontext
from types import SimpleNamespace

import psutil
import pytest

from src.collector import ProcessCollector


class FakeProcess:
    pid = 123
    created = 1000
    cpu = 10
    read = 1000
    write = 2000
    io_error = None
    required_error = None

    def oneshot(self):
        return nullcontext()

    def create_time(self):
        return self.created

    def name(self):
        if self.required_error:
            raise self.required_error(self.pid)
        return "safe-worker"

    def memory_info(self):
        return SimpleNamespace(rss=1024 ** 2)

    def num_threads(self):
        return 4

    def cpu_times(self):
        return SimpleNamespace(user=self.cpu, system=0)

    def io_counters(self):
        if self.io_error:
            raise self.io_error()
        return SimpleNamespace(read_bytes=self.read, write_bytes=self.write)


def test_first_sample_rates_and_pid_reuse():
    process = FakeProcess()
    ticks = iter([1, 6, 11, 16])
    collector = ProcessCollector(lambda: [process], lambda: next(ticks))
    first = collector.collect()[0]
    assert first["cpu_percent"] is None
    assert first["disk_read_bps"] is None
    process.cpu, process.read, process.write = 12, 1500, 2250
    second = collector.collect()[0]
    assert second["cpu_percent"] == 40
    assert second["disk_read_bps"] == 100
    assert second["disk_write_bps"] == 50
    process.created = 2000
    reused = collector.collect()[0]
    assert reused["cpu_percent"] is None and reused["disk_read_bps"] is None
    process.read = 10
    assert collector.collect()[0]["disk_read_bps"] is None


@pytest.mark.parametrize("error", [psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess])
def test_inaccessible_and_disappearing_processes(error):
    good, bad = FakeProcess(), FakeProcess()
    bad.required_error = error
    collector = ProcessCollector(lambda: [bad, good])
    assert len(collector.collect()) == 1
    assert collector.skipped == 1


@pytest.mark.parametrize("error", [AttributeError, NotImplementedError, OSError])
def test_missing_io_stays_missing(error):
    process = FakeProcess()
    process.io_error = error
    collector = ProcessCollector(lambda: [process])
    collector.collect()
    row = collector.collect()[0]
    assert row["disk_read_bps"] is None and row["disk_write_bps"] is None


def test_exited_process_cache_is_removed():
    processes = [FakeProcess()]
    collector = ProcessCollector(lambda: processes)
    collector.collect()
    processes.clear()
    assert collector.collect() == []
    assert collector._previous == {}


def test_real_read_only_collection():
    import os
    collector = ProcessCollector()
    rows = collector.collect()
    assert any(row["pid"] == os.getpid() for row in rows)
    assert all(row["disk_read_bps"] is None for row in rows)
    assert all("cmdline" not in row and "environ" not in row for row in rows)
