"""Test đổi raw đất sang % và 7 cảnh báo nhà kính (greenhouse/soil_alarms.py)."""
import pytest

from greenhouse.soil_alarms import (
    DRY_SOIL,
    HIGH_HUM,
    HIGH_TEMP,
    IRRIGATION_FAULT,
    LOW_HUM,
    LOW_TEMP,
    SEVERITY,
    SOIL_OFFLINE,
    evaluate_alarms,
    soil_pct,
)


@pytest.mark.parametrize(
    "raw, dry, wet, expected",
    [
        (3000, 3000, 1000, 0.0),
        (1000, 3000, 1000, 100.0),
        (2000, 3000, 1000, 50.0),
        (500, 3000, 1000, 100.0),    # ướt hơn lúc hiệu chuẩn: kẹp 100
        (3500, 3000, 1000, 0.0),
        (2000, 1000, 3000, 50.0),    # cảm biến chiều ngược
        (2000, 2000, 2000, None),    # chưa hiệu chuẩn
    ],
)
def test_soil_pct(raw, dry, wet, expected):
    assert soil_pct(raw, dry, wet) == expected


def ev(temp=25.0, hum=60.0, soil=50.0, online=True, fault=False, active=frozenset()):
    return evaluate_alarms(temp, hum, soil, online, fault, active)


def test_no_alarm_in_normal_range():
    assert ev() == frozenset()


def test_raise_and_clear_with_hysteresis():
    a = ev(temp=38.5)
    assert HIGH_TEMP in a
    assert HIGH_TEMP in ev(temp=37.0, active=a)        # chưa xuống dưới 36
    assert HIGH_TEMP not in ev(temp=35.9, active=a)
    assert HIGH_TEMP not in ev(temp=37.0)              # chưa từng bật


@pytest.mark.parametrize(
    "kwargs, name",
    [
        ({"temp": 11.9}, LOW_TEMP),
        ({"hum": 95.5}, HIGH_HUM),
        ({"hum": 39}, LOW_HUM),
        ({"soil": 19}, DRY_SOIL),
        ({"fault": True}, IRRIGATION_FAULT),
        ({"online": False}, SOIL_OFFLINE),
    ],
)
def test_each_alarm_raises(kwargs, name):
    assert name in ev(**kwargs)


def test_missing_values_keep_previous_state():
    active = frozenset({HIGH_TEMP, DRY_SOIL})
    out = ev(temp=None, soil=10, online=False, active=active)
    assert HIGH_TEMP in out and DRY_SOIL in out and SOIL_OFFLINE in out
    assert DRY_SOIL not in ev(soil=None, online=False)


def test_severity_covers_all_seven():
    assert len(SEVERITY) == 7
    assert SEVERITY[SOIL_OFFLINE] == "WARNING"
