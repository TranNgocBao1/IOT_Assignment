"""params.py — Ngưỡng của nhà kính (14 shared attribute) và kiểm tra hợp lệ."""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any, Mapping

# Hằng cố định (không phải shared attribute)
PUMP_WATCHDOG_MS = 8_000
REST_MS = 120_000
MIN_GAIN_PCT = 3.0
SOIL_TIMEOUT_MS = 15_000  # khớp SOIL_TIMEOUT_MS trong firmware/node_m/include/config.h
MAX_PULSE_S = 8
MIN_PULSE_MS = 1_000   # còn ít ngân sách hơn thế thì không bắt đầu xung


@dataclass(frozen=True)
class ClimateParams:
    temp_cold: float = 18.0
    temp_warm: float = 28.0
    temp_hot: float = 32.0
    hum_high: float = 85.0
    hum_low: float = 50.0
    hyst_temp: float = 1.5
    hyst_hum: float = 5.0
    auto_enabled: bool = True


@dataclass(frozen=True)
class IrrigationParams:
    soil_dry: float = 35.0
    soil_target: float = 60.0
    pulse_ms: int = 5_000
    soak_ms: int = 30_000
    max_pulses: int = 6
    budget_ms: int = 120_000
    watchdog_ms: int = PUMP_WATCHDOG_MS
    rest_ms: int = REST_MS
    min_gain: float = MIN_GAIN_PCT
    min_pulse_ms: int = MIN_PULSE_MS


_CLIMATE_KEYS = ("temp_cold", "temp_warm", "temp_hot", "hum_high", "hum_low", "hyst_temp", "hyst_hum")


def _to_float(value: Any) -> float | None:
    """Số hoặc chuỗi số -> float; bool và giá trị lạ -> None."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _to_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "1", "false", "0"):
        return value.strip().lower() in ("true", "1")
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    return None


def climate_valid(p: ClimateParams) -> bool:
    return (
        p.temp_cold < p.temp_warm < p.temp_hot
        and p.hum_low < p.hum_high
        and p.hyst_temp > 0
        and p.hyst_hum > 0
    )


def irrigation_valid(p: IrrigationParams) -> bool:
    return (
        0 < p.soil_dry < p.soil_target <= 100
        and 0 < p.pulse_ms <= MAX_PULSE_S * 1000
        and p.soak_ms > 0
        and 1 <= p.max_pulses <= 10
        and p.budget_ms > 0
    )


def climate_from_attrs(attrs: Mapping[str, Any], base: ClimateParams) -> ClimateParams:
    """Áp các key có mặt lên `base`; bộ mới không hợp lệ thì trả nguyên `base`."""
    changes: dict[str, Any] = {}
    for key in _CLIMATE_KEYS:
        if key in attrs:
            value = _to_float(attrs[key])
            if value is None:
                return base
            changes[key] = value
    if "auto_enabled" in attrs:
        flag = _to_bool(attrs["auto_enabled"])
        if flag is None:
            return base
        changes["auto_enabled"] = flag
    candidate = replace(base, **changes)
    return candidate if climate_valid(candidate) else base


def irrigation_from_attrs(attrs: Mapping[str, Any], base: IrrigationParams) -> IrrigationParams:
    """Như climate_from_attrs, cho các key tưới (đơn vị giây trên cloud -> ms)."""
    mapping = {
        "soil_dry": ("soil_dry", 1.0),
        "soil_target": ("soil_target", 1.0),
        "pump_pulse_s": ("pulse_ms", 1000.0),
        "pump_soak_s": ("soak_ms", 1000.0),
        "pump_budget_s": ("budget_ms", 1000.0),
    }
    changes: dict[str, Any] = {}
    for key, (field, scale) in mapping.items():
        if key in attrs:
            value = _to_float(attrs[key])
            if value is None:
                return base
            scaled = value * scale
            changes[field] = int(round(scaled)) if field.endswith("_ms") else scaled
    if "pump_max_pulses" in attrs:
        value = _to_float(attrs["pump_max_pulses"])
        if value is None or value != int(value):
            return base
        changes["max_pulses"] = int(value)
    candidate = replace(base, **changes)
    return candidate if irrigation_valid(candidate) else base
