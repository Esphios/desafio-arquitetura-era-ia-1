import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import stack  # noqa: E402


@pytest.fixture(autouse=True)
def provider_reset():
    stack.reset()
    yield
    stack.reset()
