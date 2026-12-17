"""ui_app.py — Giao diện gateway trên PC bằng Streamlit: trang nhà kính."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from html import escape

import streamlit as st

import config
from gh_scene import GH_SCENE_CSS
from node_client import NodeMClient
from storage import CsvStorage
from ui_greenhouse_view import GH_CSS, greenhouse_page

# Bảng màu lấy từ web_page.h để hai giao diện trông cùng một bộ.
INK, SOFT, TEAL, LINE, OFF = "#264653", "#4A6670", "#1F7A70", "#D3E9E8", "#A9B7BC"
WARN = "#C2410C"
# Khoảng thời gian -> số phút (None = cả ngày, CSV xoay theo ngày nên tối đa là hôm nay)
RANGES = {"30 phút": 30, "1 giờ": 60, "Cả ngày": None}
STALE_AFTER_S = 20                     # gateway ghi status mỗi 5 s

CSS = f"""<style>
.stApp{{background:#EAF6F6}}
header[data-testid="stHeader"]{{background:transparent}}
[data-testid="stMainBlockContainer"],.block-container{{max-width:1180px;padding-top:2.2rem}}
.gw,.gw *{{box-sizing:border-box;font-family:Nunito,"Segoe UI",system-ui,sans-serif;color:{INK}}}
.gw-top{{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:14px}}
.gw-hello{{font-size:15px;font-weight:700;color:{SOFT}}}
.gw h1{{margin:2px 0 0;padding:0;font-size:30px;font-weight:900;line-height:1.2}}
.gw-chip{{display:flex;align-items:center;gap:10px;padding:9px 16px;border-radius:999px;background:#fff;font-weight:800;box-shadow:0 4px 0 {LINE}}}
.gw-dot{{width:12px;height:12px;border-radius:50%;flex:none}}
.gw-grid{{display:grid;gap:16px}}
.gw-g3{{grid-template-columns:repeat(3,minmax(0,1fr))}}
.gw-g2{{grid-template-columns:repeat(2,minmax(0,1fr))}}
.gw-card{{background:#fff;border-radius:26px;padding:16px 20px;box-shadow:0 6px 0 {LINE}}}
.gw-muted{{font-size:14px;font-weight:700;color:{SOFT}}}
.gw-v{{font-size:21px;font-weight:900;margin-top:4px;display:flex;align-items:center;gap:9px;white-space:nowrap}}
.gw-hero{{padding:18px 22px;display:flex;flex-direction:column;gap:6px}}
.gw-bubble{{padding:13px 16px;border-radius:18px;font-size:16px;font-weight:700;line-height:1.45}}
.gw-foot{{font-size:13px;font-weight:700;color:{SOFT};display:flex;flex-wrap:wrap;gap:6px 16px}}
.gw-stale .gw-card{{filter:grayscale(1);opacity:.55}}
.gw-note{{font-size:14px;font-weight:700;min-height:20px}}
@media (max-width:760px){{.gw-g3,.gw-g2{{grid-template-columns:1fr}}}}
{GH_SCENE_CSS}
{GH_CSS}
</style>"""

st.set_page_config(page_title="Gateway - Nhà kính", layout="wide")
st.html(CSS)

node = NodeMClient()
storage = CsvStorage()


# ---------------------------------------------------------------- dữ liệu ---
def read_status() -> dict:
    try:
        return json.loads(config.STATUS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def status_age_s(status: dict) -> float | None:
    """Số giây kể từ lần gateway.py ghi status; None nếu không đọc được."""
    try:
        updated = datetime.strptime(status["updated"], "%Y-%m-%d %H:%M:%S")
    except (KeyError, TypeError, ValueError):
        return None
    return (datetime.now() - updated).total_seconds()


def fmt(v, unit: str) -> str:
    """Số -> chuỗi 1 chữ số thập phân; None (cảm biến lỗi) -> '--'."""
    return "--" if v is None else f"{float(v):.1f} {unit}".strip()


# --------------------------------------------------------------- HTML -------
def dot(color: str) -> str:
    return f'<span class="gw-dot" style="background:{color}"></span>'


def header_html(status: dict, stale: bool, hello: str = "Gateway · nhà kính thông minh",
                title: str = "Nhà kính đang thế nào?") -> str:
    if stale:
        chip = dot(OFF) + "<span>Gateway chưa chạy</span>"
    elif status.get("node_online") and status.get("cloud_connected"):
        chip = dot(TEAL) + "<span>Mọi kết nối ổn</span>"
    else:
        chip = dot(WARN) + "<span>Có kết nối bị mất</span>"
    return (f'<div class="gw gw-top"><div><div class="gw-hello">{escape(hello)}</div>'
            f'<h1>{escape(title)}</h1></div>'
            f'<div class="gw-chip">{chip}</div></div>')


def stat_card(label: str, value: str, icon: str = "", value_color: str = INK) -> str:
    return (f'<div class="gw-card"><div class="gw-muted">{escape(label)}</div>'
            f'<div class="gw-v">{icon}<span style="color:{value_color}">{escape(value)}</span>'
            '</div></div>')


def connection_html(status: dict, stale: bool) -> str:
    node_ok, cloud_ok = bool(status.get("node_online")), bool(status.get("cloud_connected"))
    queue = int(status.get("queue_len") or 0)
    cards = [
        stat_card("Node M", "online" if node_ok else "offline", dot(TEAL if node_ok else WARN)),
        stat_card("CoreIOT", "đã kết nối" if cloud_ok else "mất kết nối",
                  dot(TEAL if cloud_ok else WARN)),
        stat_card("Hàng đợi gửi bù", f"{queue} bản tin", dot(WARN if queue else TEAL),
                  WARN if queue else INK),
    ]
    return f'<div class="gw gw-grid gw-g3{" gw-stale" if stale else ""}">{"".join(cards)}</div>'


def footer_html(status: dict, sample: dict) -> str:
    items = [
        f"Cập nhật: {status.get('updated', '--')}",
        f"Firmware: {sample.get('fw_version', '--')}",
        f"Lần đọc Node M: {status.get('polls', 0)} (lỗi {status.get('poll_fail', 0)})",
        f"Phút đã gửi CoreIOT: {status.get('sent_minutes', 0)}",
    ]
    return '<div class="gw gw-foot">' + "".join(f"<span>{escape(str(i))}</span>" for i in items) + "</div>"


# ------------------------------------------------------------- biểu đồ ------
def styled(chart):
    return (chart.properties(height=260, background="transparent")
            .configure_view(stroke=None)
            .configure_axis(labelColor=SOFT, titleColor=SOFT, gridColor=LINE, domainColor=LINE,
                            labelFontWeight="bold")
            .configure_legend(labelColor=INK, titleColor=SOFT, orient="bottom"))


def recent_df():
    """CSV hôm nay lọc theo khoảng thời gian; lỗi đọc (gateway đang ghi lại header) -> rỗng."""
    import pandas as pd
    minutes = RANGES.get(st.session_state.get("range"), 60)
    try:
        df = storage.read_recent(None)
    except (OSError, ValueError, pd.errors.ParserError):
        return pd.DataFrame()
    if minutes is not None and not df.empty:
        df = df[df["ts"] >= datetime.now() - timedelta(minutes=minutes)]
    return df


# ------------------------------------------------------------ trang ---------
@st.fragment(run_every=5)
def live_panel():
    status = read_status()
    sample = status.get("last_sample") or {}
    age = status_age_s(status)
    stale = age is None or age > STALE_AFTER_S
    greenhouse_page(node=node, status=status, sample=sample, stale=stale,
                    header=header_html(status, stale),
                    connection=connection_html(status, stale), footer=footer_html(status, sample),
                    read_df=recent_df, style=styled, ranges=list(RANGES))


live_panel()
