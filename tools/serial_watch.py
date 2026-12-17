"""serial_watch.py — Xem serial Node M mà KHÔNG làm board khởi động lại (dùng khi demo OTA)."""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Sequence

ALWAYS = ("=== Node M",)   # dòng tên + phiên bản firmware lúc khởi động: luôn hiện
RETRY_S = 0.5
MAX_LINE = 4096


def open_port(port: str, baud: int, serial_mod):
    """Mở cổng với DTR/RTS thấp từ trước khi open() (không kéo chân EN/BOOT => không reset)."""
    conn = serial_mod.Serial()
    conn.port = port
    conn.baudrate = baud
    conn.timeout = 0.1
    conn.dtr = False
    conn.rts = False
    conn.open()
    return conn


def split_lines(buf: bytes, data: bytes) -> tuple[list[str], bytes]:
    """Ghép phần dở + dữ liệu mới; trả (các dòng đủ, phần dở còn lại)."""
    *done, rest = (buf + data).split(b"\n")
    return [d.rstrip(b"\r").decode("utf-8", "replace") for d in done], rest


def format_line(elapsed: float, text: str) -> str:
    return f"{elapsed:5.1f}s  {text}"


def wanted(text: str, only: Sequence[str]) -> bool:
    return not only or any(k in text for k in only) or any(k in text for k in ALWAYS)


def _close(conn) -> None:
    try:
        conn.close()
    except Exception:   # cổng đã mất: không cần đóng sạch
        pass


def watch(port: str, baud: int, serial_mod, *, emit: Callable[[str], None] = print,
          clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
          seconds: float | None = None, only: Sequence[str] = (), log_path: Path | None = None) -> None:
    errors = (serial_mod.SerialException, OSError)
    t0 = clock()
    deadline = None if seconds is None else t0 + seconds
    log = open(log_path, "a", encoding="utf-8") if log_path else None
    if log:
        log.write(f"--- {datetime.now():%Y-%m-%d %H:%M:%S} {port} ---\n")   # mốc tuyệt đối mỗi lần chạy
    conn, buf, waiting = None, b"", False
    try:
        while deadline is None or clock() < deadline:
            if conn is None:
                try:
                    conn = open_port(port, baud, serial_mod)
                except errors:
                    if not waiting:
                        emit(format_line(clock() - t0, f"[watch] chua mo duoc {port}, thu lai moi {RETRY_S} s..."))
                        waiting = True
                    sleep(RETRY_S)
                    continue
                waiting = False
                emit(format_line(clock() - t0, f"[watch] da mo {port} (DTR/RTS thap: khong reset board)"))
            try:
                data = conn.read(4096)
            except errors:
                emit(format_line(clock() - t0, f"[watch] mat cong {port} (board khoi dong lai?), cho mo lai..."))
                _close(conn)
                conn, buf = None, b""
                sleep(RETRY_S)
                continue
            lines, buf = split_lines(buf, data)
            if len(buf) >= MAX_LINE:
                lines, buf = [*lines, buf.decode("utf-8", "replace")], b""
            for text in lines:
                line = format_line(clock() - t0, text)
                if log:
                    log.write(line + "\n")
                    log.flush()
                if wanted(text, only):
                    emit(line)
    finally:
        if conn is not None:
            _close(conn)
        if log:
            log.close()


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Xem serial Node M khong reset board (tu mo lai sau OTA)")
    ap.add_argument("port", help="cong COM cua Node M, vd COM9")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--seconds", type=float, help="tu dung sau so giay nay (mac dinh: den khi Ctrl+C)")
    ap.add_argument("--only", nargs="*", default=(), help="chi hien dong chua mot trong cac chuoi, vd [OTA] [BOOT]")
    ap.add_argument("--log", type=Path, help="ghi tat ca dong vao file (them vao cuoi)")
    args = ap.parse_args(argv)
    try:
        import serial   # pyserial: có sẵn trong Python của PlatformIO
    except ImportError:
        print("Thieu pyserial. Chay bang Python cua PlatformIO: "
              "%USERPROFILE%\\.platformio\\penv\\Scripts\\python.exe tools\\serial_watch.py COM9")
        return 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")   # console cp1252 không in được ký tự lạ
    try:
        watch(args.port, args.baud, serial, emit=lambda s: print(s, flush=True), seconds=args.seconds,
              only=tuple(args.only), log_path=args.log)
    except KeyboardInterrupt:
        pass
    except ValueError as e:   # tham số cổng sai (vd baud không hợp lệ)
        print(f"LOI: {e}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
