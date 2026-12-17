"""Test cho tools/build_dashboard_json.py (không cần mạng, không cần CoreIOT)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("build_dashboard_json", TOOLS / "build_dashboard_json.py")
bdj = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bdj)

# Widget hệ thống có trong ThingsBoard 4.x (fqn lấy từ widget_types/*.json của repo ThingsBoard).
KNOWN_FQN = {
    "system.cards.value_card": "latest",
    "system.single_switch": "rpc",
    "system.time_series_chart": "timeseries",
    "system.alarm_widgets.alarms_table": "alarm",
    "system.cards.entities_table": "latest",
    "system.input_widgets.update_multiple_attributes": "latest",
}


@pytest.fixture(scope="module")
def dash():
    return bdj.build_dashboard()


def _widgets(dash):
    return dash["configuration"]["widgets"]


def _by_title(dash):
    return {w["config"]["title"]: w for w in _widgets(dash).values()}


def test_top_level_shape(dash):
    assert dash["title"] == dash["name"] == "Room climate"
    cfg = dash["configuration"]
    assert set(cfg) >= {"widgets", "states", "entityAliases", "timewindow", "settings", "filters"}
    assert cfg["states"]["default"]["root"] is True


def test_widget_types_known(dash):
    for wid, w in _widgets(dash).items():
        assert w["id"] == wid
        assert KNOWN_FQN.get(w["typeFullFqn"]) == w["type"], w["typeFullFqn"]


def test_layout_matches_widgets_and_no_overlap(dash):
    layout = dash["configuration"]["states"]["default"]["layouts"]["main"]
    cols = layout["gridSettings"]["columns"]
    assert set(layout["widgets"]) == set(_widgets(dash))
    cells = set()
    for wid, pos in layout["widgets"].items():
        assert pos["col"] + pos["sizeX"] <= cols
        for r in range(pos["row"], pos["row"] + pos["sizeY"]):
            for c in range(pos["col"], pos["col"] + pos["sizeX"]):
                assert (r, c) not in cells, f"widget chồng nhau tại {(r, c)}"
                cells.add((r, c))


def test_aliases_by_device_name(dash):
    aliases = dash["configuration"]["entityAliases"]
    names = {a["filter"]["entityNameFilter"] for a in aliases.values()}
    assert names == {"climate-node-m", "climate-gateway"}
    for aid, a in aliases.items():
        assert a["id"] == aid
        assert a["filter"]["type"] == "entityName" and a["filter"]["entityType"] == "DEVICE"


def test_every_alias_reference_exists(dash):
    aliases = set(dash["configuration"]["entityAliases"])
    for w in _widgets(dash).values():
        cfg = w["config"]
        refs = [ds["entityAliasId"] for ds in cfg.get("datasources", [])]
        if "alarmSource" in cfg:
            refs.append(cfg["alarmSource"]["entityAliasId"])
        if "targetDevice" in cfg:
            refs.append(cfg["targetDevice"]["entityAliasId"])
        assert refs, f"{cfg['title']} không có nguồn dữ liệu"
        assert set(refs) <= aliases


def test_fan_switch_rpc_contract(dash):
    """docs/interfaces.md: setFan true/false; trạng thái từ telemetry fan_state; chỉ trỏ Node M."""
    sw = _by_title(dash)["Quạt"]["config"]
    s = sw["settings"]
    assert sw["targetDevice"] == {"type": "entity", "entityAliasId": bdj.NODE_ALIAS}
    assert s["initialState"]["action"] == "GET_TIME_SERIES"
    assert s["initialState"]["getTimeSeries"]["key"] == "fan_state"
    assert s["initialState"]["dataToValue"]["compareToValue"] is True
    for state, value in (("onUpdateState", True), ("offUpdateState", False)):
        assert s[state]["action"] == "EXECUTE_RPC"
        assert s[state]["executeRpc"]["method"] == "setFan"
        assert s[state]["executeRpc"]["requestTimeout"] >= 5000
        assert s[state]["valueToData"] == {"type": "CONSTANT", "constantValue": value,
                                           "valueToDataFunction": "return value;"}


def test_switch_settings_complete(dash):
    """Widget chỉ gộp nông settings với mặc định: các khối trạng thái phải đủ trường."""
    s = _by_title(dash)["Quạt"]["config"]["settings"]
    for state in ("initialState", "disabledState"):
        assert {"action", "defaultValue", "getAttribute", "getTimeSeries",
                "getAlarmStatus", "dataToValue"} <= set(s[state])
    for state in ("onUpdateState", "offUpdateState"):
        assert {"action", "executeRpc", "setAttribute", "putTimeSeries", "valueToData"} <= set(s[state])


def test_telemetry_keys_match_contract(dash):
    keys = {k["name"] for w in _widgets(dash).values()
            for ds in w["config"].get("datasources", []) for k in ds["dataKeys"]}
    assert {"temperature", "humidity", "occupied", "temp_on", "temp_off", "temp_alarm",
            "fw_version", "fw_state", "rssi", "presence_link", "espnow_loss_pct",
            "temperature_avg_1m", "humidity_avg_1m"} <= keys


def test_threshold_form_is_shared_scope(dash):
    form = _by_title(dash)["Ngưỡng (temp_off < temp_on < temp_alarm)"]["config"]
    keys = form["datasources"][0]["dataKeys"]
    assert [k["name"] for k in keys] == ["temp_on", "temp_off", "temp_alarm"]
    assert all(k["settings"]["dataKeyType"] == "shared" for k in keys)


def test_alarm_table_shows_cleared(dash):
    cfg = _by_title(dash)["Cảnh báo (High temperature)"]["config"]
    assert cfg["alarmSource"]["type"] == "entity"
    assert cfg["alarmFilterConfig"]["statusList"] == []      # rỗng = mọi trạng thái


def test_chart_threshold_lines(dash):
    cfg = _by_title(dash)["Nhiệt độ và độ ẩm (1 giờ)"]["config"]
    latest = {k["name"] for k in cfg["datasources"][0]["latestDataKeys"]}
    lines = {t["latestKey"] for t in cfg["settings"]["thresholds"]}
    assert lines == latest == {"temp_on", "temp_alarm"}


def test_bool_postprocessing_is_valid_js(dash):
    body = _by_title(dash)["Phòng"]["config"]["datasources"][0]["dataKeys"][0]["postFuncBody"]
    assert body.startswith("return ") and body.count("'") % 2 == 0 and "Có người" in body
    assert "{" not in body and "}" not in body          # placeholder {yes}/{no} đã được thay


def test_defaults_not_mutated():
    before = json.dumps(bdj.load_defaults(), sort_keys=True)
    bdj.build_dashboard()
    assert json.dumps(bdj.load_defaults(), sort_keys=True) == before


def test_no_secrets_or_tenant_ids(dash):
    text = json.dumps(dash)
    for bad in ("tenantId", "accessToken", "password", "deviceId", "customerId"):
        assert bad not in text


def test_deterministic():
    assert bdj.render() == bdj.render()


def test_generated_file_up_to_date():
    assert bdj.main(["--check"]) == 0
