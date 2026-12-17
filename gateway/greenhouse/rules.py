"""rules.py — Luật khí hậu nhà kính: từ (T, H, trạng thái hiện tại) ra trạng thái mong muốn."""
from __future__ import annotations

from dataclasses import dataclass

from .params import ClimateParams


@dataclass(frozen=True)
class Actuators:
    roof: bool = False
    fan: bool = False
    heater: bool = False


_COLD = Actuators(roof=False, fan=False, heater=True)
_HOT = Actuators(roof=True, fan=True, heater=False)
_DRY = Actuators(roof=False, fan=False, heater=False)
_HUMID = Actuators(roof=True, fan=True, heater=False)
_WARM = Actuators(roof=True, fan=False, heater=False)
_NORMAL = Actuators(roof=False, fan=False, heater=False)


def climate_zone(temp: float | None, hum: float | None, cur: Actuators, p: ClimateParams) -> str:
    """Tên vùng đang quyết định: cold/hot/dry/humid/warm/normal, hoặc 'no_temp'."""
    if temp is None:
        return "no_temp"
    if temp < p.temp_cold or (cur.heater and temp < p.temp_cold + p.hyst_temp):
        return "cold"
    if temp > p.temp_hot or (cur.fan and temp > p.temp_hot - p.hyst_temp):
        return "hot"
    if hum is not None:
        dry_limit = p.hum_low - p.hyst_hum if cur.roof else p.hum_low
        if hum < dry_limit:
            return "dry"
        if hum > p.hum_high or (cur.fan and hum > p.hum_high - p.hyst_hum):
            return "humid"
    if temp > p.temp_warm or (cur.roof and temp > p.temp_warm - p.hyst_temp):
        return "warm"
    return "normal"


_ZONE_ACTION = {
    "cold": _COLD,
    "hot": _HOT,
    "dry": _DRY,
    "humid": _HUMID,
    "warm": _WARM,
    "normal": _NORMAL,
}


def decide_climate(temp: float | None, hum: float | None, cur: Actuators, p: ClimateParams) -> Actuators:
    """Trạng thái mong muốn của cửa mái, quạt, sưởi."""
    if not p.auto_enabled:
        return cur
    zone = climate_zone(temp, hum, cur, p)
    if zone == "no_temp":
        # DHT20 lỗi: tắt sưởi cho an toàn, cửa và quạt giữ nguyên.
        return Actuators(roof=cur.roof, fan=cur.fan, heater=False)
    return _ZONE_ACTION[zone]
