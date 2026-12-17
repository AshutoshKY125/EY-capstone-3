import re

import pytest

from app.main import TEMPLATES, app, when
from common.errors import AppError


def test_templates_do_not_reveal_health_details():
    fields = {f for t in TEMPLATES.values() for f in re.findall(r"{(\w+)}", t)}
    assert not fields & {"test", "value", "diagnosis", "name"}


def test_times_are_shown_in_hospital_time():
    assert when("2026-12-18T05:00:00+00:00") == "18 Dec 2026, 10:30 AM"


def test_missing_template_value_is_refused():
    from app.main import schedule
    with pytest.raises(AppError):
        schedule(None, "key", "invoice_ready", "P-1", {})


def test_service_starts():
    assert app.title == "notification-service"
