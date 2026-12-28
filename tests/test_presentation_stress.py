import subprocess
import sys

import pytest

from src.presentation import csv_bytes, display_frame
from src.stress import run_stress


def test_csv_statuses_and_formula_injection(baseline):
    frame = display_frame([
        {**baseline[0], "process_name": "=HYPERLINK(\"bad\")", "anomaly_label": None},
        {**baseline[1], "anomaly_label": -1},
        {**baseline[2], "anomaly_label": 1},
    ])
    assert frame["status"].tolist() == ["Not trained", "Anomalous", "Normal"]
    assert "'=HYPERLINK" in csv_bytes(frame).decode("utf-8-sig")


@pytest.mark.parametrize("seconds,memory,cpu", [(61, 1, True), (0, 1, True), (1, 257, True), (1, 0, False)])
def test_stress_limits(seconds, memory, cpu):
    with pytest.raises(ValueError):
        run_stress(seconds, memory, cpu)


def test_stress_requires_explicit_opt_in():
    result = subprocess.run(
        [sys.executable, "-m", "src.stress", "--cpu"], capture_output=True, text=True, timeout=15,
    )
    assert result.returncode != 0
    assert "--confirm" in result.stderr


def test_small_bounded_stress_completes():
    result = subprocess.run(
        [sys.executable, "-m", "src.stress", "--confirm", "--cpu", "--memory-mb", "1", "--seconds", "1"],
        capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0
    assert "memory released" in result.stdout
