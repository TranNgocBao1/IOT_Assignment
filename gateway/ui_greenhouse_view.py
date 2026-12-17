"""ui_greenhouse_view.py — Trang NHÀ KÍNH của giao diện gateway (phần có Streamlit)."""
from __future__ import annotations

import time
from html import escape
from typing import Callable

import pandas as pd
import streamlit as st

import ui_greenhouse as ug

PUMP_COOLDOWN_S = 6
DEVICES = (  # (key, tên, chữ bật, chữ tắt, icon bật, icon tắt)
    ("roof", "cửa mái", "Mở mái", "Đóng mái", ":material/roofing:", ":material/home:"),
    ("fan", "quạt", "Bật quạt", "Tắt quạt", ":material/mode_fan:", ":material/mode_fan_off:"),
    ("heater", "sưởi", "Bật sưởi", "Tắt sưởi", ":material/heat:", ":material/ac_unit:"),
)
# CSS riêng (không thẻ <style>): ui_app.py ghép vào CSS chung một lần, không chèn lại mỗi 5 s.
GH_CSS = """
.st-key-ghbox,.st-key-gh_chart_temperature,.st-key-gh_chart_humidity,.st-key-gh_chart_soil_moisture
{background:#fff;border-radius:26px;padding:18px 22px;box-shadow:0 6px 0 #D3E9E8}
.st-key-ghbox button[kind="primary"]{background:#1F7A70;border-color:#1F7A70}
"""


def _run(what: str, call: Callable[[], dict]) -> None:
    """Gọi Node M, lưu kết quả để hiện NOTE_S giây."""
    try:
        result = call()
    except Exception as exc:   # noqa: BLE001 — giao diện phải sống dù client lỗi bất ngờ
        result = {"ok": False, "error": f"loi gateway: {exc}"}
    st.session_state["gh_note"] = {"what": what, "result": result, "at": time.time()}
    # Vẽ lại ngay: thông báo, khóa nút bơm hiện liền (không đợi nhịp làm mới 5 s).
    st.rerun(scope="fragment")


def _pump_locked(sample: dict) -> bool:
    last = st.session_state.get("gh_pump_at", 0.0)
    return ug.is_pumping(sample) or time.time() - last < PUMP_COOLDOWN_S


def control_panel(node, sample: dict, stale: bool) -> None:
    with st.container(key="ghbox"):
        st.html('<div class="gw"><div class="gw-muted">Điều khiển tay '
                '(khi Tự động bật, RuleChain có thể đổi lại sau vài giây)</div></div>')
        for key, name, on_txt, off_txt, on_icon, off_icon in DEVICES:
            on_col, off_col = st.columns(2)
            if on_col.button(on_txt, icon=on_icon, type="primary", width="stretch",
                             disabled=stale, key=f"gh_{key}_on"):
                _run(on_txt.lower(), lambda k=key: node.set_climate(**{k: True}))
            if off_col.button(off_txt, icon=off_icon, width="stretch", disabled=stale, key=f"gh_{key}_off"):
                _run(off_txt.lower(), lambda k=key: node.set_climate(**{k: False}))
        pump_col, stop_col = st.columns(2)
        if pump_col.button("Bơm 1 xung", icon=":material/water_drop:", type="primary", width="stretch",
                           disabled=stale or _pump_locked(sample), key="gh_pump_on"):
            st.session_state["gh_pump_at"] = time.time()   # ghi trước khi gọi: chống bấm đúp
            _run("bơm 1 xung", lambda: node.set_climate(pump=True))
        if stop_col.button("Dừng bơm", icon=":material/block:", width="stretch",
                           disabled=stale, key="gh_pump_off"):
            _run("dừng bơm", lambda: node.set_climate(pump=False))
        if ug.can_resume(sample):
            if st.button("Cho tưới lại (đã kiểm tra bể nước)", icon=":material/restart_alt:",
                         width="stretch", disabled=stale, key="gh_resume"):
                _run("cho tưới lại", node.resume_irrigation)
        note = ug.command_note(st.session_state.get("gh_note"))
        if note:
            color, text = note
            st.html(f'<div class="gw gw-note" style="color:{color}">{escape(text)}</div>')


def charts(read_df: Callable[[], object], style: Callable, sample: dict) -> None:
    try:
        df = read_df()
    except (OSError, ValueError) as exc:   # vd. gateway đang ghi lại header CSV
        st.info(f"Chưa đọc được CSV: {exc}")
        return
    if df is None or df.empty:
        st.info("Chưa có dữ liệu CSV trong khoảng thời gian này.")
        return
    cols = st.columns(3)
    for col, (column, title, unit, color, rules, domain) in zip(cols, ug.chart_specs(ug.thresholds_of(sample))):
        with col, st.container(key=f"gh_chart_{column}"):
            st.markdown(f"**{title}**")
            if column not in df.columns or df[column].dropna().empty:
                st.caption("Chưa có số đo (firmware cũ hoặc mất cảm biến).")
                continue
            # CSV cũ có thể có ô rỗng/chuỗi: ép về số, ô lỗi thành NaN rồi bỏ
            data = df[["ts"]].assign(**{column: pd.to_numeric(df[column], errors="coerce")}).dropna()
            if data.empty:
                st.caption("Chưa có số đo hợp lệ.")
                continue
            st.altair_chart(style(ug.line_chart(data, column, unit, color, rules, domain)))


def greenhouse_page(*, node, status: dict, sample: dict, stale: bool, header: str, connection: str,
                    footer: str, read_df: Callable, style: Callable, ranges: list[str]) -> None:
    st.html(header)
    st.html(connection)
    left, right = st.columns([3, 2], gap="medium")
    with left:
        st.html(ug.hero_html(sample, stale))
    with right:
        control_panel(node, sample, stale)
        st.html(ug.device_cards_html(sample, stale))
    st.html(ug.measure_cards_html(sample, stale))
    a_col, b_col = st.columns(2)
    with a_col:
        st.html(ug.alarms_html(sample.get("alarms"), stale))
    with b_col:
        th = ug.thresholds_of(sample)
        st.html(ug.pump_budget_html(sample.get("pump_used_24h_s"), th["pump_budget_s"], stale))
    st.segmented_control("Khoảng thời gian", ranges, default="1 giờ", required=True, key="range")
    charts(read_df, style, sample)
    st.html(footer)
