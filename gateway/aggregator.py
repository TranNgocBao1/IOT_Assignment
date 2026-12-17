"""aggregator.py — Tổng hợp số liệu theo cửa sổ thời gian 1 phút."""
from __future__ import annotations

from dataclasses import dataclass, field

import config


@dataclass
class _Acc:
    """Bộ cộng dồn cho 1 đại lượng."""
    total: float = 0.0
    count: int = 0
    maximum: float = float("-inf")
    minimum: float = float("inf")

    def add(self, x: float | None) -> None:
        if x is None:
            return
        # bool là kiểu con của int trong Python: True -> 1, False -> 0
        x = float(x)
        self.total += x
        self.count += 1
        self.maximum = max(self.maximum, x)
        self.minimum = min(self.minimum, x)

    def avg(self) -> float | None:
        return self.total / self.count if self.count else None


# key trong mẫu /api/data -> các đại lượng cần gộp
_FIELDS = ("temperature", "humidity", "soil_moisture",
           "fan_state", "roof_state", "heater_state", "pump_state")
# (key mẫu, key gửi lên, hàm lấy giá trị) cho các key tùy chọn: chỉ gửi khi có mẫu
_OPTIONAL = (
    ("humidity", "humidity_avg_1m", "avg"),
    ("soil_moisture", "soil_moisture_avg_1m", "avg"),
    ("soil_moisture", "soil_moisture_min_1m", "min"),
    ("fan_state", "fan_on_ratio_1m", "avg"),
    ("roof_state", "roof_open_ratio_1m", "avg"),
    ("heater_state", "heater_on_ratio_1m", "avg"),
    ("pump_state", "pump_on_ratio_1m", "avg"),
)
_GREENHOUSE_ACTUATORS = ("roof_state", "heater_state", "pump_state")


def _new_accs() -> dict[str, _Acc]:
    return {name: _Acc() for name in _FIELDS}


@dataclass
class MinuteAggregator:
    window_s: int = config.AGG_WINDOW_S
    _start: int | None = None
    _accs: dict[str, _Acc] = field(default_factory=_new_accs)

    def _window_of(self, ts: float) -> int:
        return int(ts // self.window_s) * self.window_s

    def _has_data(self) -> bool:
        a = self._accs
        return (a["temperature"].count > 0 or a["soil_moisture"].count > 0
                or any(a[k].count > 0 for k in _GREENHOUSE_ACTUATORS))

    def _close(self) -> dict | None:
        """Đóng cửa sổ hiện tại, trả dict kết quả (hoặc None nếu rỗng)."""
        if self._start is None or not self._has_data():
            return None
        a = self._accs
        temp, soil = a["temperature"], a["soil_moisture"]
        values: dict[str, float | int] = {}
        if temp.count:
            values["temperature_avg_1m"] = round(temp.avg(), 2)
            values["temperature_max_1m"] = round(temp.maximum, 2)
        values["samples"] = temp.count or soil.count or max(a[k].count for k in _GREENHOUSE_ACTUATORS)
        for src, key, kind in _OPTIONAL:
            acc = a[src]
            if acc.count:
                value = acc.avg() if kind == "avg" else acc.minimum
                values[key] = round(value, 2)
        # ts = cuối cửa sổ, tính bằng ms vì ThingsBoard dùng mili-giây
        return {"ts": (self._start + self.window_s) * 1000, "values": values}

    def add(self, sample: dict, ts: float) -> dict | None:
        """Thêm 1 mẫu."""
        w = self._window_of(ts)
        result = None
        if self._start is not None and w != self._start:
            result = self._close()
            self._accs = _new_accs()
        self._start = w
        for name in _FIELDS:
            self._accs[name].add(sample.get(name))
        return result


if __name__ == "__main__":
    # Tự kiểm tra nhanh: python aggregator.py
    agg = MinuteAggregator(window_s=60)
    outs = []
    for i in range(130):  # 130 mẫu, mỗi mẫu cách 1 s => phải đóng 2 cửa sổ
        sample = {"temperature": 28.0 + i * 0.01, "humidity": 60.0, "fan_state": i % 2 == 0}
        out = agg.add(sample, ts=1_700_000_000 + i)
        if out:
            print(out)
            outs.append(out)
    assert len(outs) == 2, outs
    first, second = outs[0]["values"], outs[1]["values"]
    assert first["samples"] == 40 and second["samples"] == 60
    assert first["temperature_max_1m"] < second["temperature_max_1m"]   # tăng dần
    assert first["temperature_max_1m"] == 28.39 and second["temperature_max_1m"] == 28.99
    assert first["fan_on_ratio_1m"] == 0.5 and second["fan_on_ratio_1m"] == 0.5
    assert first["humidity_avg_1m"] == 60.0
    assert outs[1]["ts"] - outs[0]["ts"] == 60_000 and outs[0]["ts"] % 60_000 == 0   # ms, mốc phút
    print("aggregator: tu kiem tra OK")
