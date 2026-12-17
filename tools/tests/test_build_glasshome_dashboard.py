"""Test tools/build_glasshome_dashboard.py (dashboard nhà kính; không cần mạng / CoreIOT)."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("build_glasshome_dashboard", TOOLS / "build_glasshome_dashboard.py")
gd = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = gd
_spec.loader.exec_module(gd)

KNOWN_FQN = {
    "system.cards.value_card": "latest",
    "system.single_switch": "rpc",
    "system.time_series_chart": "timeseries",
    "system.alarm_widgets.alarms_table": "alarm",
    "system.cards.entities_table": "latest",
    "system.input_widgets.update_multiple_attributes": "latest",
}
# 14 shared attribute của docs/interfaces.md (mục "Shared attributes (14 key)")
CONTRACT_ATTRS = {"temp_cold", "temp_warm", "temp_hot", "hum_high", "hum_low", "hyst_temp", "hyst_hum",
                  "soil_dry", "soil_target", "pump_pulse_s", "pump_soak_s", "pump_max_pulses",
                  "pump_budget_s", "auto_enabled"}


@pytest.fixture(scope="module")
def dash():
    return gd.build_dashboard()


def _widgets(dash):
    return dash["configuration"]["widgets"]


def _by_title(dash):
    return {w["config"]["title"]: w["config"] for w in _widgets(dash).values()}


def _keys(dash):
    return {k["name"] for w in _widgets(dash).values()
            for ds in w["config"].get("datasources", []) for k in ds["dataKeys"] + ds.get("latestDataKeys", [])}


def test_top_level_and_distinct_from_room(dash):
    assert dash["title"] == dash["name"] == "Glass home"
    room = gd.base.build_dashboard()
    assert dash["title"] != room["title"]
    assert not set(_widgets(dash)) & set(room["configuration"]["widgets"])


def test_widget_types_known(dash):
    for wid, w in _widgets(dash).items():
        assert w["id"] == wid
        assert KNOWN_FQN.get(w["typeFullFqn"]) == w["type"], w["typeFullFqn"]


def test_layout_no_overlap(dash):
    layout = dash["configuration"]["states"]["default"]["layouts"]["main"]
    assert set(layout["widgets"]) == set(_widgets(dash))
    cells = set()
    for pos in layout["widgets"].values():
        assert pos["col"] + pos["sizeX"] <= layout["gridSettings"]["columns"]
        for r in range(pos["row"], pos["row"] + pos["sizeY"]):
            for c in range(pos["col"], pos["col"] + pos["sizeX"]):
                assert (r, c) not in cells, f"chồng nhau tại {(r, c)}"
                cells.add((r, c))


def test_alias_references_exist(dash):
    aliases = set(dash["configuration"]["entityAliases"])
    for w in _widgets(dash).values():
        cfg = w["config"]
        refs = [ds["entityAliasId"] for ds in cfg.get("datasources", [])]
        for field in ("alarmSource", "targetDevice"):
            if field in cfg:
                refs.append(cfg[field]["entityAliasId"])
        assert refs and set(refs) <= aliases, cfg["title"]


def test_telemetry_keys_match_contract(dash):
    assert {"temperature", "humidity", "soil_moisture", "pump_used_24h_s", "irrigation_state",
            "control_source", "soil_link", "irrigation_fault", "soil_moisture_avg_1m",
            "soil_moisture_min_1m"} <= _keys(dash)
    assert "occupied" not in _keys(dash)


@pytest.mark.parametrize("title, device", [("Quạt", "fan"), ("Cửa mái", "roof"),
                                           ("Sưởi", "heater"), ("Bơm (1 xung)", "pump")])
def test_climate_switch_rpc(dash, title, device):
    s = _by_title(dash)[title]["settings"]
    assert s["initialState"]["action"] == "GET_TIME_SERIES"
    assert s["initialState"]["getTimeSeries"]["key"] == f"{device}_state"
    assert s["disabledState"]["action"] == "DO_NOTHING"
    for state in ("onUpdateState", "offUpdateState"):
        rpc = s[state]
        assert rpc["action"] == "EXECUTE_RPC" and rpc["executeRpc"]["method"] == "setClimate"
        assert rpc["executeRpc"]["requestTimeout"] >= 5000
        assert rpc["valueToData"]["type"] == "FUNCTION"
        assert rpc["valueToData"]["valueToDataFunction"] == f"return {{'{device}': value}};"


def test_resume_switch(dash):
    s = _by_title(dash)["Lỗi tưới (gạt tắt = cho tưới lại)"]["settings"]
    assert s["initialState"]["getTimeSeries"]["key"] == "irrigation_fault"
    assert s["offUpdateState"]["executeRpc"]["method"] == "resumeIrrigation"
    dis = s["disabledState"]
    assert dis["action"] == "GET_TIME_SERIES" and dis["getTimeSeries"]["key"] == "irrigation_fault"
    body = dis["dataToValue"]["dataToValueFunction"]
    js = body.replace("return ", "").rstrip(";").replace("===", "==").replace("!", "not ")
    js = js.replace("||", "or").replace("== true", "== True")
    for data, disabled in ((True, False), ("true", False), (False, True), ("false", True), (None, True)):
        assert eval(js, {}, {"data": data}) is disabled   # noqa: S307 — biểu thức do tool sinh


def test_switch_settings_complete(dash):
    for title in ("Quạt", "Cửa mái", "Sưởi", "Bơm (1 xung)", "Lỗi tưới (gạt tắt = cho tưới lại)"):
        s = _by_title(dash)[title]["settings"]
        for state in ("initialState", "disabledState"):
            assert {"action", "defaultValue", "getAttribute", "getTimeSeries",
                    "getAlarmStatus", "dataToValue"} <= set(s[state])
        for state in ("onUpdateState", "offUpdateState"):
            assert {"action", "executeRpc", "setAttribute", "putTimeSeries", "valueToData"} <= set(s[state])


def test_threshold_form_has_all_14_shared_attrs(dash):
    form = next(c for t, c in _by_title(dash).items() if t.startswith("Ngưỡng"))
    keys = form["datasources"][0]["dataKeys"]
    assert {k["name"] for k in keys} == CONTRACT_ATTRS and len(keys) == 14
    assert all(k["settings"]["dataKeyType"] == "shared" for k in keys)
    types = {k["name"]: k["settings"]["dataKeyValueType"] for k in keys}
    assert types["auto_enabled"] == "booleanSwitch" and types["pump_max_pulses"] == "integer"


def test_alarm_table_lists_all_states(dash):
    cfg = _by_title(dash)["Cảnh báo nhà kính (7 loại)"]
    assert cfg["alarmFilterConfig"]["statusList"] == [] and cfg["alarmFilterConfig"]["typeList"] == []


def test_alarm_names_match_chain():
    """Tên 7 alarm trong tool khớp chain glass-home (nguồn: soil_alarms._BANDS qua build_glasshome_json)."""
    chain = json.loads((TOOLS.parent / "coreiot" / "rulechain" / "glass-home.json").read_text(encoding="utf-8"))
    text = json.dumps(chain)
    for name in gd.ALARM_TYPES:
        assert name in text


def test_text_postprocessing_is_plain_js(dash):
    for k in (k for w in _widgets(dash).values() for ds in w["config"].get("datasources", [])
              for k in ds["dataKeys"] if k.get("usePostProcessing")):
        body = k["postFuncBody"]
        assert "{" not in body and "}" not in body and body.count("'") % 2 == 0
        assert re.search(r"return [^;]+;$", body)


def test_24h_chart_aggregates(dash):
    cfg = _by_title(dash)["Nhiệt độ, ẩm khí, ẩm đất (24 giờ)"]
    assert cfg["timewindow"]["realtime"]["timewindowMs"] == gd.DAY_MS
    assert cfg["timewindow"]["aggregation"]["type"] == "AVG"
    assert _by_title(dash)["Nhiệt độ, ẩm khí, ẩm đất (1 giờ)"]["timewindow"]["aggregation"]["type"] == "NONE"


def test_no_secrets_and_deterministic(dash):
    text = gd.render()
    for bad in ("tenantId", "accessToken", "password", "deviceId", "customerId"):
        assert bad not in text
    assert text == gd.render()


def test_room_dashboard_untouched():
    assert gd.base.main(["--check"]) == 0


def test_generated_file_up_to_date():
    assert gd.main(["--check"]) == 0
