"""build_dashboard_json.py — Sinh file JSON dashboard "Room climate" (T11) để IMPORT vào CoreIOT"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DASH_DIR = ROOT / "coreiot" / "dashboard"
DEFAULTS_FILE = DASH_DIR / "tb_widget_defaults.json"
OUTPUT = DASH_DIR / "room-climate-dashboard.json"

TITLE = "Room climate"
NODE_DEVICE = "climate-node-m"
GATEWAY_DEVICE = "climate-gateway"
RPC_TIMEOUT_MS = 5000
CHART_WINDOW_MS = 3_600_000          # 1 giờ
ALARM_WINDOW_MS = 7 * 86_400_000     # 7 ngày
UUID_NS = uuid.UUID("6f1c2a52-7d0e-4a8e-9a51-3f4c0e2b9d10")   # cố định -> id ổn định giữa các lần sinh


def stable_id(key: str) -> str:
    return str(uuid.uuid5(UUID_NS, key))


NODE_ALIAS = stable_id("alias/node")
GW_ALIAS = stable_id("alias/gateway")


def load_defaults() -> dict:
    try:
        return json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Không đọc được {DEFAULTS_FILE}: {exc}") from exc


def entity_alias(alias_id: str, name: str) -> dict:
    return {"id": alias_id, "alias": name,
            "filter": {"type": "entityName", "resolveMultiple": False,
                       "entityType": "DEVICE", "entityNameFilter": name}}


def data_key(name: str, key_type: str, label: str, color: str, index: int, **extra) -> dict:
    """1 data key."""
    key = {"name": name, "type": key_type, "label": label, "color": color,
           "settings": {}, "_hash": round(0.1 + index * 0.01, 2)}
    key.update(extra)
    return key


def datasource(alias_id: str, keys: list[dict], latest: list[dict] | None = None) -> dict:
    ds = {"type": "entity", "name": "", "entityAliasId": alias_id, "filterId": None, "dataKeys": keys}
    if latest is not None:
        ds["latestDataKeys"] = latest
    return ds


def realtime_window(ms: int) -> dict:
    return {"selectedTab": 0, "realtime": {"realtimeType": 0, "timewindowMs": ms, "interval": 5000},
            "aggregation": {"type": "NONE", "limit": 25000}}


def widget(key: str, fqn: str, wtype: str, config: dict, pos: tuple[int, int, int, int]) -> dict:
    row, col, size_x, size_y = pos
    return {"key": key, "id": stable_id("widget/" + key), "typeFullFqn": "system." + fqn,
            "type": wtype, "sizeX": size_x, "sizeY": size_y, "row": row, "col": col,
            "config": config}


# ---------------------------------------------------------------- từng loại widget

def value_card(d: dict, title: str, key: dict, icon: str) -> dict:
    cfg = copy.deepcopy(d["value_card"])
    cfg["datasources"] = [datasource(NODE_ALIAS, [key])]
    cfg["title"] = title
    cfg["units"] = key.get("units", "")
    cfg["decimals"] = key.get("decimals", 0)
    cfg["settings"] = {**cfg["settings"], "icon": icon, "showDate": True}
    return cfg


BOOL_TEXT = "return (value === true || value === 'true') ? '{yes}' : '{no}';"


def bool_key(name: str, label: str, yes: str, no: str, index: int) -> dict:
    """Telemetry bool hiển thị thành chữ (value card mặc định chỉ hiện true/false)."""
    return data_key(name, "timeseries", label, "#4caf50", index, decimals=0, units="",
                    usePostProcessing=True, postFuncBody=BOOL_TEXT.format(yes=yes, no=no))


def fan_switch(d: dict) -> dict:
    """Công tắc quạt: trạng thái đọc từ telemetry fan_state (tự cập nhật khi RuleChain đổi quạt)."""
    cfg = copy.deepcopy(d["single_switch"])
    rpc = {"requestTimeout": RPC_TIMEOUT_MS, "requestPersistent": False, "persistentPollingInterval": 1000}
    getters = {"getAttribute": {"key": "fan_state", "scope": None},
               "getTimeSeries": {"key": "fan_state"},
               "getAlarmStatus": {"severityList": None, "typeList": None},
               "dataToValue": {"type": "NONE", "compareToValue": True,
                               "dataToValueFunction": "/* Should return boolean value */\nreturn data;"}}

    def setter(value: bool) -> dict:
        return {"action": "EXECUTE_RPC", "executeRpc": {"method": "setFan", **rpc},
                "setAttribute": {"key": "fan_state", "scope": "SERVER_SCOPE"},
                "putTimeSeries": {"key": "fan_state"},
                "valueToData": {"type": "CONSTANT", "constantValue": value,
                                "valueToDataFunction": "return value;"}}

    cfg["targetDevice"] = {"type": "entity", "entityAliasId": NODE_ALIAS}
    cfg["datasources"] = []
    cfg["title"] = "Quạt"
    cfg["settings"] = {
        "initialState": {"action": "GET_TIME_SERIES", "defaultValue": False,
                         "executeRpc": {"method": "getFan", **rpc}, **getters},
        "disabledState": {"action": "DO_NOTHING", "defaultValue": False, **getters},
        "onUpdateState": setter(True),
        "offUpdateState": setter(False),
        "layout": "right", "autoScale": True, "showLabel": True, "label": "Quạt",
        "showIcon": True, "icon": "mdi:fan", "iconSize": 24, "iconSizeUnit": "px",
        "showOnLabel": True, "onLabel": "Bật", "showOffLabel": True, "offLabel": "Tắt",
    }
    return cfg


def threshold_line(d: dict, attr: str, color: str) -> dict:
    line = copy.deepcopy(d["time_series_threshold"])
    line.update({"latestKey": attr, "latestKeyType": "attribute", "lineColor": color,
                 "labelColor": color, "units": "°C"})
    return line


def series_key(d: dict, name: str, label: str, color: str, units: str, index: int) -> dict:
    return data_key(name, "timeseries", label, color, index, units=units, decimals=1,
                    settings=copy.deepcopy(d["time_series_key_settings"]))


def time_chart(d: dict, title: str, alias: str, keys: list[dict],
               thresholds: list[tuple[str, str]] = ()) -> dict:
    cfg = copy.deepcopy(d["time_series_chart"])
    latest = [data_key(a, "attribute", a, c, 90 + i) for i, (a, c) in enumerate(thresholds)]
    cfg["datasources"] = [datasource(alias, keys, latest)]
    cfg["title"] = title
    cfg["timewindow"] = realtime_window(CHART_WINDOW_MS)
    cfg["useDashboardTimewindow"] = False
    cfg["settings"] = {**cfg["settings"],
                       "thresholds": [threshold_line(d, a, c) for a, c in thresholds]}
    return cfg


def alarms_table(d: dict) -> dict:
    cfg = copy.deepcopy(d["alarms_table"])
    cfg["alarmSource"] = {**cfg["alarmSource"], "type": "entity", "entityAliasId": NODE_ALIAS,
                          "filterId": None}
    cfg["datasources"] = []
    cfg["title"] = "Cảnh báo (High temperature)"
    cfg["timewindow"] = realtime_window(ALARM_WINDOW_MS)
    # Hiện cả alarm đã Cleared để làm bằng chứng T13.
    cfg["alarmFilterConfig"] = {"statusList": [], "severityList": [], "typeList": [],
                                "searchPropagatedAlarms": False}
    return cfg


DIAG_KEYS = [  # (key, loại, nhãn, đơn vị)
    ("fw_version", "timeseries", "Firmware", ""),
    ("fw_state", "timeseries", "OTA", ""),
    ("rssi", "timeseries", "RSSI", "dBm"),
    ("presence_link", "timeseries", "ESP-NOW", ""),
    ("espnow_loss_pct", "timeseries", "Mất gói", "%"),
]


def diagnostics_table(d: dict) -> dict:
    cfg = copy.deepcopy(d["entities_table"])
    keys = [data_key(k, t, lbl, "#607d8b", i, units=u, decimals=0,
                     settings=copy.deepcopy(d["entities_table_key_settings"]))
            for i, (k, t, lbl, u) in enumerate(DIAG_KEYS)]
    cfg["datasources"] = [datasource(NODE_ALIAS, keys)]
    cfg["title"] = "Chẩn đoán + OTA"
    cfg["settings"] = {**cfg["settings"], "entitiesTitle": "Chẩn đoán + OTA",
                       "entityNameColumnTitle": "Thiết bị", "defaultSortOrder": "entityName"}
    return cfg


THRESHOLD_KEYS = [("temp_on", "Bật quạt khi > (°C)"), ("temp_off", "Tắt quạt khi < (°C)"),
                  ("temp_alarm", "Cảnh báo khi > (°C)")]


def thresholds_form(d: dict) -> dict:
    cfg = copy.deepcopy(d["update_multiple_attributes"])
    keys = [data_key(k, "attribute", lbl, "#2196f3", i,
                     settings={"dataKeyType": "shared", "dataKeyValueType": "double",
                               "required": True, "isEditable": "editable",
                               "dataKeyHidden": False, "step": 0.5})
            for i, (k, lbl) in enumerate(THRESHOLD_KEYS)]
    cfg["datasources"] = [datasource(NODE_ALIAS, keys)]
    cfg["title"] = "Ngưỡng (temp_off < temp_on < temp_alarm)"
    cfg["settings"] = {**cfg["settings"], "showActionButtons": True, "showResultMessage": True,
                       "fieldsAlignment": "column", "groupTitle": "", "widgetTitle": ""}
    return cfg


# ---------------------------------------------------------------- dashboard

def build_widgets(d: dict) -> list[dict]:
    temp = data_key("temperature", "timeseries", "Nhiệt độ", "#ef5350", 1, units="°C", decimals=1)
    hum = data_key("humidity", "timeseries", "Độ ẩm", "#2196f3", 2, units="%", decimals=0)
    gw_keys = [series_key(d, "temperature_avg_1m", "Nhiệt độ TB 1 phút", "#ef5350", "°C", 10),
               series_key(d, "temperature_max_1m", "Nhiệt độ max 1 phút", "#ff9800", "°C", 11),
               series_key(d, "humidity_avg_1m", "Độ ẩm TB 1 phút", "#2196f3", "%", 12)]
    return [
        widget("temperature", "cards.value_card", "latest",
               value_card(d, "Nhiệt độ", temp, "thermostat"), (0, 0, 4, 3)),
        widget("humidity", "cards.value_card", "latest",
               value_card(d, "Độ ẩm", hum, "water_drop"), (0, 4, 4, 3)),
        widget("occupied", "cards.value_card", "latest",
               value_card(d, "Phòng", bool_key("occupied", "Phòng", "Có người", "Trống", 3), "person"),
               (0, 8, 4, 3)),
        widget("fan", "single_switch", "rpc", fan_switch(d), (0, 12, 6, 3)),
        widget("thresholds", "input_widgets.update_multiple_attributes", "latest",
               thresholds_form(d), (0, 18, 6, 6)),
        widget("chart", "time_series_chart", "timeseries",
               time_chart(d, "Nhiệt độ và độ ẩm (1 giờ)", NODE_ALIAS,
                          [series_key(d, "temperature", "Nhiệt độ", "#ef5350", "°C", 4),
                           series_key(d, "humidity", "Độ ẩm", "#2196f3", "%", 5)],
                          [("temp_on", "#ff9800"), ("temp_alarm", "#e91e63")]),
               (3, 0, 18, 6)),
        widget("alarms", "alarm_widgets.alarms_table", "alarm", alarms_table(d), (9, 0, 12, 6)),
        widget("diagnostics", "cards.entities_table", "latest", diagnostics_table(d), (9, 12, 12, 6)),
        widget("gateway", "time_series_chart", "timeseries",
               time_chart(d, "Gateway: trung bình 1 phút (climate-gateway)", GW_ALIAS, gw_keys),
               (15, 0, 24, 6)),
    ]


def build_dashboard() -> dict:
    d = load_defaults()
    widgets = build_widgets(d)
    by_id = {}
    layout = {}
    for w in widgets:
        body = {k: v for k, v in w.items() if k != "key"}
        by_id[w["id"]] = body
        layout[w["id"]] = {"sizeX": w["sizeX"], "sizeY": w["sizeY"], "row": w["row"], "col": w["col"]}
    grid = {"backgroundColor": "#eeeeee", "columns": 24, "margin": 10, "outerMargin": True,
            "backgroundSizeMode": "100%", "autoFillHeight": False, "mobileAutoFillHeight": False,
            "mobileRowHeight": 70, "layoutType": "default"}
    return {
        "title": TITLE,
        "image": None,
        "mobileHide": False,
        "mobileOrder": None,
        "configuration": {
            "description": "Room climate IoT (T11). Sinh bởi tools/build_dashboard_json.py",
            "widgets": by_id,
            "states": {"default": {"name": TITLE, "root": True,
                                   "layouts": {"main": {"widgets": layout, "gridSettings": grid}}}},
            "entityAliases": {NODE_ALIAS: entity_alias(NODE_ALIAS, NODE_DEVICE),
                              GW_ALIAS: entity_alias(GW_ALIAS, GATEWAY_DEVICE)},
            "filters": {},
            "timewindow": realtime_window(CHART_WINDOW_MS),
            "settings": {"stateControllerId": "entity", "showTitle": True,
                         "showDashboardsSelect": True, "showEntitiesSelect": True,
                         "showDashboardTimewindow": True, "showDashboardExport": True,
                         "toolbarAlwaysOpen": True},
        },
        "name": TITLE,
        "resources": [],
    }


def render() -> str:
    return json.dumps(build_dashboard(), ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--check", action="store_true", help="không ghi file, báo lỗi nếu file đã sinh bị cũ")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    text = render()
    if args.check:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        if current != text:
            print(f"Cần chạy lại tools/build_dashboard_json.py: {OUTPUT.name}", file=sys.stderr)
            return 1
        print("Dashboard JSON đã cập nhật")
        return 0
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"Đã ghi {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
