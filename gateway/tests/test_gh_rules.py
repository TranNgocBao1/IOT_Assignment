"""Test luật khí hậu và tham số nhà kính (greenhouse/rules.py, params.py)."""
import pytest

from greenhouse.params import (
    ClimateParams,
    IrrigationParams,
    climate_from_attrs,
    irrigation_from_attrs,
)
from greenhouse.rules import Actuators, climate_zone, decide_climate

P = ClimateParams()
OFF = Actuators()


@pytest.mark.parametrize(
    "temp, hum, expected",
    [
        (17.9, 60, Actuators(roof=False, fan=False, heater=True)),   # lạnh
        (25.0, 60, Actuators()),                                     # bình thường
        (29.0, 60, Actuators(roof=True)),                            # ấm: chỉ mở cửa
        (33.0, 60, Actuators(roof=True, fan=True)),                  # nóng
        (25.0, 90, Actuators(roof=True, fan=True)),                  # ẩm cao
        (25.0, 45, Actuators()),                                     # khô: đóng hết
        (29.0, 45, Actuators()),                                     # khô thắng ấm
        (33.0, 45, Actuators(roof=True, fan=True)),                  # nóng thắng khô
        (17.0, 90, Actuators(heater=True)),                          # lạnh thắng ẩm cao
    ],
)
def test_zones_from_all_off(temp, hum, expected):
    assert decide_climate(temp, hum, OFF, P) == expected


def test_boundaries_are_strict():
    assert decide_climate(18.0, 60, OFF, P).heater is False
    assert decide_climate(28.0, 60, OFF, P).roof is False
    assert decide_climate(32.0, 60, OFF, P).fan is False
    assert decide_climate(25.0, 85, OFF, P).fan is False


def test_heater_hysteresis():
    on = Actuators(heater=True)
    assert decide_climate(19.0, 60, on, P).heater is True      # < 19.5 vẫn sưởi
    assert decide_climate(19.5, 60, on, P).heater is False
    assert decide_climate(19.0, 60, OFF, P).heater is False    # chưa bật thì không bật


def test_fan_hysteresis_hot_and_humid():
    fan_on = Actuators(roof=True, fan=True)
    assert decide_climate(31.0, 60, fan_on, P).fan is True     # > 30.5 giữ quạt
    assert decide_climate(30.5, 60, fan_on, P) == Actuators(roof=True)  # còn ấm
    assert decide_climate(25.0, 82, fan_on, P).fan is True     # > 80 giữ quạt
    assert decide_climate(25.0, 80, fan_on, P) == Actuators()


def test_roof_hysteresis_warm():
    roof = Actuators(roof=True)
    assert decide_climate(27.0, 60, roof, P).roof is True      # > 26.5
    assert decide_climate(26.5, 60, roof, P).roof is False


def test_dry_hysteresis_has_no_dead_zone_above_hum_low():
    # Cửa đóng: H >= 50 là hết khô, ấm thì mở cửa ngay (không còn vùng chết 50..55).
    assert decide_climate(29.0, 52, OFF, P) == Actuators(roof=True)
    assert decide_climate(29.0, 50, OFF, P) == Actuators(roof=True)
    assert decide_climate(29.0, 49.9, OFF, P) == Actuators()
    # Cửa mở: phải xuống dưới 45 mới đóng.
    roof = Actuators(roof=True)
    assert decide_climate(29.0, 46, roof, P) == Actuators(roof=True)
    assert decide_climate(29.0, 44.9, roof, P) == Actuators()


def test_missing_temperature_turns_heater_off_keeps_others():
    cur = Actuators(roof=True, fan=True, heater=True)
    assert decide_climate(None, 60, cur, P) == Actuators(roof=True, fan=True, heater=False)
    assert climate_zone(None, 60, cur, P) == "no_temp"


def test_missing_humidity_skips_humidity_zones():
    assert decide_climate(25.0, None, OFF, P) == Actuators()
    assert decide_climate(29.0, None, OFF, P) == Actuators(roof=True)


def test_auto_disabled_keeps_current():
    manual = ClimateParams(auto_enabled=False)
    cur = Actuators(roof=True, heater=True)
    assert decide_climate(40.0, 99, cur, manual) == cur


def test_climate_from_attrs_valid_and_invalid():
    p = climate_from_attrs({"temp_hot": "30", "auto_enabled": "false"}, P)
    assert p.temp_hot == 30.0 and p.auto_enabled is False
    assert climate_from_attrs({"temp_warm": 40}, P) is P          # warm > hot
    assert climate_from_attrs({"hum_low": 90}, P) is P            # low > high
    assert climate_from_attrs({"temp_cold": "abc"}, P) is P
    assert climate_from_attrs({"temp_cold": True}, P) is P
    assert climate_from_attrs({"auto_enabled": "maybe"}, P) is P
    assert climate_from_attrs({}, P) == P
    assert climate_from_attrs({"temp_hot": "inf"}, P) is P
    assert climate_from_attrs({"temp_hot": float("nan")}, P) is P


def test_irrigation_from_attrs():
    base = IrrigationParams()
    p = irrigation_from_attrs({"pump_pulse_s": 4, "pump_max_pulses": 3, "soil_target": "70"}, base)
    assert (p.pulse_ms, p.max_pulses, p.soil_target) == (4000, 3, 70.0)
    assert irrigation_from_attrs({"pump_pulse_s": 9}, base) is base      # > watchdog 8 s
    assert irrigation_from_attrs({"pump_max_pulses": 2.5}, base) is base
    assert irrigation_from_attrs({"soil_dry": 80}, base) is base         # dry > target
    assert irrigation_from_attrs({"pump_budget_s": None}, base) is base
    assert irrigation_from_attrs({"pump_max_pulses": "inf"}, base) is base   # trước đây OverflowError
    assert irrigation_from_attrs({"pump_pulse_s": "1e999"}, base) is base
    assert irrigation_from_attrs({"pump_max_pulses": "nan"}, base) is base
