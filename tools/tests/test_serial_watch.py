"""Test tools/serial_watch.py: mở cổng không reset board, tách dòng, tự nối lại (không cần pyserial)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("serial_watch", TOOLS / "serial_watch.py")
sw = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = sw
_spec.loader.exec_module(sw)


class FakeError(Exception):
    pass


class FakePort:
    """Ghi lại thứ tự gán thuộc tính và open() để kiểm DTR/RTS được hạ TRƯỚC khi mở."""

    def __init__(self, log, chunks=(), fail_open=False):
        object.__setattr__(self, "_log", log)
        object.__setattr__(self, "_chunks", list(chunks))
        object.__setattr__(self, "_fail_open", fail_open)

    def __setattr__(self, name, value):
        self._log.append(("set", name, value))
        object.__setattr__(self, name, value)

    def open(self):
        self._log.append(("open",))
        if self._fail_open:
            raise FakeError("busy")

    def read(self, n):
        if not self._chunks:
            raise FakeError("gone")
        item = self._chunks.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def close(self):
        self._log.append(("close",))


class FakeSerialModule:
    SerialException = FakeError

    def __init__(self, ports):
        self.ports, self.log = list(ports), []

    def Serial(self):
        return self.ports.pop(0)(self.log)


def test_open_port_lowers_dtr_rts_before_open():
    mod = FakeSerialModule([lambda log: FakePort(log)])
    port = sw.open_port("COM9", 115200, mod)
    opened = mod.log.index(("open",))
    for name in ("dtr", "rts"):
        idx = mod.log.index(("set", name, False))
        assert idx < opened, f"{name} phai ha truoc open()"
    assert port.port == "COM9" and port.baudrate == 115200


@pytest.mark.parametrize("buf, data, lines, rest", [
    (b"", b"abc", [], b"abc"),
    (b"ab", b"c\nde", ["abc"], b"de"),
    (b"", b"x\r\ny\n", ["x", "y"], b""),
    (b"", "Bật\n".encode(), ["Bật"], b""),
    (b"", b"\xff\n", ["�"], b""),
])
def test_split_lines(buf, data, lines, rest):
    assert sw.split_lines(buf, data) == (lines, rest)


def test_split_lines_does_not_mutate_input():
    buf = bytearray(b"ab")
    sw.split_lines(bytes(buf), b"\n")
    assert buf == bytearray(b"ab")


def test_format_line():
    assert sw.format_line(3.21, "[OTA] 10%") == "  3.2s  [OTA] 10%"


@pytest.mark.parametrize("text, only, shown", [
    ("[OTA] 10%", (), True),
    ("[OTA] 10%", ("[OTA]", "[BOOT]"), True),
    ("[WiFi] ok", ("[OTA]", "[BOOT]"), False),
    ("=== Node M glass-home-node-m 2.0.1 ===", ("[OTA]",), True),   # dòng phiên bản luôn hiện
])
def test_wanted(text, only, shown):
    assert sw.wanted(text, only) is shown


def test_watch_reconnects_after_board_reboot():
    """Sau OTA board khởi động lại: cổng USB-CDC mất rồi hiện lại, phải tự mở lại (vẫn không reset)."""
    mod = FakeSerialModule([
        lambda log: FakePort(log, [b"[OTA] khoi dong lai\n"]),    # rồi mất cổng
        lambda log: FakePort(log, fail_open=True),                 # board chưa lên lại
        lambda log: FakePort(log, [b"=== Node M glass-home-node-m 2.0.1 ===\n"] + [b""] * 200),
    ])
    out, t = [], iter(range(0, 1000))
    sw.watch("COM9", 115200, mod, emit=out.append, clock=lambda: float(next(t)),
             sleep=lambda s: None, seconds=50)
    text = "\n".join(out)
    assert "khoi dong lai" in text and "2.0.1" in text
    assert "mat cong" in text
    assert mod.log.count(("set", "dtr", False)) >= 3


def test_watch_stops_after_seconds():
    mod = FakeSerialModule([lambda log: FakePort(log, [b""] * 100)])
    out, t = [], iter(range(0, 1000))
    sw.watch("COM9", 115200, mod, emit=out.append, clock=lambda: float(next(t)),
             sleep=lambda s: None, seconds=5)
    assert all("mat cong" not in line for line in out)


def test_watch_writes_log_file(tmp_path):
    mod = FakeSerialModule([lambda log: FakePort(log, [b"[OTA] 50%\n"])])
    log = tmp_path / "ota.log"
    t = iter(range(0, 1000))
    sw.watch("COM9", 115200, mod, emit=lambda s: None, clock=lambda: float(next(t)),
             sleep=lambda s: None, seconds=3, log_path=log)
    assert "[OTA] 50%" in log.read_text("utf-8")


def test_watch_flushes_overlong_line_without_newline():
    big = b"x" * (sw.MAX_LINE + 10)
    mod = FakeSerialModule([lambda log: FakePort(log, [big] + [b""] * 50)])
    out, t = [], iter(range(0, 1000))
    sw.watch("COM9", 115200, mod, emit=out.append, clock=lambda: float(next(t)),
             sleep=lambda s: None, seconds=10)
    assert any(len(line) >= sw.MAX_LINE for line in out)


def test_watch_log_has_run_header(tmp_path):
    mod = FakeSerialModule([lambda log: FakePort(log, [b"a\n"])])
    log = tmp_path / "x.log"
    t = iter(range(0, 1000))
    sw.watch("COM9", 115200, mod, emit=lambda s: None, clock=lambda: float(next(t)),
             sleep=lambda s: None, seconds=3, log_path=log)
    first = log.read_text("utf-8").splitlines()[0]
    assert first.startswith("--- ") and "COM9" in first
