import pytest

from app.main import crosses_reorder_level


@pytest.mark.parametrize("before,after,expected", [
    (25, 21, False), (25, 20, True), (21, 5, True), (20, 10, False), (10, 0, False)])
def test_low_stock_is_raised_once(before, after, expected):
    assert crosses_reorder_level(before, after, 20) is expected
