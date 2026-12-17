"""Test máy trạng thái tưới theo xung (greenhouse/irrigation.py)."""
from dataclasses import replace

from greenhouse.irrigation import (
    FAULT,
    HOUR_MS,
    IDLE,
    MANUAL,
    PUMPING,
    RESTING,
    SOAKING,
    IrrInput,
    IrrState,
    budget_left_ms,
    initial_state,
    pump_used_ms,
    step,
)
from greenhouse.params import IrrigationParams

P = IrrigationParams()
T0 = 10 * HOUR_MS


def run(state, inputs):
    """Chạy lần lượt các input, trả (state cuối, danh sách StepResult)."""
    results = []
    for inp in inputs:
        res = step(state, inp, P)
        results.append(res)
        state = res.state
    return state, results


def test_dry_soil_starts_pulse_and_soaks():
    res = step(initial_state(), IrrInput(now_ms=T0, soil=30), P)
    assert res.state.phase == PUMPING and res.pump_on and "cycle_start" in res.events
    assert res.state.run_ms == 5_000
    res2 = step(res.state, IrrInput(now_ms=T0 + 4_999, soil=30), P)
    assert res2.pump_on
    res3 = step(res2.state, IrrInput(now_ms=T0 + 5_000, soil=30), P)
    assert res3.state.phase == SOAKING and not res3.pump_on and res3.state.pulses == 1
    assert pump_used_ms(res3.state, T0 + 5_000) == 5_000


def test_wet_soil_does_nothing():
    res = step(initial_state(), IrrInput(now_ms=T0, soil=50), P)
    assert res.state.phase == IDLE and not res.pump_on


def _pulse_then_soak(state, t, soil_after):
    state, _ = run(state, [IrrInput(now_ms=t, soil=soil_after)])
    return state


def _cycle(soils, start_soil=30):
    """Một đợt: bơm, ngấm; `soils` là số đo sau mỗi lần ngấm."""
    state = step(initial_state(), IrrInput(now_ms=T0, soil=start_soil), P).state
    t = T0
    for soil in soils:
        t += P.pulse_ms
        state = step(state, IrrInput(now_ms=t, soil=soil), P).state          # hết xung
        t += P.soak_ms
        res = step(state, IrrInput(now_ms=t, soil=soil), P)                  # hết ngấm
        state = res.state
    return state, t, res


def test_cycle_done_when_target_reached():
    state, _, res = _cycle([45, 61])
    assert state.phase == IDLE and "cycle_done" in res.events and state.pulses == 0


def test_fault_when_six_pulses_gain_less_than_three():
    state, _, res = _cycle([30, 31, 31, 32, 32, 32.9])
    assert state.phase == FAULT and "irrigation_fault" in res.events
    # FAULT: không bơm nữa kể cả đất khô
    later = step(state, IrrInput(now_ms=T0 + 10 * HOUR_MS, soil=10), P)
    assert later.state.phase == FAULT and not later.pump_on


def test_resume_leaves_fault():
    state, t, _ = _cycle([30, 30, 30, 30, 30, 30])
    res = step(state, IrrInput(now_ms=t + 1, soil=30, resume=True), P)
    assert "resume" in res.events and res.state.phase == PUMPING  # khô nên bắt đầu đợt mới


def test_rest_after_six_pulses_with_gain():
    state, t, res = _cycle([33, 36, 39, 42, 45, 48])
    assert state.phase == RESTING and "resting" in res.events
    still = step(state, IrrInput(now_ms=t + P.rest_ms - 1, soil=48), P)
    assert still.state.phase == RESTING
    done = step(still.state, IrrInput(now_ms=t + P.rest_ms, soil=48), P)
    assert done.state.phase == IDLE and done.state.pulses == 0


def test_soil_offline_stops_pump():
    state = step(initial_state(), IrrInput(now_ms=T0, soil=30), P).state
    res = step(state, IrrInput(now_ms=T0 + 2_000, soil=30, soil_online=False), P)
    assert res.state.phase == IDLE and not res.pump_on
    assert pump_used_ms(res.state, T0 + 2_000) == 2_000
    again = step(res.state, IrrInput(now_ms=T0 + 3_000, soil=None), P)
    assert again.state.phase == IDLE


def test_soak_interrupted_by_offline_and_auto_off():
    state, _, _ = _cycle([30], start_soil=30)
    # sau _cycle([30]) máy đã bắt đầu xung 2 (PUMPING)
    soaking = replace(state, phase=SOAKING)
    assert step(soaking, IrrInput(now_ms=T0, soil=30, soil_online=False), P).state.phase == IDLE
    assert step(soaking, IrrInput(now_ms=T0, soil=30, auto_enabled=False), P).state.phase == IDLE


def test_ota_stops_pump_and_blocks_manual():
    state = step(initial_state(), IrrInput(now_ms=T0, soil=30), P).state
    res = step(state, IrrInput(now_ms=T0 + 1_000, soil=30, ota_active=True), P)
    assert res.state.phase == IDLE and not res.pump_on and "ota_stop" in res.events
    blocked = step(res.state, IrrInput(now_ms=T0 + 2_000, soil=50, ota_active=True, manual=True), P)
    assert not blocked.pump_on
    soaking = replace(state, phase=SOAKING)
    assert step(soaking, IrrInput(now_ms=T0, ota_active=True), P).state.phase == IDLE


def test_manual_pulse_capped_by_watchdog_and_runs_while_offline():
    long_pulse = replace(P, pulse_ms=20_000)  # tham số lỗi: watchdog vẫn chặn ở 8 s
    res = step(initial_state(), IrrInput(now_ms=T0, soil=None, soil_online=False, manual=True), long_pulse)
    assert res.state.phase == MANUAL and res.state.run_ms == 8_000 and res.pump_on
    mid = step(res.state, IrrInput(now_ms=T0 + 7_999, soil_online=False), long_pulse)
    assert mid.pump_on
    end = step(mid.state, IrrInput(now_ms=T0 + 8_000, soil_online=False), long_pulse)
    assert end.state.phase == IDLE and "manual_done" in end.events


def test_manual_stop():
    state = step(initial_state(), IrrInput(now_ms=T0, soil=60, manual=True), P).state
    res = step(state, IrrInput(now_ms=T0 + 1_500, soil=60, manual=False), P)
    assert res.state.phase == RESTING and "manual_stop" in res.events
    assert pump_used_ms(res.state, T0 + 1_500) == 1_500


def test_manual_stop_of_auto_pulse_does_not_restart_next_tick():
    state = step(initial_state(), IrrInput(now_ms=T0, soil=20), P).state
    stopped = step(state, IrrInput(now_ms=T0 + 1_000, soil=20, manual=False), P)
    assert stopped.state.phase == RESTING and not stopped.pump_on
    nxt = step(stopped.state, IrrInput(now_ms=T0 + 2_000, soil=20), P)
    assert not nxt.pump_on
    after = step(nxt.state, IrrInput(now_ms=T0 + 1_000 + P.rest_ms, soil=20), P)
    assert after.state.phase == IDLE
    assert step(after.state, IrrInput(now_ms=T0 + 2_000 + P.rest_ms, soil=20), P).pump_on


def test_manual_does_not_interrupt_auto_pulse():
    state = step(initial_state(), IrrInput(now_ms=T0, soil=30), P).state
    res = step(state, IrrInput(now_ms=T0 + 100, soil=30, manual=True), P)
    assert res.state.phase == PUMPING


def test_budget_limits_pulse_and_refills_after_24h():
    used = IrrState(buckets=((10, 118_000),))
    assert budget_left_ms(used, T0, P) == 2_000
    res = step(used, IrrInput(now_ms=T0, soil=30), P)
    assert res.state.run_ms == 2_000
    full = IrrState(buckets=((10, 120_000),))
    assert step(full, IrrInput(now_ms=T0, soil=30), P).state.phase == IDLE
    denied = step(full, IrrInput(now_ms=T0, soil=60, manual=True), P)
    assert denied.state.phase == IDLE and "budget_exhausted" in denied.events
    assert budget_left_ms(full, T0 + 24 * HOUR_MS, P) == 120_000


def test_no_pulse_shorter_than_min_pulse():
    almost = IrrState(buckets=((10, 119_500),))       # còn 500 ms < 1000 ms
    assert step(almost, IrrInput(now_ms=T0, soil=30), P).state.phase == IDLE
    denied = step(almost, IrrInput(now_ms=T0, soil=60, manual=True), P)
    assert denied.state.phase == IDLE and "budget_exhausted" in denied.events
    enough = IrrState(buckets=((10, 119_000),))       # còn đúng 1000 ms
    assert step(enough, IrrInput(now_ms=T0, soil=30), P).state.run_ms == 1_000


def test_fault_blocks_manual_pump():
    fault = IrrState(phase=FAULT)
    res = step(fault, IrrInput(now_ms=T0, soil=10, manual=True), P)
    assert res.state.phase == FAULT and not res.pump_on


def test_budget_exhausted_mid_cycle_rests():
    state = IrrState(phase=SOAKING, pulses=1, start_soil=30, t_phase_ms=T0, buckets=((10, 120_000),))
    res = step(state, IrrInput(now_ms=T0 + P.soak_ms, soil=31), P)
    assert res.state.phase == RESTING and "budget_exhausted" in res.events


def test_buckets_stay_bounded():
    state = initial_state()
    for hour in range(40):
        state = step(state, IrrInput(now_ms=hour * HOUR_MS, soil=60, manual=True), P).state
        state = step(state, IrrInput(now_ms=hour * HOUR_MS + 1_000, soil=60, manual=False), P).state
    assert len(state.buckets) <= 24
    assert pump_used_ms(state, 39 * HOUR_MS + 1_000) == 24_000
