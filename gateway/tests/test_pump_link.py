"""Test logic thuần của liên kết bơm Node M -> Node S qua ESP-NOW (firmware/common/pump_link.h)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMMON = ROOT / "firmware" / "common"
HARNESS = ROOT / "firmware" / "test_native" / "pump_harness.cpp"
WRAP = 0xFFFFFFFF

pytestmark = pytest.mark.skipif(shutil.which("g++") is None, reason="không có g++ trên PATH")


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    exe = tmp_path_factory.mktemp("pump") / "pump_harness.exe"
    cmd = ["g++", "-std=c++17", "-O1", "-Wall", "-Werror", f"-I{COMMON}", str(HARNESS), "-o", str(exe)]
    done = subprocess.run(cmd, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return exe


def run(exe: Path, *lines: str) -> list[str]:
    done = subprocess.run([str(exe)], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return done.stdout.splitlines()


@pytest.fixture(scope="module")
def k(harness):
    names = ["repeat", "timeout", "hard_max", "off_repeats", "confirm", "soft", "soil_size", "cmd_size",
             "soil_ver", "cmd_ver", "fail_max", "backoff", "report_retry"]
    return dict(zip(names, map(int, run(harness, "K")[0].split())))


# ------------------------------------------------------------- hằng, gói ---
def test_constants(k):
    assert 2 * k["repeat"] < k["timeout"]          # chịu mất 2 gói lặp liên tiếp
    assert k["timeout"] <= 3000                     # mất Node M -> bơm tắt trong 3 s
    assert k["hard_max"] == 9000                    # > xung tối đa 8 s (irrParamsValid)
    assert k["confirm"] >= k["repeat"]
    assert k["off_repeats"] >= 3
    assert k["soft"] < 2000                         # lệnh -> bơm bắt đầu chạy <= 2 s


def test_packet_layout(k):
    assert k["soil_ver"] == 4 and k["soil_size"] == 14
    assert k["cmd_size"] == 10 and k["cmd_ver"] not in (3, 4)   # phân biệt được với SoilPacket


# ---------------------------------------------------------- Node S: xung ---
def node_s(exe, *cmds):
    """R = reset; A on seq max now = nhận lệnh; T now = tick."""
    out = run(exe, "R", *cmds)
    return [line.split() for line in out[1:]]


def test_new_command_starts_and_off_stops(harness):
    r = node_s(harness, "A 1 7 5000 1000", "T 1500", "A 0 8 0 2000", "T 2100")
    assert [x[0] for x in r] == ["1", "1", "0", "0"]
    assert r[2][1] == "8"                           # cmd_seq đã áp = seq lệnh TẮT


def test_timeout_without_repeat_turns_off(harness, k):
    t = k["timeout"]
    r = node_s(harness, "A 1 3 9000 1000", f"T {1000 + t - 1}", f"T {1000 + t}")
    assert [x[0] for x in r] == ["1", "1", "0"]


def test_repeat_same_seq_keeps_running(harness, k):
    rep = k["repeat"]
    cmds = ["A 1 5 8000 0"] + [f"A 1 5 8000 {i * rep}" for i in range(1, 6)] + [f"T {5 * rep + 10}"]
    r = node_s(harness, *cmds)
    assert all(x[0] == "1" for x in r)


def test_max_ms_stops_and_same_seq_does_not_restart(harness):
    r = node_s(harness, "A 1 9 4000 0", "A 1 9 4000 2000", "T 4000", "A 1 9 4000 4500", "T 4600")
    assert [x[0] for x in r] == ["1", "1", "0", "0", "0"]
    r = node_s(harness, "A 1 9 4000 0", "T 4000", "A 1 10 4000 4100")
    assert [x[0] for x in r] == ["1", "0", "1"]     # seq mới -> xung mới


def test_max_ms_clamped_to_hard_max(harness, k):
    h = k["hard_max"]
    for req in (0, 60_000):                         # 0 / quá lớn -> kẹp về giới hạn cứng
        cmds = ["A 1 2 %d 0" % req] + [f"A 1 2 {req} {i * 1000}" for i in range(1, h // 1000)]
        r = node_s(harness, *cmds, f"T {h - 1}", f"T {h}")
        assert r[-2][0] == "1" and r[-1][0] == "0"


def test_node_s_handles_millis_wraparound(harness, k):
    start = WRAP - 499
    r = node_s(harness, f"A 1 4 5000 {start}", f"T {k['timeout'] - 501}", f"T {k['timeout'] - 500}")
    assert [x[0] for x in r] == ["1", "1", "0"]


def test_soft_start_ramp(harness, k):
    s = k["soft"]
    duty = lambda e: int(run(harness, f"U {e} {s} 180")[0])  # noqa: E731
    assert duty(0) == 0 and duty(s // 2) == 90 and duty(s) == 180 and duty(s * 5) == 180


# ---------------------------------------------------------- Node M: gửi ----
def due(exe, on, off_sent, now, last):
    return run(exe, f"D {int(on)} {off_sent} {now} {last}")[0] == "1"


def test_on_repeats_every_repeat_ms(harness, k):
    rep = k["repeat"]
    assert not due(harness, True, 0, 10_000 + rep - 1, 10_000)
    assert due(harness, True, 0, 10_000 + rep, 10_000)
    assert due(harness, True, 0, rep - 1, WRAP)     # tràn millis


def test_off_repeats_limited(harness, k):
    rep, n = k["repeat"], k["off_repeats"]
    assert due(harness, False, n - 1, 5_000 + rep, 5_000)
    assert not due(harness, False, n, 99_999, 0)


def confirm_failed(exe, on, ack_ok, now, since):
    return run(exe, f"F {int(on)} {int(ack_ok)} {now} {since}")[0] == "1"


def test_confirm_failure(harness, k):
    c = k["confirm"]
    assert not confirm_failed(harness, True, False, 1000 + c - 1, 1000)
    assert confirm_failed(harness, True, False, 1000 + c, 1000)
    assert not confirm_failed(harness, True, True, 99_999, 0)
    assert not confirm_failed(harness, False, False, 99_999, 0)


# ------------------------------------------- Node M: ngừng thử khi Node S lỗi ---
def blocked(exe, streak, now, last_fail):
    return run(exe, f"B {streak} {now} {last_fail}")[0] == "1"


def test_fail_backoff(harness, k):
    n, b = k["fail_max"], k["backoff"]
    assert n >= 2 and b >= 60_000
    assert not blocked(harness, n - 1, 1000, 1000)          # chưa đủ số lần lỗi liên tiếp
    assert blocked(harness, n, 1000 + b - 1, 1000)
    assert not blocked(harness, n, 1000 + b, 1000)          # hết thời gian nghỉ: thử lại
    assert blocked(harness, n, b - 11, WRAP - 9)            # tràn millis


def test_node_s_reports_while_pumping_faster_than_confirm(k):
    assert 2 * k["repeat"] < k["confirm"] or k["report_retry"] * 5 < k["confirm"]
    assert k["report_retry"] < k["repeat"]
