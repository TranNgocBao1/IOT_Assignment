"""Test giao diện nhà kính: gh_scene.py (cảnh SVG) và ui_greenhouse.py (hàm thuần)."""
import base64
import re

import pandas as pd
import pytest

import gh_scene
import ui_greenhouse as ug

SAMPLE = {
    "temperature": 33.2, "humidity": 70.0, "fan_state": True, "roof_state": True, "heater_state": False,
    "pump_state": False, "soil_moisture": 45.0, "soil_link": True, "irrigation_state": "IDLE",
    "irrigation_fault": False, "pump_used_24h_s": 10.0, "control_source": "cloud", "alarms": [],
    "climate_zone": "hot", "thresholds": {"temp_cold": 18, "temp_hot": 32, "soil_dry": 35,
                                          "soil_target": 60, "pump_budget_s": 120, "auto_enabled": True},
}


def decoded(html: str) -> str:
    svgs = [base64.b64decode(d).decode("utf-8")
            for d in re.findall(r'data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)', html)]
    return html + "".join(svgs)


def scene(**over):
    return decoded(ug.scene_for({**SAMPLE, **over}, stale=False))


# --------------------------------------------------------------- cảnh ------
def test_roof_open_and_closed():
    assert "roof-open" in scene(roof_state=True) and "roof-closed" not in scene(roof_state=True)
    assert "roof-closed" in scene(roof_state=False) and "roof-open" not in scene(roof_state=False)


def test_fan_spins_only_when_on():
    assert 'class="gh-fan run"' in scene(fan_state=True)
    assert 'class="gh-fan"' in scene(fan_state=False)


def test_heater_glows_only_when_on():
    on, off = scene(heater_state=True), scene(heater_state=False)
    assert gh_scene.HEATER_ON in on and 'class="coil"' in on
    assert gh_scene.HEATER_ON not in off


def test_drops_only_when_pumping():
    assert "gh-drops" in scene(pump_state=True)
    assert "gh-drops" not in scene(pump_state=False)


@pytest.mark.parametrize("soil, link, level", [
    (19.9, True, "dry"), (20, True, "low"), (34.9, True, "low"), (35, True, "ok"),
    (59.9, True, "ok"), (60, True, "wet"), (None, True, "unknown"), (50, False, "unknown"),
    ("x", True, "unknown"),
])
def test_soil_level(soil, link, level):
    assert gh_scene.soil_level(soil, link, 35, 60) == level


def test_soil_color_in_scene():
    assert gh_scene.SOIL_COLORS["dry"] in scene(soil_moisture=10)
    assert gh_scene.SOIL_COLORS["unknown"] in scene(soil_link=False, soil_moisture=None)


def test_critical_alarm_flashes_but_not_when_stale():
    s = {**SAMPLE, "alarms": ["High temperature"]}
    assert "gw-alarm" in ug.scene_for(s, stale=False)
    assert "gw-alarm" not in ug.scene_for(s, stale=True)
    assert "gw-alarm" not in ug.scene_for({**SAMPLE, "alarms": ["Soil sensor offline"]}, stale=False)


def test_unknown_zone_falls_back():
    assert gh_scene.ZONES["no_temp"][0] in scene(climate_zone="weird")


# -------------------------------------------------------------- dữ liệu ----
def test_scene_css_has_shared_alarm_and_spin_rules():
    assert ".gw-alarm{" in gh_scene.GH_SCENE_CSS
    assert "@keyframes gwspin" in gh_scene.GH_SCENE_CSS
    assert ".gw-badge{" in gh_scene.GH_SCENE_CSS


def test_thresholds_fall_back_on_bad_values():
    th = ug.thresholds_of({"thresholds": {"temp_hot": "x", "temp_cold": float("nan"),
                                          "soil_dry": 30, "auto_enabled": "yes"}})
    assert th["temp_hot"] == ug.DEFAULT_THRESHOLDS["temp_hot"]
    assert th["temp_cold"] == ug.DEFAULT_THRESHOLDS["temp_cold"]
    assert th["soil_dry"] == 30.0 and th["auto_enabled"] is True
    assert ug.thresholds_of({"thresholds": None}) == ug.DEFAULT_THRESHOLDS


def test_alarm_items_sorted_by_severity_and_unknown_kept():
    items = ug.alarm_items(["Soil sensor offline", "Dry soil", "High temperature", "Weird"])
    assert [sev for _, _, sev in items] == ["CRITICAL", "MAJOR", "WARNING", "WARNING"]
    assert ("Weird", "Weird", "WARNING") in items
    assert ug.alarm_items(None) == [] and ug.alarm_items("High temperature") == []


def test_alarms_html_empty_and_escaped():
    assert "Không có cảnh báo" in ug.alarms_html([], stale=False)
    html = ug.alarms_html(["<script>x</script>"], stale=False)
    assert "<script>" not in html and "&lt;script&gt;" in html


@pytest.mark.parametrize("used, pct, red", [(0, 0, False), (96, 80, False), (97, 81, True),
                                            (130, 100, True), (None, 0, False)])
def test_pump_budget_bar(used, pct, red):
    html = ug.pump_budget_html(used, 120, stale=False)
    assert f"width:{pct}%" in html
    assert (ug.RED in html) is red


def test_can_resume_only_in_fault():
    assert ug.can_resume({"irrigation_state": "FAULT"})
    assert ug.can_resume({"irrigation_fault": True})
    assert not ug.can_resume({"irrigation_state": "IDLE", "irrigation_fault": False})


@pytest.mark.parametrize("over, stale, text", [
    ({}, True, "số cũ"),
    ({"temperature": None}, False, "DHT20"),
    ({}, False, "mở mái và bật quạt"),
    ({"thresholds": {"auto_enabled": False}}, False, "Tự động"),
    ({"irrigation_state": "FAULT"}, False, "Cho tưới lại"),
    ({"soil_link": False}, False, "Mất tín hiệu cảm biến đất"),
    ({"control_source": "local_fallback"}, False, "mất CoreIOT"),
    ({"irrigation_state": "SOAKING"}, False, "ngấm"),
])
def test_greenhouse_message(over, stale, text):
    assert text in ug.greenhouse_message({**SAMPLE, **over}, stale)


def test_command_note():
    ok = {"what": "mở mái", "result": {"ok": True}, "at": 100.0}
    assert ug.command_note(ok, now=101)[1] == "Đã mở mái."
    assert ug.command_note(ok, now=100 + ug.NOTE_S + 1) is None
    bad = {"what": "bơm 1 xung", "result": {"ok": False, "error": "het ngan sach bom 24 h"}, "at": 0}
    color, text = ug.command_note(bad, now=1)
    assert color == ug.WARN and "het ngan sach" in text
    assert ug.command_note(None) is None


def test_cards_escape_and_missing_values():
    html = ug.measure_cards_html({"control_source": "<b>x</b>", "irrigation_state": None}, stale=True)
    assert "<b>x</b>" not in html and "gw-stale" in html
    devices = ug.device_cards_html({}, stale=False)
    assert devices.count("--") == 4


def test_chart_specs_follow_thresholds():
    specs = ug.chart_specs(ug.thresholds_of(SAMPLE))
    assert [s[0] for s in specs] == ["temperature", "humidity", "soil_moisture"]
    soil_rules = {lbl.split()[0]: y for y, lbl, _ in specs[2][4]}
    assert soil_rules["Tưới"] == 35 and soil_rules["Đủ"] == 60


def test_line_chart_builds_spec():
    df = pd.DataFrame({"ts": pd.date_range("2026-12-09", periods=3, freq="5s"), "soil_moisture": [30, 31, 32]})
    for column, _title, unit, color, rules, domain in ug.chart_specs(ug.DEFAULT_THRESHOLDS)[2:]:
        spec = ug.line_chart(df, column, unit, color, rules, domain).to_dict()
        assert spec["layer"][0]["encoding"]["y"]["scale"]["domain"] == [0, 100]


def test_message_says_pending_when_devices_differ_from_zone():
    done = ug.greenhouse_message(SAMPLE, stale=False)                       # hot, mái mở + quạt chạy
    assert "đã mở mái và bật quạt" in done
    pending = ug.greenhouse_message({**SAMPLE, "roof_state": False}, stale=False)   # vừa bấm Đóng mái
    assert "sẽ mở mái và bật quạt" in pending and "đang chờ" in pending


def test_dry_soil_threshold_follows_alarm_table():
    from greenhouse import soil_alarms
    band = next(b for b in soil_alarms._BANDS if b.name == soil_alarms.DRY_SOIL)
    assert gh_scene.DRY_SOIL_ALARM == ug.DRY_SOIL_ALARM == band.raise_at
    assert gh_scene.soil_level(band.raise_at - 0.1, True) == "dry"
