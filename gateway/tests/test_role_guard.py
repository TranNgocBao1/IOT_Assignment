"""Test chống nạp nhầm firmware (firmware/common/role_guard.h) qua firmware/test_native/role_guard_harness.cpp (g++)."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMMON = ROOT / "firmware" / "common"
HARNESS = ROOT / "firmware" / "test_native" / "role_guard_harness.cpp"

pytestmark = pytest.mark.skipif(shutil.which("g++") is None, reason="không có g++ trên PATH")


def mac_const(path: Path, name: str) -> str:
    """Đọc `static const uint8_t NAME[6] = {0x.., ...}` thành 12 ký tự hex."""
    m = re.search(name + r"\[6\]\s*=\s*\{([^}]*)\}", path.read_text("utf-8"))
    assert m, f"không thấy {name} trong {path}"
    parts = [int(x.strip(), 16) for x in m.group(1).split(",")]
    assert len(parts) == 6
    return "".join(f"{b:02X}" for b in parts)


NODE_S_MAC = mac_const(ROOT / "firmware" / "node_m" / "include" / "config.h", "NODE_S_MAC")
NODE_M_MAC = mac_const(ROOT / "firmware" / "node_s" / "include" / "config.h", "NODE_M_MAC")
ZERO = "000000000000"


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    exe = tmp_path_factory.mktemp("role") / "role_guard_harness.exe"
    cmd = ["g++", "-std=c++17", "-O1", "-Wall", "-Werror", f"-I{COMMON}", str(HARNESS), "-o", str(exe)]
    done = subprocess.run(cmd, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return exe


def run(exe: Path, *lines: str) -> list[str]:
    done = subprocess.run([str(exe)], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return done.stdout.splitlines()


def test_real_macs_are_filled_and_different():
    assert NODE_S_MAC != ZERO and NODE_M_MAC != ZERO
    assert NODE_S_MAC != NODE_M_MAC


@pytest.mark.parametrize("self_mac, other, wrong", [
    (NODE_S_MAC, NODE_S_MAC, 1),   # firmware Node M nạp vào board Node S (sự cố 2026-12-11)
    (NODE_M_MAC, NODE_S_MAC, 0),   # firmware Node M trên board Node M: chạy bình thường
    (NODE_M_MAC, NODE_M_MAC, 1),   # firmware Node S nạp vào board Node M
    (NODE_S_MAC, NODE_M_MAC, 0),   # firmware Node S trên board Node S
    (NODE_S_MAC, ZERO, 0),         # hằng chéo chưa điền: không kết luận
    (ZERO, ZERO, 0),
    (ZERO, NODE_S_MAC, 0),
])
def test_wrong_board(harness, self_mac, other, wrong):
    assert run(harness, f"W {self_mac} {other}") == [str(wrong)]


def test_one_byte_difference_is_not_equal(harness):
    first = "95" + NODE_S_MAC[2:]
    last = NODE_S_MAC[:10] + "0D"
    assert run(harness, f"E {NODE_S_MAC} {first}", f"E {NODE_S_MAC} {last}", f"E {NODE_S_MAC} {NODE_S_MAC}") == \
        ["0", "0", "1"]


def test_mac_is_zero(harness):
    assert run(harness, f"Z {ZERO}", "Z 000000000001", "Z 010000000000") == ["1", "0", "0"]


def test_mac_to_str(harness):
    assert run(harness, "S 94A990F90F0C", f"S {ZERO}") == ["94:A9:90:F9:0F:0C", "00:00:00:00:00:00"]


GUARDED = [
    (ROOT / "firmware" / "node_m" / "src" / "main.cpp", "NODE_S_MAC", ("sensorBegin()", "connectWiFi(", "espnowBegin()")),
    (ROOT / "firmware" / "node_s" / "src" / "main.cpp", "NODE_M_MAC", ("soilBegin()", "espnowTxBegin()")),
]


@pytest.mark.parametrize("path, other, later", GUARDED)
def test_setup_checks_board_before_radio_and_sensors(path, other, later):
    """Kiểm tra sai board ngay đầu setup(): trước WiFi/ESP-NOW/cảm biến (tải đã TẮT trước đó)."""
    text = path.read_text("utf-8")
    setup = text[text.index("void setup()"):]
    guard = setup.index(f"roleGuardHalt({other}")
    for call in later:
        assert guard < setup.index(call), f"{call} phải sau roleGuardHalt trong {path.name}"
