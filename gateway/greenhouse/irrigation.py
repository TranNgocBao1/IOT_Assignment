"""irrigation.py — Máy trạng thái tưới theo xung (bản gốc; bản C++: greenhouse_irrigation.h)."""
from __future__ import annotations

from dataclasses import dataclass, replace

from .params import IrrigationParams

IDLE = "IDLE"
PUMPING = "PUMPING"
SOAKING = "SOAKING"
RESTING = "RESTING"
FAULT = "FAULT"
MANUAL = "MANUAL"

PHASES = (IDLE, PUMPING, SOAKING, RESTING, FAULT, MANUAL)
_PUMP_PHASES = (PUMPING, MANUAL)

HOUR_MS = 3_600_000
BUDGET_HOURS = 24


@dataclass(frozen=True)
class IrrState:
    phase: str = IDLE
    pulses: int = 0
    start_soil: float = 0.0
    t_phase_ms: int = 0
    run_ms: int = 0
    buckets: tuple[tuple[int, int], ...] = ()  # (giờ, ms đã bơm trong giờ đó)


@dataclass(frozen=True)
class IrrInput:
    now_ms: int
    soil: float | None = None
    soil_online: bool = True
    ota_active: bool = False
    auto_enabled: bool = True
    manual: bool | None = None   # True: bơm tay một xung; False: dừng bơm; None: không lệnh
    resume: bool = False


@dataclass(frozen=True)
class StepResult:
    state: IrrState
    pump_on: bool
    events: tuple[str, ...] = ()


def pump_used_ms(state: IrrState, now_ms: int) -> int:
    """Tổng ms đã bơm trong 24 ô giờ gần nhất."""
    hour = now_ms // HOUR_MS
    return sum(used for h, used in state.buckets if h > hour - BUDGET_HOURS)


def budget_left_ms(state: IrrState, now_ms: int, p: IrrigationParams) -> int:
    return max(0, p.budget_ms - pump_used_ms(state, now_ms))


def _record(state: IrrState, now_ms: int, used_ms: int) -> IrrState:
    """Cộng thời gian bơm vào ô của giờ hiện tại, bỏ ô quá 24 giờ."""
    hour = now_ms // HOUR_MS
    kept = [(h, u) for h, u in state.buckets if h > hour - BUDGET_HOURS]
    if kept and kept[-1][0] == hour:
        kept[-1] = (hour, kept[-1][1] + used_ms)
    else:
        kept.append((hour, used_ms))
    return replace(state, buckets=tuple(kept[-BUDGET_HOURS:]))


def _stop_pump(state: IrrState, now_ms: int, next_phase: str) -> IrrState:
    """Tắt bơm đang chạy: ghi thời gian đã bơm rồi sang pha mới."""
    used = now_ms - state.t_phase_ms
    recorded = _record(state, now_ms, used)
    return replace(recorded, phase=next_phase, t_phase_ms=now_ms, run_ms=0)


def _start_pump(state: IrrState, now_ms: int, phase: str, p: IrrigationParams) -> IrrState:
    run = min(p.pulse_ms, p.watchdog_ms, budget_left_ms(state, now_ms, p))
    return replace(state, phase=phase, t_phase_ms=now_ms, run_ms=run)


def _result(state: IrrState, events: tuple[str, ...] = ()) -> StepResult:
    return StepResult(state=state, pump_on=state.phase in _PUMP_PHASES, events=events)


def initial_state() -> IrrState:
    return IrrState()


def step(state: IrrState, inp: IrrInput, p: IrrigationParams) -> StepResult:
    """Một bước của máy trạng thái."""
    now = inp.now_ms
    pumping = state.phase in _PUMP_PHASES

    # 1. OTA: dừng bơm ngay, không nhận lệnh tay.
    if inp.ota_active:
        if pumping:
            return _result(_stop_pump(state, now, IDLE), ("ota_stop",))
        if state.phase == SOAKING:
            return _result(replace(state, phase=IDLE, t_phase_ms=now, pulses=0))
        return _result(state)

    # 2. Lệnh dừng tay.
    if inp.manual is False and pumping:
        # Sang RESTING (không phải IDLE) để tick sau không tự bơm lại ngay.
        return _result(_stop_pump(replace(state, pulses=0), now, RESTING), ("manual_stop",))

    # 3. "Cho tưới lại".
    if inp.resume and state.phase == FAULT:
        state = replace(state, phase=IDLE, pulses=0, t_phase_ms=now)
        resumed: tuple[str, ...] = ("resume",)
    else:
        resumed = ()

    if state.phase == FAULT:
        return _result(state)

    # 4. Xung bơm tay đang chạy.
    if state.phase == MANUAL:
        if now - state.t_phase_ms >= state.run_ms:
            return _result(_stop_pump(state, now, IDLE), resumed + ("manual_done",))
        return _result(state, resumed)

    # 5. Lệnh bơm tay mới (không chen vào xung tự động đang chạy).
    if inp.manual is True and state.phase != PUMPING:
        if budget_left_ms(state, now, p) < p.min_pulse_ms:
            return _result(state, resumed + ("budget_exhausted",))
        started = _start_pump(replace(state, pulses=0), now, MANUAL, p)
        return _result(started, resumed + ("manual_start",))

    # 6. Mất Node S hoặc tắt tự động: không tự tưới.
    if not inp.soil_online or inp.soil is None or not inp.auto_enabled:
        if state.phase == PUMPING:
            return _result(_stop_pump(replace(state, pulses=0), now, IDLE), resumed + ("auto_stop",))
        if state.phase == SOAKING:
            return _result(replace(state, phase=IDLE, pulses=0, t_phase_ms=now), resumed)
        return _result(state, resumed)

    next_state, events = _auto_step(state, now, inp.soil, p)
    return _result(next_state, resumed + events)


def _auto_step(state: IrrState, now: int, soil: float, p: IrrigationParams) -> tuple[IrrState, tuple[str, ...]]:
    elapsed = now - state.t_phase_ms
    can_pump = budget_left_ms(state, now, p) >= p.min_pulse_ms

    if state.phase == IDLE:
        if soil < p.soil_dry and can_pump:
            fresh = replace(state, pulses=0, start_soil=soil)
            return _start_pump(fresh, now, PUMPING, p), ("cycle_start",)
        return state, ()

    if state.phase == PUMPING:
        if elapsed >= state.run_ms:
            stopped = _stop_pump(state, now, SOAKING)
            return replace(stopped, pulses=state.pulses + 1), ()
        return state, ()

    if state.phase == SOAKING:
        if elapsed < p.soak_ms:
            return state, ()
        if soil >= p.soil_target:
            return replace(state, phase=IDLE, pulses=0, t_phase_ms=now), ("cycle_done",)
        if state.pulses < p.max_pulses:
            if can_pump:
                return _start_pump(state, now, PUMPING, p), ()
            return replace(state, phase=RESTING, t_phase_ms=now), ("budget_exhausted",)
        if soil - state.start_soil < p.min_gain:
            return replace(state, phase=FAULT, t_phase_ms=now), ("irrigation_fault",)
        return replace(state, phase=RESTING, t_phase_ms=now), ("resting",)

    if state.phase == RESTING:
        if elapsed >= p.rest_ms:
            return replace(state, phase=IDLE, pulses=0, t_phase_ms=now), ()
        return state, ()

    return state, ()
