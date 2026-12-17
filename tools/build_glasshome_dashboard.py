"""build_glasshome_dashboard.py — Sinh file JSON dashboard "Glass home" (nhà kính, T11) để IMPORT"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import sys
from pathlib import Path

_TOOLS = Path(__file__).resolve().parent


def _load_base():
    """Nạp build_dashboard_json.py (cùng thư mục) mà không cần sửa sys.path."""
    name = "build_dashboard_json"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


base = _load_base()

OUTPUT = base.DASH_DIR / "glass-home-dashboard.json"
TITLE = "Glass home"
DAY_MS = 86_400_000
NODE_ALIAS, GW_ALIAS = base.NODE_ALIAS, base.GW_ALIAS
RPC = {"requestTimeout": base.RPC_TIMEOUT_MS, "requestPersistent": False, "persistentPollingInterval": 1000}

# Chuỗi giá trị telemetry -> chữ hiển thị (postFuncBody; không có ký tự { } để không lẫn với JS).
IRRIGATION_TEXT = {"IDLE": "Chờ", "PUMPING": "Đang bơm", "SOAKING": "Chờ ngấm",
                   "RESTING": "Nghỉ", "FAULT": "LỖI (bể cạn?)", "MANUAL": "Bơm tay"}
SOURCE_TEXT = {"cloud": "CoreIOT", "local_fallback": "Tự chạy (mất mạng)"}


def _getters(state_key: str, data_to_value: dict | None = None) -> dict:
    return {"getAttribute": {"key": state_key, "scope": None},
            "getTimeSeries": {"key": state_key},
            "getAlarmStatus": {"severityList": None, "typeList": None},
            "dataToValue": data_to_value or {
                "type": "NONE", "compareToValue": True,
                "dataToValueFunction": "/* Should return boolean value */\nreturn data;"}}


def _rpc_setter(method: str, state_key: str, value_to_data: dict) -> dict:
    return {"action": "EXECUTE_RPC", "executeRpc": {"method": method, **RPC},
            "setAttribute": {"key": state_key, "scope": "SERVER_SCOPE"},
            "putTimeSeries": {"key": state_key},
            "valueToData": value_to_data}


def _switch(d: dict, title: str, icon: str, state_key: str, on: dict, off: dict,
            disabled: dict, on_label: str = "Bật", off_label: str = "Tắt") -> dict:
    cfg = copy.deepcopy(d["single_switch"])
    cfg["targetDevice"] = {"type": "entity", "entityAliasId": NODE_ALIAS}
    cfg["datasources"] = []
    cfg["title"] = title
    cfg["settings"] = {
        "initialState": {"action": "GET_TIME_SERIES", "defaultValue": False,
                         "executeRpc": {"method": "getClimate", **RPC}, **_getters(state_key)},
        "disabledState": disabled,
        "onUpdateState": on,
        "offUpdateState": off,
        "layout": "right", "autoScale": True, "showLabel": True, "label": title,
        "showIcon": True, "icon": icon, "iconSize": 24, "iconSizeUnit": "px",
        "showOnLabel": True, "onLabel": on_label, "showOffLabel": True, "offLabel": off_label,
    }
    return cfg


def climate_switch(d: dict, title: str, icon: str, device: str, **labels) -> dict:
    """setClimate {"<device>": value}: chỉ đổi đúng một thiết bị (docs/interfaces.md, RPC)."""
    state_key = f"{device}_state"
    to_data = {"type": "FUNCTION", "constantValue": None,
               "valueToDataFunction": f"return {{'{device}': value}};"}
    setter = _rpc_setter("setClimate", state_key, to_data)
    never = {"action": "DO_NOTHING", "defaultValue": False, **_getters(state_key)}
    return _switch(d, title, icon, state_key, setter, copy.deepcopy(setter), never, **labels)


def resume_switch(d: dict) -> dict:
    """Phản ánh irrigation_fault."""
    key = "irrigation_fault"
    # params rỗng {} (không gửi true/false: resumeIrrigation không có tham số)
    resume = _rpc_setter("resumeIrrigation", key,
                         {"type": "FUNCTION", "constantValue": None, "valueToDataFunction": "return {};"})
    not_fault = {"type": "FUNCTION", "compareToValue": True,
                 "dataToValueFunction": "return !(data === true || data === 'true');"}
    disabled = {"action": "GET_TIME_SERIES", "defaultValue": True, **_getters(key, not_fault)}
    return _switch(d, "Lỗi tưới (gạt tắt = cho tưới lại)", "mdi:water-alert", key,
                   resume, copy.deepcopy(resume), disabled, on_label="Lỗi", off_label="Bình thường")


def text_key(name: str, label: str, mapping: dict[str, str], index: int) -> dict:
    """Telemetry chuỗi -> chữ tiếng Việt; giá trị lạ hiện nguyên văn."""
    cases = " ".join(f"if (value === '{k}') return '{v}';" for k, v in mapping.items())
    return base.data_key(name, "timeseries", label, "#607d8b", index, decimals=0, units="",
                         usePostProcessing=True, postFuncBody=f"{cases} return value;")


def climate_chart(d: dict, title: str, window_ms: int) -> dict:
    keys = [base.series_key(d, "temperature", "Nhiệt độ", "#ef5350", "°C", 4),
            base.series_key(d, "humidity", "Độ ẩm khí", "#2196f3", "%", 5),
            base.series_key(d, "soil_moisture", "Độ ẩm đất", "#795548", "%", 6)]
    cfg = base.time_chart(d, title, NODE_ALIAS, keys, [("temp_cold", "#03a9f4"), ("temp_hot", "#e91e63")])
    cfg["timewindow"] = base.realtime_window(window_ms)
    if window_ms > base.CHART_WINDOW_MS:   # 24 h: gộp trung bình 5 phút để nhẹ trình duyệt
        cfg["timewindow"]["realtime"]["interval"] = 300_000
        cfg["timewindow"]["aggregation"] = {"type": "AVG", "limit": 25000}
    return cfg


# (key, nhãn, kiểu dữ liệu form, bước)
GH_THRESHOLD_KEYS = [
    ("temp_cold", "Bật sưởi khi < (°C)", "double", 0.5),
    ("temp_warm", "Mở cửa mái khi > (°C)", "double", 0.5),
    ("temp_hot", "Mở mái + quạt khi > (°C)", "double", 0.5),
    ("hum_low", "Ẩm khí thấp < (%)", "double", 1),
    ("hum_high", "Ẩm khí cao > (%)", "double", 1),
    ("hyst_temp", "Độ trễ nhiệt (°C)", "double", 0.5),
    ("hyst_hum", "Độ trễ ẩm (%)", "double", 1),
    ("soil_dry", "Tưới khi đất < (%)", "double", 1),
    ("soil_target", "Dừng tưới khi đất ≥ (%)", "double", 1),
    ("pump_pulse_s", "Xung bơm (s, ≤ 8)", "double", 0.5),
    ("pump_soak_s", "Chờ ngấm (s)", "double", 1),
    ("pump_max_pulses", "Số xung tối đa (1..10)", "integer", 1),
    ("pump_budget_s", "Ngân sách bơm 24 h (s)", "double", 1),
    ("auto_enabled", "Tự động", "booleanSwitch", None),
]


def gh_thresholds_form(d: dict) -> dict:
    cfg = copy.deepcopy(d["update_multiple_attributes"])
    keys = []
    for i, (k, lbl, vtype, step) in enumerate(GH_THRESHOLD_KEYS):
        # required=False: device mới chưa có đủ 14 attr vẫn lưu được từng ô
        settings = {"dataKeyType": "shared", "dataKeyValueType": vtype, "required": False,
                    "isEditable": "editable", "dataKeyHidden": False}
        if step is not None:
            settings["step"] = step
        keys.append(base.data_key(k, "attribute", lbl, "#2196f3", i, settings=settings))
    cfg["datasources"] = [base.datasource(NODE_ALIAS, keys)]
    cfg["title"] = "Ngưỡng (cold < warm < hot, hum_low < hum_high, soil_dry < soil_target)"
    cfg["settings"] = {**cfg["settings"], "showActionButtons": True, "showResultMessage": True,
                       "fieldsAlignment": "column", "groupTitle": "", "widgetTitle": ""}
    return cfg


ALARM_TYPES = ("High temperature", "Low temperature", "High humidity", "Low humidity",
               "Dry soil", "Irrigation fault", "Soil sensor offline")


def gh_alarms_table(d: dict) -> dict:
    cfg = base.alarms_table(d)
    cfg["title"] = "Cảnh báo nhà kính (7 loại)"
    return cfg


GH_DIAG_KEYS = [  # (key, nhãn, đơn vị)
    ("current_fw_version", "Firmware", ""),
    ("fw_state", "OTA", ""),
    ("rssi", "RSSI", "dBm"),
    ("soil_link", "Node S", ""),
    ("irrigation_fault", "Lỗi tưới", ""),
    ("pump_used_24h_s", "Bơm 24 h", "s"),
]


def gh_diagnostics_table(d: dict) -> dict:
    cfg = copy.deepcopy(d["entities_table"])
    keys = [base.data_key(k, "timeseries", lbl, "#607d8b", 30 + i, units=u, decimals=0,
                          settings=copy.deepcopy(d["entities_table_key_settings"]))
            for i, (k, lbl, u) in enumerate(GH_DIAG_KEYS)]
    cfg["datasources"] = [base.datasource(NODE_ALIAS, keys)]
    cfg["title"] = "Chẩn đoán + OTA"
    cfg["settings"] = {**cfg["settings"], "entitiesTitle": "Chẩn đoán + OTA",
                       "entityNameColumnTitle": "Thiết bị", "defaultSortOrder": "entityName"}
    return cfg


def gateway_chart(d: dict) -> dict:
    keys = [base.series_key(d, "temperature_avg_1m", "Nhiệt độ TB 1 phút", "#ef5350", "°C", 40),
            base.series_key(d, "humidity_avg_1m", "Ẩm khí TB 1 phút", "#2196f3", "%", 41),
            base.series_key(d, "soil_moisture_avg_1m", "Ẩm đất TB 1 phút", "#795548", "%", 42),
            base.series_key(d, "soil_moisture_min_1m", "Ẩm đất min 1 phút", "#ff9800", "%", 43)]
    return base.time_chart(d, "Gateway: trung bình 1 phút (climate-gateway)", GW_ALIAS, keys)


# ---------------------------------------------------------------- dashboard

def _card(d, title, key, icon):
    return base.value_card(d, title, key, icon)


def build_widgets(d: dict) -> list[dict]:
    dk = base.data_key
    w = base.widget
    cards = [
        ("temperature", "Nhiệt độ", dk("temperature", "timeseries", "Nhiệt độ", "#ef5350", 1, units="°C", decimals=1), "thermostat"),
        ("humidity", "Độ ẩm khí", dk("humidity", "timeseries", "Độ ẩm khí", "#2196f3", 2, units="%", decimals=0), "water_drop"),
        ("soil", "Độ ẩm đất", dk("soil_moisture", "timeseries", "Độ ẩm đất", "#795548", 3, units="%", decimals=0), "grass"),
        ("pump_used", "Bơm 24 h (tối đa pump_budget_s)", dk("pump_used_24h_s", "timeseries", "Bơm 24 h", "#00bcd4", 7, units="s", decimals=0), "timer"),
        ("irrigation", "Trạng thái tưới", text_key("irrigation_state", "Tưới", IRRIGATION_TEXT, 8), "opacity"),
        ("source", "Nguồn điều khiển", text_key("control_source", "Nguồn", SOURCE_TEXT, 9), "cloud"),
    ]
    widgets = [w(f"gh/{key}", "cards.value_card", "latest", _card(d, title, k, icon), (0, 4 * i, 4, 3))
               for i, (key, title, k, icon) in enumerate(cards)]
    switches = [
        ("fan", climate_switch(d, "Quạt", "mdi:fan", "fan")),
        ("roof", climate_switch(d, "Cửa mái", "mdi:home-roof", "roof", on_label="Mở", off_label="Đóng")),
        ("heater", climate_switch(d, "Sưởi", "mdi:radiator", "heater")),
        ("pump", climate_switch(d, "Bơm (1 xung)", "mdi:water-pump", "pump", on_label="Bơm", off_label="Dừng")),
        ("resume", resume_switch(d)),
    ]
    widgets += [w(f"gh/{key}", "single_switch", "rpc", cfg, (3, 4 * i, 4, 3))
                for i, (key, cfg) in enumerate(switches)]
    soil_link = base.bool_key("soil_link", "Node S", "Kết nối", "MẤT KẾT NỐI", 10)
    widgets += [
        w("gh/soil_link", "cards.value_card", "latest", _card(d, "Cảm biến đất (Node S)", soil_link, "sensors"),
          (3, 20, 4, 3)),
        w("gh/chart_1h", "time_series_chart", "timeseries",
          climate_chart(d, "Nhiệt độ, ẩm khí, ẩm đất (1 giờ)", base.CHART_WINDOW_MS), (6, 0, 12, 6)),
        w("gh/chart_24h", "time_series_chart", "timeseries",
          climate_chart(d, "Nhiệt độ, ẩm khí, ẩm đất (24 giờ)", DAY_MS), (6, 12, 12, 6)),
        w("gh/thresholds", "input_widgets.update_multiple_attributes", "latest",
          gh_thresholds_form(d), (12, 0, 8, 10)),
        w("gh/alarms", "alarm_widgets.alarms_table", "alarm", gh_alarms_table(d), (12, 8, 16, 5)),
        w("gh/diagnostics", "cards.entities_table", "latest", gh_diagnostics_table(d), (17, 8, 16, 5)),
        w("gh/gateway", "time_series_chart", "timeseries", gateway_chart(d), (22, 0, 24, 6)),
    ]
    return widgets


def build_dashboard() -> dict:
    """Dùng khung dashboard phòng, thay widget, tiêu đề và mô tả."""
    d = base.load_defaults()
    widgets = build_widgets(d)
    by_id = {x["id"]: {k: v for k, v in x.items() if k != "key"} for x in widgets}
    layout = {x["id"]: {"sizeX": x["sizeX"], "sizeY": x["sizeY"], "row": x["row"], "col": x["col"]}
              for x in widgets}
    dash = base.build_dashboard()
    cfg = dash["configuration"]
    main_layout = cfg["states"]["default"]["layouts"]["main"]
    return {
        **dash,
        "title": TITLE,
        "name": TITLE,
        "configuration": {
            **cfg,
            "description": "Nhà kính thông minh glass-home (T11). Sinh bởi tools/build_glasshome_dashboard.py",
            "widgets": by_id,
            "states": {"default": {"name": TITLE, "root": True,
                                   "layouts": {"main": {**main_layout, "widgets": layout}}}},
        },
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
            print(f"Cần chạy lại tools/build_glasshome_dashboard.py: {OUTPUT.name}", file=sys.stderr)
            return 1
        print("Dashboard nhà kính đã cập nhật")
        return 0
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"Đã ghi {OUTPUT.relative_to(base.ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
