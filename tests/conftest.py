from datetime import datetime

import pytest

from rent_coordinator.store import Store


@pytest.fixture
def store():
    return Store(clock=lambda: datetime(2026, 11, 30, 9, 0))
