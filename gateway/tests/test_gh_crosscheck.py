"""Test chéo: bản C++ (firmware/node_m/include/greenhouse_*.h) phải cho cùng kết quả với bản Python gốc (greenhouse/)."""
from __future__ import annotations

import itertools
import re
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from greenhouse import soil_alarms
from greenhouse.irrigation import PHASES, IrrInput, initial_state, pump_used_ms, step
from greenhouse.params import ClimateParams, IrrigationParams
from greenhouse.rules import Actuators, decide_climate

ROOT = Path(__file__).resolve().parents[2]
INCLUDE = ROOT / "firmware" / "node_m" / "include"
HARNESS = ROOT / "firmware" / "test_native" / "greenhouse_harness.cpp"

# Thứ tự khớp enum class Phase và bit IrrEvent trong greenhouse_irrigation.h
CPP_PHASES = ("IDLE", "PUMPING", "SOAKING", "RESTING", "FAULT", "MANUAL")
EVENT_BITS = (
    "cycle_start", "cycle_done", "resting", "irrigation_fault", "resume", "budget_exhausted",
    "ota_stop", "manual_start", "manual_done", "manual_stop", "auto_stop",
)

TEMPS = [None, 10, 12, 17.5, 18, 19, 19.5, 20, 26.5, 27, 28, 29, 30.5, 31, 32, 33]
HUMS = [None, 39, 45, 49, 50, 52, 55, 60, 80, 82, 85, 90]

pytestmark = pytest.mark.skipif(shutil.which("g++") is None, reason="không có g++ trên PATH")


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    exe = tmp_path_factory.mktemp("gh") / "gh_harness.exe"
    cmd = ["g++", "-std=c++17", "-O1", "-Wall", "-Werror", f"-I{INCLUDE}", str(HARNESS), "-o", str(exe)]
    done = subprocess.run(cmd, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return exe


def _run(exe: Path, lines: list[str]) -> list[str]:
    done = subprocess.run([str(exe)], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.split("\n")[: len(lines)]


def _b(flag: bool) -> int:
    return 1 if flag else 0


def test_climate_grid_matches_python(harness):
    cases = list(itertools.product(TEMPS, HUMS, itertools.product((False, True), repeat=3)))
    assert len(cases) == 1536
    lines = []
    expected = []
    for temp, hum, (roof, fan, heater) in cases:
        cur = Actuators(roof=roof, fan=fan, heater=heater)
        out = decide_climate(temp, hum, cur, ClimateParams())
        lines.append(
            f"C {_b(temp is not None)} {temp or 0} {_b(hum is not None)} {hum or 0} {_b(roof)} {_b(fan)} {_b(heater)}"
        )
        expected.append(f"{_b(out.roof)} {_b(out.fan)} {_b(out.heater)}")
    got = _run(harness, lines)
    mismatches = [(c, e, g) for c, e, g in zip(cases, expected, got) if e != g]
    assert not mismatches, mismatches[:10]


SPARSE_STEPS = (500, 1_000, 2_000, 5_000, 5_000, 10_000, 30_000, 30_000, 120_000, 3_600_000)
DENSE_STEPS = (1_000, 1_000, 2_000, 5_000)


def _random_inputs(
    rng: random.Random, n: int, params: IrrigationParams, dense: bool = False, gain: float | None = None
) -> list[IrrInput]:
    """Sinh chuỗi input vòng kín: đất tăng khi bơm chạy (theo bản Python), có lúc bể cạn."""
    now, soil = 5 * 3_600_000, float(rng.randint(10, 34 if dense else 70))
    steps = DENSE_STEPS if dense else SPARSE_STEPS
    gain_per_s = gain if gain is not None else rng.choice((0.0, 0.2, 1.0, 2.0))  # 0.0 = bể cạn => FAULT
    noise = 0.1 if dense else 1.0                    # hồ sơ dày: ít nhiễu để đi trọn 6 xung
    state = initial_state()
    out = []
    for _ in range(n):
        dt = rng.choice(steps)
        now += dt
        if state.phase in ("PUMPING", "MANUAL"):
            soil += gain_per_s * dt / 1000
        drift = rng.choice((-1, 0, 0, 0)) if rng.random() < noise else 0
        soil = max(0.0, min(100.0, round(soil + drift, 1)))
        if gain is None and rng.random() < 0.02:
            gain_per_s = rng.choice((0.0, 0.2, 1.0, 2.0))
        inp = IrrInput(
            now_ms=now,
            soil=None if rng.random() < 0.03 * noise else float(round(soil)),  # SoilPacket gửi % nguyên
            soil_online=rng.random() > 0.04 * noise,
            ota_active=rng.random() < 0.01 * noise,
            auto_enabled=rng.random() > 0.02 * noise,
            manual=rng.choice((None,) * 40 + (True, False)) if rng.random() < noise else None,
            resume=rng.random() < 0.03,
        )
        out.append(inp)
        state = step(state, inp, params).state
    return out


def _step_line(inp: IrrInput) -> str:
    manual = {None: 0, True: 1, False: 2}[inp.manual]
    return (
        f"S {inp.now_ms} {_b(inp.soil is not None)} {inp.soil or 0} {_b(inp.soil_online)} "
        f"{_b(inp.ota_active)} {_b(inp.auto_enabled)} {manual} {_b(inp.resume)}"
    )


def _param_line(p: IrrigationParams) -> str:
    return (
        f"P {p.soil_dry} {p.soil_target} {p.pulse_ms} {p.soak_ms} {p.max_pulses} "
        f"{p.budget_ms} {p.watchdog_ms} {p.rest_ms} {p.min_gain}"
    )


def _profile(seed: int) -> tuple[IrrigationParams, bool, float | None]:
    """Seed 0..11: bước thưa (giờ, ngân sách cạn); 12..23: bước dày, tốc độ ngấm cố định"""
    if seed >= 12:
        return IrrigationParams(budget_ms=600_000), True, (0.0, 0.2, 1.0)[seed % 3]
    if seed % 2 == 0:
        return IrrigationParams(), False, None
    return IrrigationParams(pulse_ms=3_000, max_pulses=3, budget_ms=20_000), False, None


@pytest.mark.parametrize("seed", range(24))
def test_irrigation_random_sequences_match_python(harness, seed):
    rng = random.Random(seed)
    params, dense, gain = _profile(seed)
    inputs = _random_inputs(rng, 600, params, dense, gain)
    lines = [_param_line(params)] + [_step_line(i) for i in inputs]
    got = _run(harness, lines)
    assert got[0] == "ok"

    state = initial_state()
    for idx, (inp, line) in enumerate(zip(inputs, got[1:])):
        res = step(state, inp, params)
        state = res.state
        events = sum(1 << EVENT_BITS.index(e) for e in res.events)
        want = (
            f"{CPP_PHASES.index(state.phase)} {state.pulses} {_b(res.pump_on)} {state.run_ms} "
            f"{pump_used_ms(state, inp.now_ms)} {events}"
        )
        assert line == want, f"seed={seed} step={idx} input={inp}"


def test_random_sequences_cover_every_phase_and_key_event():
    """Không có test này thì chuỗi ngẫu nhiên có thể chỉ đứng ở IDLE mà vẫn 'đạt'."""
    phases, events = set(), set()
    for seed in range(24):
        params, dense, gain = _profile(seed)
        state = initial_state()
        for inp in _random_inputs(random.Random(seed), 600, params, dense, gain):
            res = step(state, inp, params)
            state = res.state
            phases.add(state.phase)
            events.update(res.events)
    assert phases == set(PHASES)
    assert {"cycle_start", "cycle_done", "resting", "irrigation_fault", "resume", "auto_stop"} <= events


def test_phase_names_in_sync():
    assert set(CPP_PHASES) == set(PHASES)


# --- JS RuleChain (cần `node`) -------------------------------------------------
JS_DECISION = ROOT / "coreiot" / "rulechain" / "10_gh_climate_decision.js"
JS_RUNNER = """
const fs = require('fs');
const body = fs.readFileSync(process.argv[2], 'utf8');
const decide = new Function('msg', 'metadata', 'msgType', body);
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = cases.map(c => {
  const r = decide(Object.assign({}, c), {}, 'POST_TELEMETRY_REQUEST').msg;
  return [r.gh_roof, r.gh_fan, r.gh_heater];
});
process.stdout.write(JSON.stringify(out));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="không có node: chưa test chéo được bản JS")
def test_js_rulechain_grid_matches_python(tmp_path):
    import json

    runner = tmp_path / "run.js"
    runner.write_text(JS_RUNNER, encoding="utf-8")
    cases, expected = [], []
    for temp, hum, (roof, fan, heater) in itertools.product(TEMPS, HUMS, itertools.product((False, True), repeat=3)):
        msg = {"roof_state": roof, "fan_state": fan, "heater_state": heater}
        if temp is not None:
            msg["temperature"] = temp
        if hum is not None:
            msg["humidity"] = hum
        cases.append(msg)
        out = decide_climate(temp, hum, Actuators(roof=roof, fan=fan, heater=heater), ClimateParams())
        expected.append([out.roof, out.fan, out.heater])
    done = subprocess.run(
        ["node", str(runner), str(JS_DECISION)], input=json.dumps(cases), capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    got = json.loads(done.stdout)
    mismatches = [(c, e, g) for c, e, g in zip(cases, expected, got) if e != g]
    assert not mismatches, mismatches[:10]


def test_irrigation_across_uint32_millis_wrap_matches_python(harness):
    """Thời gian vượt 2^32 ms (~49,7 ngày): bản C++ dùng uint64 nên ngân sách giờ không bị xóa."""
    from dataclasses import replace as dc_replace

    params, dense, gain = _profile(12)
    shift = 2**32 - 5 * 3_600_000 - 600_000  # chuỗi (bắt đầu ở 5 h) dời tới 10 phút trước mốc tràn
    inputs = [dc_replace(i, now_ms=i.now_ms + shift) for i in _random_inputs(random.Random(99), 600, params, dense, gain)]
    assert inputs[0].now_ms < 2**32 < inputs[-1].now_ms
    got = _run(harness, [_param_line(params)] + [_step_line(i) for i in inputs])
    state = initial_state()
    for idx, (inp, line) in enumerate(zip(inputs, got[1:])):
        res = step(state, inp, params)
        state = res.state
        events = sum(1 << EVENT_BITS.index(e) for e in res.events)
        want = (
            f"{CPP_PHASES.index(state.phase)} {state.pulses} {_b(res.pump_on)} {state.run_ms} "
            f"{pump_used_ms(state, inp.now_ms)} {events}"
        )
        assert line == want, f"step={idx} input={inp}"


# --------------------------------------------------------------- cảnh báo ------
def _alarm_names_in_bit_order() -> list[str]:
    return sorted(soil_alarms.SEVERITY)   # greenhouse_alarms.h: bit i = tên thứ i theo chữ cái


def test_alarm_bit_order_matches_python_names():
    header = (INCLUDE / "greenhouse_alarms.h").read_text(encoding="utf-8")
    names = re.findall(r'"([A-Z][a-z]+(?: [a-z]+)+)"', header.split("NAMES[ALARM_COUNT]")[1].split("};")[0])
    assert names == _alarm_names_in_bit_order()


@pytest.mark.parametrize("seed", range(12))
def test_alarm_sequences_match_python(harness, seed):
    rng = random.Random(seed)
    order = _alarm_names_in_bit_order()
    active_py: frozenset[str] = frozenset()
    mask = 0
    lines, expected = [], []
    temp, hum, soil = 25.0, 65.0, 40.0
    for _ in range(300):
        temp = min(45.0, max(5.0, temp + rng.choice([-1.5, -0.5, 0, 0.5, 1.5])))
        hum = min(100.0, max(30.0, hum + rng.choice([-3, -1, 0, 1, 3])))
        soil = min(60.0, max(5.0, soil + rng.choice([-3, -1, 0, 1, 3])))
        t = None if rng.random() < 0.08 else round(temp, 1)
        h = None if rng.random() < 0.08 else round(hum, 1)
        s = None if rng.random() < 0.08 else float(round(soil))
        online = rng.random() > 0.1
        fault = rng.random() < 0.1
        active_py = soil_alarms.evaluate_alarms(t, h, s, online, fault, active_py)
        expected.append(sum(1 << order.index(n) for n in active_py))
        lines.append(f"A {_b(t is not None)} {t or 0} {_b(h is not None)} {h or 0} "
                     f"{_b(s is not None)} {s or 0} {_b(online)} {_b(fault)} {mask}")
        mask = expected[-1]
    got = [int(x) for x in _run(harness, lines)]
    assert got == expected
