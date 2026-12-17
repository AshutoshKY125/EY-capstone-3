from types import SimpleNamespace

import pytest

from app.main import flag_value

POTASSIUM = SimpleNamespace(low=3.5, high=5.1, critical_low=2.8, critical_high=6.2)
NO_CRITICAL = SimpleNamespace(low=0.4, high=4.0, critical_low=None, critical_high=None)


@pytest.mark.parametrize("value,flag", [
    (3.5, "normal"), (5.1, "normal"), (3.4, "low"), (5.2, "high"), (2.8, "critical_low"),
    (2.81, "low"), (6.2, "critical_high"), (6.19, "high")])
def test_reference_and_critical_limits(value, flag):
    assert flag_value(POTASSIUM, value) == flag


def test_test_without_critical_limits_never_raises_an_alert():
    assert flag_value(NO_CRITICAL, 900) == "high"
