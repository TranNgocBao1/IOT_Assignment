"""ui_greenhouse.py — Phần trình bày chế độ NHÀ KÍNH của giao diện gateway (hàm thuần, test được)."""
from __future__ import annotations

import math
import time
from html import escape

import altair as alt

from gh_scene import DRY_SOIL_ALARM, ZONES, greenhouse_scene_html, soil_level
from greenhouse import params as ghp
from greenhouse import rules, soil_alarms

INK, SOFT, TEAL, LINE, OFF = "#264653", "#4A6670", "#1F7A70", "#D3E9E8", "#A9B7BC"
WARN, WATER, SOIL, RED = "#C2410C", "#5BB5D8", "#8D5A3B", "#DC2626"
NOTE_S = 8   # giữ thông báo kết quả lệnh 8 s qua các lần làm mới

_CLIMATE = ghp.ClimateParams()
_IRR = ghp.IrrigationParams()
DEFAULT_THRESHOLDS = {
    "temp_cold": _CLIMATE.temp_cold, "temp_warm": _CLIMATE.temp_warm, "temp_hot": _CLIMATE.temp_hot,
    "hum_low": _CLIMATE.hum_low, "hum_high": _CLIMATE.hum_high,
    "soil_dry": _IRR.soil_dry, "soil_target": _IRR.soil_target,
    "pump_budget_s": _IRR.budget_ms / 1000, "auto_enabled": _CLIMATE.auto_enabled,
}
SEVERITY_ORDER = {"CRITICAL": 0, "MAJOR": 1, "WARNING": 2}
SEVERITY_COLOR = {"CRITICAL": RED, "MAJOR": WARN, "WARNING": "#B7791F"}
ALARM_TEXT = {
    soil_alarms.HIGH_TEMP: "Nhiệt độ quá cao", soil_alarms.LOW_TEMP: "Nhiệt độ quá thấp",
    soil_alarms.HIGH_HUM: "Độ ẩm khí quá cao", soil_alarms.LOW_HUM: "Độ ẩm khí quá thấp",
    soil_alarms.DRY_SOIL: "Đất quá khô", soil_alarms.IRRIGATION_FAULT: "Lỗi tưới (bể cạn / bơm hỏng?)",
    soil_alarms.SOIL_OFFLINE: "Mất cảm biến đất (Node S)",
}
IRRIGATION_TEXT = {"IDLE": "Chờ", "PUMPING": "Đang bơm", "SOAKING": "Chờ nước ngấm",
                   "RESTING": "Nghỉ", "FAULT": "LỖI", "MANUAL": "Bơm tay"}
SOURCE_TEXT = {"cloud": "CoreIOT", "local_fallback": "Tự chạy tại chỗ (mất CoreIOT)"}
ZONE_ACTION = {
    "cold": "bật sưởi, đóng mái, tắt quạt",
    "hot": "mở mái và bật quạt",
    "dry": "đóng mái, tắt quạt để giữ ẩm",
    "humid": "mở mái và bật quạt cho thoáng",
    "warm": "mở mái",
    "normal": "đóng mái, tắt quạt và sưởi",
}


# ---------------------------------------------------------------- dữ liệu ---
def thresholds_of(sample: dict) -> dict:
    """Ngưỡng hiện tại từ sample["thresholds"]; key thiếu, sai kiểu hay NaN thì dùng mặc định."""
    raw = sample.get("thresholds") if isinstance(sample.get("thresholds"), dict) else {}
    out = dict(DEFAULT_THRESHOLDS)
    for key, default in DEFAULT_THRESHOLDS.items():
        value = raw.get(key)
        if isinstance(default, bool):
            out[key] = value if isinstance(value, bool) else default
        elif isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            out[key] = float(value)
    return out


def fmt(v, unit: str) -> str:
    try:
        return f"{float(v):.1f} {unit}".strip()
    except (TypeError, ValueError):
        return "--"


def alarm_items(alarms) -> list[tuple[str, str, str]]:
    """Danh sách alarm -> [(tên, chữ tiếng Việt, mức)], nặng nhất trước."""
    if not isinstance(alarms, (list, tuple)):
        return []
    items = {str(a) for a in alarms if a}
    rows = [(a, ALARM_TEXT.get(a, a), soil_alarms.SEVERITY.get(a, "WARNING")) for a in items]
    return sorted(rows, key=lambda r: (SEVERITY_ORDER.get(r[2], 9), r[0]))


def has_critical(alarms) -> bool:
    return any(sev == "CRITICAL" for _, _, sev in alarm_items(alarms))


def can_resume(sample: dict) -> bool:
    return sample.get("irrigation_state") == "FAULT" or sample.get("irrigation_fault") is True


def is_pumping(sample: dict) -> bool:
    return sample.get("pump_state") is True


def greenhouse_message(sample: dict, stale: bool) -> str:
    """Một câu tóm tắt tình trạng nhà kính và việc hệ thống đang làm."""
    if stale:
        return "Gateway chưa chạy hoặc mất Node M: số liệu dưới đây là số cũ."
    t, th = sample.get("temperature"), thresholds_of(sample)
    zone = sample.get("climate_zone")
    if t is None:
        parts = ["Cảm biến DHT20 chưa đọc được: sưởi bị khóa, mái và quạt giữ nguyên."]
    elif not th["auto_enabled"]:
        parts = [f"Nhà kính {fmt(t, '°C')}. Đang tắt Tự động: thiết bị chỉ đổi khi bạn bấm."]
    elif zone in ZONE_ACTION:
        head = f"Nhà kính {fmt(t, '°C')}, {ZONES[zone][1].lower()}"
        if _devices_match(sample, zone):
            parts = [f"{head}: hệ thống đã {ZONE_ACTION[zone]}."]
        else:   # vừa bấm tay, đang khóa đổi 2 s hoặc lệnh chưa tới Node M
            parts = [f"{head}: hệ thống sẽ {ZONE_ACTION[zone]} (đang chờ thiết bị đổi hoặc lệnh tay vừa gửi)."]
    else:
        parts = [f"Nhà kính {fmt(t, '°C')}."]
    state = sample.get("irrigation_state")
    if state == "FAULT":
        parts.append("Lỗi tưới: bơm đủ xung mà đất không ẩm lên. Kiểm tra bể nước rồi bấm Cho tưới lại.")
    elif state in ("PUMPING", "MANUAL"):
        parts.append("Đang bơm nước.")
    elif state == "SOAKING":
        parts.append("Đang chờ nước ngấm rồi đo lại.")
    if sample.get("soil_link") is False:
        parts.append("Mất tín hiệu cảm biến đất: tự tưới tạm dừng, bơm tay vẫn dùng được.")
    if sample.get("control_source") == "local_fallback":
        parts.append("Node M mất CoreIOT nên đang tự điều khiển theo ngưỡng cuối nhận được.")
    return " ".join(parts)


def _devices_match(sample: dict, zone: str) -> bool:
    """Trạng thái thật của mái/quạt/sưởi đã đúng với vùng khí hậu chưa."""
    want = rules._ZONE_ACTION.get(zone)
    if want is None:
        return True
    return all(sample.get(f"{k}_state") is getattr(want, k) for k in ("roof", "fan", "heater"))


def command_note(note: dict | None, now: float | None = None) -> tuple[str, str] | None:
    """Kết quả lần bấm gần nhất -> (màu, chữ), giữ NOTE_S giây."""
    if not note:
        return None
    now = time.time() if now is None else now
    if now - note.get("at", 0) > NOTE_S:
        return None
    result = note.get("result") or {}
    if result.get("ok"):
        return TEAL, f"Đã {note.get('what', 'gửi lệnh')}."
    return WARN, f"Không {note.get('what', 'gửi lệnh')} được: {result.get('error') or 'Node M không phản hồi'}."


# --------------------------------------------------------------- HTML -------
def dot(color: str) -> str:
    return f'<span class="gw-dot" style="background:{color}"></span>'


def card(label: str, value: str, icon: str = "", color: str = INK) -> str:
    return (f'<div class="gw-card"><div class="gw-muted">{escape(label)}</div>'
            f'<div class="gw-v">{icon}<span style="color:{color}">{escape(value)}</span></div></div>')


def scene_for(sample: dict, stale: bool) -> str:
    th = thresholds_of(sample)
    soil, link = sample.get("soil_moisture"), sample.get("soil_link")
    return greenhouse_scene_html(
        zone=str(sample.get("climate_zone") or "no_temp"),
        temp_text=fmt(sample.get("temperature"), "°C").replace(" ", ""),
        soil_text="--" if link is False else fmt(soil, "%").replace(" ", ""),
        soil_lv=soil_level(soil, link, th["soil_dry"], th["soil_target"]),
        roof=sample.get("roof_state") is True, fan=sample.get("fan_state") is True,
        heater=sample.get("heater_state") is True, pump=is_pumping(sample),
        critical=(not stale) and has_critical(sample.get("alarms")))


def hero_html(sample: dict, stale: bool) -> str:
    bubble = "#FDE2E2" if (not stale and has_critical(sample.get("alarms"))) else "#E3F4FF"
    return (f'<div class="gw{" gw-stale" if stale else ""}"><div class="gw-card gw-hero">'
            f'{scene_for(sample, stale)}<div class="gw-bubble" style="background:{bubble}">'
            f'{escape(greenhouse_message(sample, stale))}</div></div></div>')


def device_cards_html(sample: dict, stale: bool) -> str:
    def state(key: str, on: str, off: str) -> tuple[str, str]:
        v = sample.get(key)
        return ("--", OFF) if v is None else ((on, TEAL) if v else (off, OFF))

    rows = [("Cửa mái", *state("roof_state", "Mở", "Đóng")), ("Quạt", *state("fan_state", "Chạy", "Tắt")),
            ("Sưởi", *state("heater_state", "Bật", "Tắt")), ("Bơm", *state("pump_state", "Đang bơm", "Tắt"))]
    cards = "".join(card(label, text, dot(color)) for label, text, color in rows)
    return f'<div class="gw gw-grid gw-g2{" gw-stale" if stale else ""}">{cards}</div>'


def measure_cards_html(sample: dict, stale: bool) -> str:
    link = sample.get("soil_link")
    irr = sample.get("irrigation_state")
    source = sample.get("control_source")
    cards = [
        card("Độ ẩm khí", fmt(sample.get("humidity"), "%")),
        card("Độ ẩm đất", "mất Node S" if link is False else fmt(sample.get("soil_moisture"), "%"),
             dot(WARN if link is False else SOIL), WARN if link is False else INK),
        card("Tưới", IRRIGATION_TEXT.get(irr, str(irr or "--")), dot(RED if irr == "FAULT" else TEAL),
             RED if irr == "FAULT" else INK),
        card("Điều khiển", SOURCE_TEXT.get(source, str(source or "--")),
             dot(WARN if source == "local_fallback" else TEAL)),
    ]
    return f'<div class="gw gw-grid gw-g2{" gw-stale" if stale else ""}">{"".join(cards)}</div>'


def alarms_html(alarms, stale: bool) -> str:
    items = alarm_items(alarms)
    if not items:
        body = f'<div class="gw-v">{dot(TEAL)}<span>Không có cảnh báo</span></div>'
    else:
        body = "".join(
            f'<div class="gw-v" style="font-size:17px">{dot(SEVERITY_COLOR.get(sev, WARN))}'
            f'<span>{escape(text)}</span><span class="gw-muted">{escape(sev)}</span></div>'
            for _, text, sev in items)
    return (f'<div class="gw{" gw-stale" if stale else ""}"><div class="gw-card">'
            f'<div class="gw-muted">Cảnh báo ({len(items)})</div>{body}</div></div>')


def pump_budget_html(used_s, budget_s: float, stale: bool) -> str:
    """Thanh ngân sách bơm 24 h."""
    try:
        used = max(0.0, float(used_s))
    except (TypeError, ValueError):
        used = None
    budget = budget_s if budget_s > 0 else DEFAULT_THRESHOLDS["pump_budget_s"]
    pct = 0.0 if used is None else min(100.0, used / budget * 100)
    color = RED if pct > 80 else WATER
    text = "--" if used is None else f"{used:.0f} / {budget:.0f} s"
    return (f'<div class="gw{" gw-stale" if stale else ""}"><div class="gw-card">'
            f'<div class="gw-muted">Bơm trong 24 giờ (giới hạn chống bơm khô)</div>'
            f'<div class="gw-v">{escape(text)}</div>'
            f'<div style="height:14px;border-radius:999px;background:{LINE};margin-top:8px">'
            f'<div class="gh-budget" style="width:{pct:.0f}%;height:100%;border-radius:999px;background:{color}">'
            '</div></div></div></div>')


# ------------------------------------------------------------- biểu đồ ------
def line_chart(df, column: str, title: str, color: str, rules: list[tuple[float, str, str]],
               domain: tuple[float, float] | None = None):
    """Đường số đo + các vạch ngưỡng (giá trị, nhãn, màu)."""
    scale = alt.Scale(domain=list(domain)) if domain else alt.Scale(zero=False)
    line = alt.Chart(df).mark_line(color=color, strokeWidth=3).encode(
        x=alt.X("ts:T", title=None),
        y=alt.Y(f"{column}:Q", title=title, scale=scale),
        tooltip=[alt.Tooltip("ts:T", title="Lúc", format="%H:%M:%S"),
                 alt.Tooltip(f"{column}:Q", title=title, format=".1f")],
    )
    if not rules:
        return line
    marks = alt.Chart(alt.Data(values=[{"y": y, "nguong": lbl} for y, lbl, _ in rules])).mark_rule(
        strokeDash=[6, 4], strokeWidth=2).encode(
        y="y:Q", color=alt.Color("nguong:N", title=None, sort=None,
                                 scale=alt.Scale(range=[c for _, _, c in rules])))
    return line + marks


def chart_specs(th: dict) -> list[tuple[str, str, str, str, list, tuple | None]]:
    """(cột CSV, tiêu đề, đơn vị, màu, vạch ngưỡng, miền trục) cho 3 biểu đồ nhà kính."""
    return [
        ("temperature", "Nhiệt độ", "°C", TEAL,
         [(th["temp_cold"], f"Sưởi < {th['temp_cold']:g}", "#1D6FA3"),
          (th["temp_hot"], f"Quạt > {th['temp_hot']:g}", WARN)], None),
        ("humidity", "Độ ẩm khí", "%", WATER,
         [(th["hum_low"], f"Khô < {th['hum_low']:g}", "#B7791F"),
          (th["hum_high"], f"Ẩm cao > {th['hum_high']:g}", "#1D6FA3")], (0, 100)),
        ("soil_moisture", "Độ ẩm đất", "%", SOIL,
         [(th["soil_dry"], f"Tưới < {th['soil_dry']:g}", WARN),
          (th["soil_target"], f"Đủ ≥ {th['soil_target']:g}", TEAL),
          (DRY_SOIL_ALARM, f"Cảnh báo < {DRY_SOIL_ALARM:g}", RED)], (0, 100)),
    ]
