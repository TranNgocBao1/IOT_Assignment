"""mock_greenhouse.py — Mô phỏng nhà kính cho Node M GIẢ (dùng chung app Flask của mock_node_m.py)."""
from __future__ import annotations

import functools
import threading
import time
from dataclasses import replace
from typing import Callable

from flask import Blueprint, jsonify, request

from greenhouse import irrigation, params as ghp, rules, soil_alarms

STEP_MS = 500
MAX_CATCHUP_MS = 600_000
DECIDE_EVERY_MS = 5_000
ACTUATORS = ("fan", "roof", "heater")


def _locked(method):
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)
    return wrapper


class GreenhouseSim:
    def __init__(self, clock: Callable[[], float] = time.monotonic, min_switch_s: float = 2.0):
        self.lock = threading.RLock()
        self.clock = clock
        self.min_switch_ms = int(min_switch_s * 1000)
        self.climate = ghp.ClimateParams()
        self.irr_params = ghp.IrrigationParams()
        self.temp, self.hum, self.soil = 26.0, 65.0, 45.0
        self.outside_temp, self.outside_hum = 30.0, 70.0
        self.sensor_ok, self.soil_link, self.tank_empty = True, True, False
        self.ota, self.mqtt = False, True
        self.act = rules.Actuators()
        self.last_switch_ms = {k: -10**12 for k in ACTUATORS}
        self.irr = irrigation.initial_state()
        self.alarms: frozenset[str] = frozenset()
        self.started_ms = self._now()
        self._last_ms = self.started_ms
        self._last_decide_ms = self.started_ms - DECIDE_EVERY_MS

    # --- thời gian ---------------------------------------------------------------
    def _now(self) -> int:
        return int(self.clock() * 1000)

    def _irr_input(self, now_ms: int, **extra) -> irrigation.IrrInput:
        return irrigation.IrrInput(
            now_ms=now_ms,
            soil=float(round(self.soil)) if self.soil_link else None,
            soil_online=self.soil_link,
            ota_active=self.ota,
            auto_enabled=self.climate.auto_enabled,
            **extra,
        )

    def _irr_step(self, now_ms: int, **extra) -> irrigation.StepResult:
        result = irrigation.step(self.irr, self._irr_input(now_ms, **extra), self.irr_params)
        self.irr = result.state
        return result

    def _physics(self, dt_s: float, pump_on: bool) -> None:
        a = self.act
        self.temp += ((self.outside_temp - self.temp) * 0.002 + 0.06 * a.heater
                      - 0.02 * a.roof - 0.04 * a.fan) * dt_s
        self.hum += ((self.outside_hum - self.hum) * 0.002 - 0.03 * a.roof - 0.03 * a.fan) * dt_s
        self.soil += (-0.01 + (0.0 if self.tank_empty or not pump_on else 0.8)) * dt_s
        self.temp = min(50.0, max(0.0, self.temp))
        self.hum = min(100.0, max(0.0, self.hum))
        self.soil = min(100.0, max(0.0, self.soil))

    def _skip(self, skipped_ms: int) -> None:
        """Bỏ qua khoảng thời gian không mô phỏng: dời các mốc để pha không thấy nó."""
        self.irr = replace(self.irr, t_phase_ms=self.irr.t_phase_ms + skipped_ms)
        self._last_decide_ms += skipped_ms
        self._last_ms += skipped_ms

    @_locked
    def advance(self) -> None:
        """Chạy mô phỏng từ lần trước tới bây giờ theo bước STEP_MS."""
        now = self._now()
        if now - self._last_ms > MAX_CATCHUP_MS:
            self._skip(now - MAX_CATCHUP_MS - self._last_ms)
        t = self._last_ms
        while t + STEP_MS <= now:
            t += STEP_MS
            pump_on = self._irr_step(t).pump_on
            self._physics(STEP_MS / 1000, pump_on)
            if t - self._last_decide_ms >= DECIDE_EVERY_MS:
                self._last_decide_ms = t
                self._decide(t)
        self._last_ms = max(self._last_ms, t)

    def _decide(self, now_ms: int) -> None:
        temp = self.temp if self.sensor_ok else None
        hum = self.hum if self.sensor_ok else None
        want = rules.decide_climate(temp, hum, self.act, self.climate)
        for key in ACTUATORS:
            if getattr(want, key) != getattr(self.act, key) and self._unlocked(key, now_ms):
                self._switch(key, getattr(want, key), now_ms)

    # --- lệnh --------------------------------------------------------------------
    def _unlocked(self, key: str, now_ms: int) -> bool:
        return now_ms - self.last_switch_ms[key] >= self.min_switch_ms

    def _switch(self, key: str, value: bool, now_ms: int) -> None:
        self.act = replace(self.act, **{key: value})
        self.last_switch_ms[key] = now_ms

    def _states(self) -> dict:
        pump = self.irr.phase in (irrigation.PUMPING, irrigation.MANUAL)
        return {"fan_state": self.act.fan, "roof_state": self.act.roof,
                "heater_state": self.act.heater, "pump_state": pump}

    def _reject(self, error: str) -> tuple[int, dict]:
        return 409, {"ok": False, "error": error, **self._states()}

    @_locked
    def command(self, *, fan=None, roof=None, heater=None, pump=None) -> tuple[int, dict]:
        """Lệnh tay /api/climate."""
        self.advance()
        now = self._now()
        wanted = {k: v for k, v in (("fan", fan), ("roof", roof), ("heater", heater)) if v is not None}
        if heater and not self.sensor_ok:
            return self._reject("DHT20 loi: khong bat suoi")
        for key, value in wanted.items():
            if value != getattr(self.act, key) and not self._unlocked(key, now):
                return self._reject(f"{key} doi qua nhanh (< {self.min_switch_ms // 1000} s)")
        pumping = self.irr.phase in (irrigation.PUMPING, irrigation.MANUAL)
        if pump is True and not pumping:
            if self.irr.phase == irrigation.FAULT:
                return self._reject("tuoi dang FAULT: bam Cho tuoi lai")
            if self.ota:
                return self._reject("dang OTA: khong bom")
            if irrigation.budget_left_ms(self.irr, now, self.irr_params) < self.irr_params.min_pulse_ms:
                return self._reject("het ngan sach bom 24 h")
        for key, value in wanted.items():
            if value != getattr(self.act, key):
                self._switch(key, value, now)
        if pump is True and not pumping:
            self._irr_step(now, manual=True)
        elif pump is False:
            self._irr_step(now, manual=False)
        return 200, {"ok": True, **self._states()}

    @_locked
    def resume(self) -> tuple[int, dict]:
        self.advance()
        if self.irr.phase != irrigation.FAULT:
            return 409, {"ok": False, "error": "khong o FAULT", "irrigation_state": self.irr.phase}
        self._irr_step(self._now(), resume=True)
        return 200, {"ok": True, "irrigation_state": self.irr.phase}

    # --- số liệu -----------------------------------------------------------------
    @_locked
    def thresholds(self) -> dict:
        c, p = self.climate, self.irr_params
        return {
            "temp_cold": c.temp_cold, "temp_warm": c.temp_warm, "temp_hot": c.temp_hot,
            "hum_high": c.hum_high, "hum_low": c.hum_low, "hyst_temp": c.hyst_temp, "hyst_hum": c.hyst_hum,
            "soil_dry": p.soil_dry, "soil_target": p.soil_target, "pump_pulse_s": p.pulse_ms / 1000,
            "pump_soak_s": p.soak_ms / 1000, "pump_max_pulses": p.max_pulses,
            "pump_budget_s": p.budget_ms / 1000, "auto_enabled": c.auto_enabled,
        }

    @_locked
    def snapshot(self) -> dict:
        """JSON của /api/data ở chế độ nhà kính (docs/interfaces.md)."""
        self.advance()
        now = self._now()
        temp = round(self.temp, 1) if self.sensor_ok else None
        hum = round(self.hum, 1) if self.sensor_ok else None
        soil = float(round(self.soil)) if self.soil_link else None
        fault = self.irr.phase == irrigation.FAULT
        self.alarms = soil_alarms.evaluate_alarms(temp, hum, soil, self.soil_link, fault, self.alarms)
        return {
            "temperature": temp, "humidity": hum, **self._states(),
            "soil_moisture": soil, "soil_link": self.soil_link,
            "irrigation_state": self.irr.phase, "irrigation_fault": fault,
            "pump_used_24h_s": round(irrigation.pump_used_ms(self.irr, now) / 1000, 1),
            "control_source": "cloud" if self.mqtt else "local_fallback",
            "alarms": sorted(self.alarms),
            "climate_zone": rules.climate_zone(temp, hum, self.act, self.climate),
            "thresholds": self.thresholds(),
            "fw_version": "mock-gh-1.0.0",
            "mqtt": self.mqtt, "uptime_s": (now - self.started_ms) // 1000,
            "reset_reason": "POWERON", "safe_mode": False,   # mock không bao giờ sụt nguồn
        }

    @_locked
    def set_params(self, attrs: dict) -> bool:
        """Như shared attribute: bộ sai thì giữ bộ cũ."""
        climate = ghp.climate_from_attrs(attrs, self.climate)
        irr = ghp.irrigation_from_attrs(attrs, self.irr_params)
        changed = climate != self.climate or irr != self.irr_params
        self.climate, self.irr_params = climate, irr
        return changed


# --- Flask ------------------------------------------------------------------------
_sim: GreenhouseSim | None = None
bp = Blueprint("greenhouse", __name__)


def enable(sim: GreenhouseSim | None = None) -> GreenhouseSim:
    global _sim
    _sim = sim or GreenhouseSim()
    return _sim


def disable() -> None:
    """Bỏ sim hiện tại (dùng trong test); lần gọi current() sau tạo sim mới."""
    global _sim
    _sim = None


def current() -> GreenhouseSim:
    """Sim đang chạy; chưa có thì tạo sim mặc định."""
    return _sim if _sim is not None else enable()


@bp.before_request
def _ensure_sim():
    current()
    return None


def _number(name: str, lo: float, hi: float):
    try:
        return min(hi, max(lo, float(request.args.get(name, ""))))
    except ValueError:
        return None


def _flag(name: str) -> bool:
    return request.args.get(name) != "0"


@bp.get("/api/climate")
def api_climate():
    allowed = {"fan", "roof", "heater", "pump", "src"}
    unknown = set(request.args) - allowed
    if unknown:
        return jsonify(error=f"tham so la: {sorted(unknown)}"), 400
    cmd = {}
    for key in ("fan", "roof", "heater", "pump"):
        if key in request.args:
            if request.args[key] not in ("0", "1"):
                return jsonify(error=f"{key} phai la 0 hoac 1"), 400
            cmd[key] = request.args[key] == "1"
    if not cmd:
        return jsonify(error="can it nhat 1 trong fan, roof, heater, pump"), 400
    status, body = _sim.command(**cmd)
    return jsonify(body), status


@bp.get("/api/irrigation/resume")
def api_resume():
    status, body = _sim.resume()
    return jsonify(body), status


def _set_number(attr: str, lo: float, hi: float):
    value = _number("value", lo, hi)
    if value is None:
        return jsonify(error="value phai la so"), 400
    with _sim.lock:
        _sim.advance()
        setattr(_sim, attr, value)
    return jsonify({attr: value})


@bp.get("/mock/hum")
def mock_hum():
    return _set_number("hum", 0.0, 100.0)


@bp.get("/mock/soil")
def mock_soil():
    return _set_number("soil", 0.0, 100.0)


@bp.get("/mock/soil_link")
def mock_soil_link():
    with _sim.lock:
        _sim.advance()
        _sim.soil_link = _flag("on")
    return jsonify(soil_link=_sim.soil_link)


@bp.get("/mock/tank")
def mock_tank():
    with _sim.lock:
        _sim.advance()
        _sim.tank_empty = request.args.get("empty") == "1"
    return jsonify(tank_empty=_sim.tank_empty)


@bp.get("/mock/ota")
def mock_ota():
    with _sim.lock:
        _sim.advance()
        _sim.ota = _flag("on")
        _sim._irr_step(_sim._now())     # dừng bơm ngay khi vào OTA
    return jsonify(ota=_sim.ota)


@bp.get("/mock/auto")
def mock_auto():
    _sim.set_params({"auto_enabled": _flag("on")})
    return jsonify(auto_enabled=_sim.climate.auto_enabled)


@bp.get("/mock/params")
def mock_params():
    changed = _sim.set_params(dict(request.args))
    if not changed:
        return jsonify(error="bo nguong khong hop le hoac khong doi", thresholds=_sim.thresholds()), 400
    return jsonify(thresholds=_sim.thresholds())
