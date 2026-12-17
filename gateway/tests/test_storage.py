"""Test lưu CSV theo ngày (storage.py)."""
import time
from datetime import datetime

import pytest

from storage import FIELDS, CsvStorage

SAMPLE = {"temperature": 29.5, "humidity": 61.2, "fan_state": False,
          "fw_version": "1.0.0", "level": "good"}


def test_header_written_once_and_extra_keys_ignored(tmp_path):
    st = CsvStorage(tmp_path)
    now = time.time()
    st.append(SAMPLE, now)
    st.append(SAMPLE, now + 5)
    path = tmp_path / f"raw_{datetime.fromtimestamp(now):%Y-%m-%d}.csv"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ",".join(FIELDS)
    assert len(lines) == 3          # 1 header + 2 dòng
    assert "good" not in lines[1]   # key ngoài FIELDS (level) không được ghi


def test_daily_rotation(tmp_path):
    st = CsvStorage(tmp_path)
    d1 = datetime(2026, 1, 1, 23, 59, 58).timestamp()
    st.append(SAMPLE, d1)
    st.append(SAMPLE, d1 + 5)       # sang ngày mới
    assert (tmp_path / "raw_2026-01-01.csv").exists()
    assert (tmp_path / "raw_2026-01-02.csv").exists()


def test_read_recent_tail_and_types(tmp_path):
    st = CsvStorage(tmp_path)
    now = time.time()
    for i in range(10):
        st.append({**SAMPLE, "temperature": 20 + i}, now + i)
    df = st.read_recent(3)
    assert list(df["temperature"]) == [27, 28, 29]   # 3 dòng cuối
    assert str(df["ts"].dtype).startswith("datetime64")
    assert len(st.read_recent(None)) == 10           # None = cả ngày


def test_null_temperature_and_missing_file(tmp_path):
    st = CsvStorage(tmp_path)
    assert st.read_recent().empty                    # chưa có file hôm nay
    st.append({**SAMPLE, "temperature": None}, time.time())
    df = st.read_recent()
    assert df["temperature"].isna().all()


def test_migration_failure_keeps_old_file_and_retries(tmp_path, monkeypatch):
    """os.replace lỗi (ui_app đang mở file): append ném OSError, không ghi dòng 15 cột"""
    import os
    import storage as st
    s = st.CsvStorage(tmp_path)
    ts = 1_700_000_000.0
    path = s._path_for(datetime.fromtimestamp(ts))
    old = "ts,temperature,humidity,occupied,fan_state,fw_version\n2023-01-01T00:00:00,25,60,True,False,1.0.0\n"
    path.write_text(old, encoding="utf-8")
    real_replace = os.replace

    def deny(*_a, **_k):
        raise PermissionError("in use")
    monkeypatch.setattr(st.os, "replace", deny)
    with pytest.raises(OSError):
        s.append({"temperature": 26}, ts)
    assert path.read_text(encoding="utf-8") == old
    assert not path.with_suffix(".csv.tmp").exists()
    monkeypatch.setattr(st.os, "replace", real_replace)
    s.append({"temperature": 26}, ts)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ",".join(st.FIELDS) and len(lines) == 3


def test_migration_drops_truncated_last_row(tmp_path):
    import storage as st
    s = st.CsvStorage(tmp_path)
    ts = 1_700_000_000.0
    path = s._path_for(datetime.fromtimestamp(ts))
    path.write_text("ts,temperature,humidity,occupied,fan_state,fw_version\n"
                    "2023-01-01T00:00:00,25,60,True,False,1.0.0\n"
                    "2023-01-01T00:00:05,25,60,True,False,1.0.", encoding="utf-8")
    s.append({"temperature": 26}, ts)
    text = path.read_text(encoding="utf-8")
    assert "1.0.\r\n" not in text and "1.0.\n" not in text
    assert len(text.splitlines()) == 3


def test_current_header_partial_tail_gets_newline(tmp_path):
    import storage as st
    s = st.CsvStorage(tmp_path)
    ts = 1_700_000_000.0
    path = s._path_for(datetime.fromtimestamp(ts))
    path.write_text(",".join(st.FIELDS) + "\n2023-01-01T00:00:00,25", encoding="utf-8")
    s.append({"temperature": 26}, ts)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3 and lines[1] == "2023-01-01T00:00:00,25"
