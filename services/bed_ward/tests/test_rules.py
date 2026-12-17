from datetime import datetime, timedelta

import pytest

from app.main import stay_days


@pytest.mark.parametrize("hours,days", [(0, 1), (3, 1), (24, 1), (25, 2), (72, 3)])
def test_every_started_day_is_charged(hours, days):
    start = datetime(2026, 12, 1)
    assert stay_days(start, start + timedelta(hours=hours)) == days
