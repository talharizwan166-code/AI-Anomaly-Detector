from datetime import timedelta

import pytest

from src.database import Repository
from src.demo_data import generate_demo
from src.features import utc_now


@pytest.fixture
def repository(tmp_path):
    return Repository(tmp_path / "data" / "test.sqlite3")


@pytest.fixture
def baseline():
    return generate_demo(600, start=utc_now() - timedelta(minutes=5))[0]
