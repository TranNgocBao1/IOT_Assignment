"""soil_alarms.py — Đổi raw cảm biến đất sang %, và tính 7 cảnh báo nhà kính có độ trễ khi xóa."""
from __future__ import annotations

from dataclasses import dataclass

HIGH_TEMP = "High temperature"
LOW_TEMP = "Low temperature"
HIGH_HUM = "High humidity"
LOW_HUM = "Low humidity"
DRY_SOIL = "Dry soil"
IRRIGATION_FAULT = "Irrigation fault"
SOIL_OFFLINE = "Soil sensor offline"

SEVERITY = {
    HIGH_TEMP: "CRITICAL",
    LOW_TEMP: "CRITICAL",
    HIGH_HUM: "MAJOR",
    LOW_HUM: "MAJOR",
    DRY_SOIL: "MAJOR",
    IRRIGATION_FAULT: "CRITICAL",
    SOIL_OFFLINE: "WARNING",
}


@dataclass(frozen=True)
class _Band:
    """Alarm theo ngưỡng: above=True nghĩa là báo khi giá trị VƯỢT LÊN."""
    name: str
    source: str        # "temp" | "hum" | "soil"
    above: bool
    raise_at: float
    clear_at: float


_BANDS = (
    _Band(HIGH_TEMP, "temp", True, 38.0, 36.0),
    _Band(LOW_TEMP, "temp", False, 12.0, 14.0),
    _Band(HIGH_HUM, "hum", True, 95.0, 90.0),
    _Band(LOW_HUM, "hum", False, 40.0, 45.0),
    _Band(DRY_SOIL, "soil", False, 20.0, 25.0),
)


def soil_pct(raw: int, raw_dry: int, raw_wet: int) -> float | None:
    """raw ADC -> % độ ẩm đất (0..100)."""
    if raw_dry == raw_wet:
        return None
    pct = 100.0 * (raw_dry - raw) / (raw_dry - raw_wet)
    return min(100.0, max(0.0, pct))


def _band_active(band: _Band, value: float | None, was_active: bool) -> bool:
    if value is None:
        return was_active
    if band.above:
        return value > band.raise_at or (was_active and value >= band.clear_at)
    return value < band.raise_at or (was_active and value <= band.clear_at)


def evaluate_alarms(
    temp: float | None,
    hum: float | None,
    soil: float | None,
    soil_online: bool,
    irrigation_fault: bool,
    active: frozenset[str] = frozenset(),
) -> frozenset[str]:
    """Tập alarm đang bật sau khi xét số đo mới."""
    values = {"temp": temp, "hum": hum, "soil": soil if soil_online else None}
    result = {
        band.name
        for band in _BANDS
        if _band_active(band, values[band.source], band.name in active)
    }
    if irrigation_fault:
        result.add(IRRIGATION_FAULT)
    if not soil_online:
        result.add(SOIL_OFFLINE)
    return frozenset(result)
