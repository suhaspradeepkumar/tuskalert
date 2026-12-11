from datetime import datetime

import pytest

from tuskalert.config import Settings
from tuskalert.rules import decide, is_night

S = Settings()
DAY = datetime(2025, 3, 1, 14, 0)
NIGHT = datetime(2025, 3, 1, 2, 14)


def det(cat, conf):
    return {"category": cat, "conf": conf, "bbox": [0.1, 0.1, 0.2, 0.2]}


def test_animal_alerts_day_or_night():
    assert decide([det("1", 0.9)], DAY, S).kind == "animal"
    assert decide([det("1", 0.9)], NIGHT, S).alert


def test_low_confidence_animal_is_ignored():
    d = decide([det("1", 0.3)], NIGHT, S)
    assert not d.alert and d.reason == "nothing above threshold"


def test_person_at_night_alerts():
    assert decide([det("2", 0.8)], NIGHT, S).kind == "person_night"


def test_person_in_daytime_is_logged_only():
    d = decide([det("2", 0.8)], DAY, S)
    assert not d.alert and "daytime" in d.reason


def test_vehicle_never_alerts():
    assert not decide([det("3", 0.99)], NIGHT, S).alert


def test_animal_wins_over_person():
    assert decide([det("2", 0.9), det("1", 0.7)], NIGHT, S).kind == "animal"


@pytest.mark.parametrize("hour,expected", [(19, True), (23, True), (0, True), (5, True), (6, False), (12, False)])
def test_night_window_wraps_midnight(hour, expected):
    assert is_night(hour, 19, 6) is expected
