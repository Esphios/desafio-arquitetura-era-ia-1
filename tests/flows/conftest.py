import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app"))

import stack  # noqa: E402


@pytest.fixture
def clean_provider():
    stack.reset()
    yield
    stack.reset()
