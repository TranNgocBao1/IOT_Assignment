"""Test tumbling window 1 phút (aggregator.py)."""
from aggregator import MinuteAggregator

T0 = 1_700_000_040  # chia hết cho 60 => đầu một cửa sổ


def feed(agg, samples, start=T0, step=5):
    outs = []
    for i, s in enumerate(samples):
        out = agg.add(s, start + i * step)
        if out:
            outs.append(out)
    return outs


def test_window_closes_only_when_next_window_starts():
    agg = MinuteAggregator(window_s=60)
    # 12 mẫu x 5 s = đúng 1 phút: chưa có mẫu của phút sau nên chưa đóng
    outs = feed(agg, [{"temperature": 30, "humidity": 60, "fan_state": True}] * 12)
    assert outs == []
    out = agg.add({"temperature": 30}, T0 + 60)
    assert out is not None and out["values"]["samples"] == 12


def test_avg_max_ratio_and_ms_timestamp():
    agg = MinuteAggregator(window_s=60)
    samples = [
        {"temperature": 28.0, "humidity": 50.0, "fan_state": True},
        {"temperature": 30.0, "humidity": 70.0, "fan_state": False},
        {"temperature": 29.0, "humidity": 60.0, "fan_state": True},
        {"temperature": 31.0, "humidity": 60.0, "fan_state": True},
    ]
    feed(agg, samples)
    out = agg.add({"temperature": 0}, T0 + 60)
    v = out["values"]
    assert v["temperature_avg_1m"] == 29.5
    assert v["temperature_max_1m"] == 31.0
    assert v["humidity_avg_1m"] == 60.0
    assert v["fan_on_ratio_1m"] == 0.75   # 3/4 mẫu quạt bật
    assert v["samples"] == 4
    assert out["ts"] == (T0 + 60) * 1000    # cuối cửa sổ, mili-giây


def test_none_values_are_skipped():
    agg = MinuteAggregator(window_s=60)
    feed(agg, [
        {"temperature": None, "humidity": None, "fan_state": True},   # cảm biến lỗi
        {"temperature": 30.0, "humidity": 60.0, "fan_state": True},
    ])
    v = agg.add({"temperature": 1}, T0 + 60)["values"]
    assert v["samples"] == 1 and v["temperature_avg_1m"] == 30.0
    assert v["fan_on_ratio_1m"] == 1.0   # fan_state vẫn đếm cả 2 mẫu


def test_window_without_temperature_is_dropped():
    agg = MinuteAggregator(window_s=60)
    feed(agg, [{"temperature": None, "humidity": 60, "fan_state": True}] * 3)
    assert agg.add({"temperature": 30}, T0 + 60) is None


def test_gap_longer_than_window_closes_old_window():
    agg = MinuteAggregator(window_s=60)
    agg.add({"temperature": 30}, T0)
    out = agg.add({"temperature": 31}, T0 + 600)   # gateway dừng 10 phút
    assert out["ts"] == (T0 + 60) * 1000 and out["values"]["samples"] == 1
