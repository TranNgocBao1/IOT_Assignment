"""Test hàm thuần của firmware Node M trên PC (g++), qua firmware/test_native/power_harness.cpp."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
INCLUDE = ROOT / "firmware" / "node_m" / "include"
HARNESS = ROOT / "firmware" / "test_native" / "power_harness.cpp"

LIMIT_MS = 2000          # yêu cầu: nhận lệnh -> thiết bị bắt đầu chạy trong <= 2 s
WRAP = 0xFFFFFFFF        # millis() tràn sau ~49 ngày

pytestmark = pytest.mark.skipif(shutil.which("g++") is None, reason="không có g++ trên PATH")


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    exe = tmp_path_factory.mktemp("pw") / "power_harness.exe"
    cmd = ["g++", "-std=c++17", "-O1", "-Wall", "-Werror", f"-I{INCLUDE}", str(HARNESS), "-o", str(exe)]
    done = subprocess.run(cmd, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return exe


def run(exe: Path, *lines: str) -> list[str]:
    done = subprocess.run([str(exe)], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return done.stdout.split()


@pytest.fixture(scope="module")
def const(harness):
    boot, stagger, soft, fan_lock, act_lock, zone_gap = map(int, run(harness, "K"))
    return {"boot": boot, "stagger": stagger, "soft": soft, "fan_lock": fan_lock,
            "act_lock": act_lock, "zone_gap": zone_gap}


# --------------------------------------------------------------- hằng số ----
def test_constants_meet_two_second_requirement(const):
    assert const["boot"] <= LIMIT_MS
    assert const["fan_lock"] <= LIMIT_MS and const["act_lock"] <= LIMIT_MS
    # 3 tải (quạt, mái, sưởi) bật cùng lúc: tải thứ 3 bắt đầu sau 2 lần giãn cách
    assert 2 * const["stagger"] <= LIMIT_MS
    assert const["zone_gap"] <= 1000


def test_stagger_longer_than_softstart(const):
    # Tải sau chỉ bật khi motor trước đã khởi động mềm xong (không chồng dòng đỉnh)
    assert const["stagger"] > const["soft"]


# ----------------------------------------------------------------- psPick ---
def pick(exe, boot_done, now, last, have_last, mask):
    return int(run(exe, f"P {int(boot_done)} {now} {last} {int(have_last)} {mask}")[0])


def test_pick_waits_for_boot_hold_and_needs_pending(harness):
    assert pick(harness, False, 5000, 0, False, 0b001) == -1
    assert pick(harness, True, 5000, 0, False, 0) == -1


def test_pick_priority_fan_roof_heater(harness):
    assert pick(harness, True, 5000, 0, False, 0b111) == 0
    assert pick(harness, True, 5000, 0, False, 0b110) == 1
    assert pick(harness, True, 5000, 0, False, 0b100) == 2


def test_pick_stagger_boundary(harness, const):
    s = const["stagger"]
    assert pick(harness, True, 10_000 + s - 1, 10_000, True, 0b010) == -1
    assert pick(harness, True, 10_000 + s, 10_000, True, 0b010) == 1


def test_pick_handles_millis_wraparound(harness, const):
    s = const["stagger"]
    last = WRAP - 99                                   # 100 ms trước khi tràn
    assert pick(harness, True, s - 101, last, True, 0b001) == -1   # mới cách s - 1 ms
    assert pick(harness, True, s - 100, last, True, 0b001) == 0    # cách đúng s ms


def test_three_loads_all_start_within_limit(harness, const):
    """Quạt + mái + sưởi cùng được yêu cầu ngay sau boot hold: tải cuối bắt đầu <= 2 s."""
    t, last, have, mask, started = const["boot"], 0, False, 0b111, []
    while mask and t <= const["boot"] + 10 * LIMIT_MS:
        idx = pick(harness, True, t, last, have, mask)
        if idx >= 0:
            started.append((idx, t - const["boot"]))
            mask &= ~(1 << idx)
            last, have = t, True
        t += 10
    assert [i for i, _ in started] == [0, 1, 2]
    assert max(delay for _, delay in started) <= LIMIT_MS


# -------------------------------------------------------------- khóa đổi ----
def locked(exe, ever, now, last, min_ms):
    return run(exe, f"L {int(ever)} {now} {last} {min_ms}")[0] == "1"


def test_first_switch_after_boot_never_locked(harness, const):
    assert not locked(harness, False, 0, 0, const["fan_lock"])


def test_lock_boundary(harness, const):
    m = const["fan_lock"]
    assert locked(harness, True, 50_000 + m - 1, 50_000, m)
    assert not locked(harness, True, 50_000 + m, 50_000, m)


def test_lock_handles_millis_wraparound(harness, const):
    m = const["fan_lock"]
    last = WRAP - 499
    assert locked(harness, True, m - 501, last, m)
    assert not locked(harness, True, m - 500, last, m)


# ------------------------------------------------------ telemetry theo vùng --
def due(exe, zone_now, zone_pub, now, last, gap):
    return run(exe, f"Z {zone_now} {zone_pub} {now} {last} {gap}")[0] == "1"


def test_zone_never_published_differs_from_every_zone(harness, const):
    # 0xFF = chưa gửi lần nào: vùng thật nào (0..6) cũng khác, nên gửi ngay khi đủ khoảng cách
    g = const["zone_gap"]
    assert all(due(harness, z, 0xFF, 5_000 + g, 5_000, g) for z in range(7))


def test_zone_unchanged_not_due(harness, const):
    assert not due(harness, 2, 2, 99_999, 0, const["zone_gap"])


def test_zone_change_respects_min_gap(harness, const):
    g = const["zone_gap"]
    assert not due(harness, 2, 5, 20_000 + g - 1, 20_000, g)   # vùng nhấp nháy: chưa gửi
    assert due(harness, 2, 5, 20_000 + g, 20_000, g)


def test_zone_gap_handles_millis_wraparound(harness, const):
    g = const["zone_gap"]
    last = WRAP - 9
    assert not due(harness, 1, 3, g - 11, last, g)
    assert due(harness, 1, 3, g - 10, last, g)


# ------------------------------------------- công suất motor / chế độ an toàn --
@pytest.fixture(scope="module")
def duty(harness):
    fan, fan_safe = map(int, run(harness, "C"))
    return {"fan": fan, "fan_safe": fan_safe}


def duty_max(exe, brownout, normal, safe):
    return int(run(exe, f"M {int(brownout)} {normal} {safe}")[0])


def test_motor_duty_constants(duty):
    # Quạt: bình thường 180/255 (giảm dòng đỉnh), sau BROWNOUT 120/255. Bơm ở Node S (test_pump_link.py).
    assert duty["fan"] == 180 and duty["fan_safe"] == 120
    assert 0 < duty["fan_safe"] < duty["fan"] <= 255


def test_motor_duty_normal_boot_uses_normal(harness, duty):
    assert duty_max(harness, False, duty["fan"], duty["fan_safe"]) == duty["fan"]


def test_motor_duty_brownout_boot_uses_safe(harness, duty):
    assert duty_max(harness, True, duty["fan"], duty["fan_safe"]) == duty["fan_safe"]
