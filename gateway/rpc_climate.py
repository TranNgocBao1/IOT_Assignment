"""rpc_climate.py — RPC nhà kính của device climate-gateway (docs/interfaces.md, "Gateway RPC")."""
from __future__ import annotations

from typing import Any, Protocol

CLIMATE_KEYS = ("fan", "roof", "heater", "pump")


class ClimateNode(Protocol):
    def get_data(self) -> dict | None: ...
    def set_climate(self, **kwargs: bool) -> dict: ...
    def resume_irrigation(self) -> dict: ...


def to_bool(v: Any) -> bool | None:
    """Chuyển params RPC sang bool."""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str) and v.strip().lower() in ("true", "1", "on"):
        return True
    if isinstance(v, str) and v.strip().lower() in ("false", "0", "off"):
        return False
    return None


def parse_climate_params(params: Any) -> tuple[dict[str, bool] | None, str | None]:
    """params setClimate -> ({key: bool}, None) hoặc (None, lỗi)."""
    if not isinstance(params, dict):
        return None, 'params phai la object, vd {"fan": true}'
    parsed: dict[str, bool] = {}
    for key in CLIMATE_KEYS:
        if key in params:
            raw = params[key]
            # Số chỉ nhận 0/1: {"pump": 2} hay NaN là lỗi, không phải lệnh bơm.
            strict_num = isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw not in (0, 1)
            value = None if strict_num else to_bool(raw)
            if value is None:
                return None, f"{key} phai la true/false"
            parsed[key] = value
    if not parsed:
        return None, "can it nhat 1 trong fan, roof, heater, pump"
    return parsed, None


def handle_set_climate(node: ClimateNode, params: Any) -> dict:
    parsed, error = parse_climate_params(params)
    if error:
        return {"ok": False, "error": error}
    result = node.set_climate(**parsed)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error", "Node M tu choi")}
    return {"ok": True, **{f"{k}_state": result.get(f"{k}_state") for k in CLIMATE_KEYS}}


def handle_get_climate(node: ClimateNode) -> dict:
    data = node.get_data() or {}
    return {k: data.get(f"{k}_state") for k in CLIMATE_KEYS}


def handle_resume(node: ClimateNode) -> dict:
    result = node.resume_irrigation()
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error", "Node M tu choi")}
    return {"ok": True, "irrigation_state": result.get("irrigation_state")}
