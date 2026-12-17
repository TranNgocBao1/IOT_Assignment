"""storage.py — Lưu số liệu thô ra CSV."""
from __future__ import annotations

import csv
import io
import os
from datetime import datetime
from pathlib import Path

import config

FIELDS = [
    "ts", "temperature", "humidity", "fan_state", "fw_version",
    "roof_state", "heater_state", "pump_state", "soil_moisture", "soil_link",
    "irrigation_state", "irrigation_fault", "control_source", "alarms",
]


def _cell(value):
    """Giá trị mẫu -> ô CSV."""
    if isinstance(value, (list, tuple)):
        return ";".join(str(v) for v in value)
    return value


class CsvStorage:
    def __init__(self, data_dir: Path = config.DATA_DIR):
        self.data_dir = data_dir
        self._checked: set[Path] = set()   # file đã kiểm header trong tiến trình này

    def _ensure_header(self, path: Path) -> None:
        """File có header cũ (ít cột hơn) thì ghi lại với header FIELDS."""
        if path in self._checked:
            return
        if not path.exists():
            self._checked.add(path)
            return
        text = path.read_text(encoding="utf-8")
        partial_tail = bool(text) and not text.endswith("\n")
        # Chỉ đọc tới dòng hoàn chỉnh cuối: dòng không có xuống dòng là ghi dở, dù đủ cột.
        complete = text[:text.rfind("\n") + 1] if partial_tail else text
        reader = csv.DictReader(io.StringIO(complete, newline=""))
        if reader.fieldnames == FIELDS:
            if partial_tail:   # dòng cuối ghi dở: xuống dòng để dòng mới không dính vào
                with path.open("a", newline="", encoding="utf-8") as f:
                    f.write("\r\n")   # csv.writer mặc định kết thúc dòng bằng \r\n
            self._checked.add(path)
            return
        rows = [r for r in reader if None not in r and None not in r.values()]
        tmp = path.with_suffix(".csv.tmp")
        try:
            with tmp.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
                w.writeheader()
                w.writerows(rows)
            os.replace(tmp, path)
        except OSError:
            tmp.unlink(missing_ok=True)
            raise
        self._checked.add(path)

    def _path_for(self, dt: datetime) -> Path:
        return self.data_dir / f"raw_{dt:%Y-%m-%d}.csv"

    def append(self, sample: dict, ts: float) -> None:
        """Ghi 1 mẫu."""
        path = self._path_for(datetime.fromtimestamp(ts))
        self._ensure_header(path)
        is_new = not path.exists()
        row = {"ts": datetime.fromtimestamp(ts).isoformat(timespec="seconds")}
        row.update({k: _cell(sample.get(k)) for k in FIELDS if k != "ts"})
        # Mở - ghi - đóng mỗi mẫu: chậm hơn giữ file mở nhưng tắt đột ngột chỉ mất tối đa 1 dòng.
        with path.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if is_new:
                w.writeheader()
            w.writerow(row)

    def read_recent(self, n: int | None = 720):
        """Trả DataFrame n dòng gần nhất của hôm nay (720 dòng ~ 1 giờ với chu kỳ 5 s)."""
        import pandas as pd

        path = self._path_for(datetime.now())
        if not path.exists():
            return pd.DataFrame(columns=FIELDS)
        # on_bad_lines="skip": dòng cuối có thể ghi dở nếu gateway bị tắt đột ngột.
        df = pd.read_csv(path, parse_dates=["ts"], on_bad_lines="skip")
        return df if n is None else df.tail(n)
