"""build_rulechain_json.py — Sinh file JSON Rule Chain "room-climate-alarm" để IMPORT vào CoreIOT"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULECHAIN_DIR = ROOT / "coreiot" / "rulechain"
CHAIN_NAME = "room-climate-alarm"
SHARED_KEYS = ["temp_on", "temp_off", "temp_alarm"]
RPC_TIMEOUT_S = 60
PKG = "org.thingsboard.rule.engine"

SCRIPT_FILES = {
    "fan_on": "01_filter_fan_on.js",
    "fan_off": "02_filter_fan_off.js",
    "rpc_fan": "03_transform_rpc_fan.js",
    "alarm_create": "04_filter_alarm.js",
    "alarm_clear": "05_filter_alarm_clear.js",
}

ALARM_TYPE = "High temperature"     # trùng docs/interfaces.md và Notification rule
ALARM_SEVERITY = "MAJOR"
# Chi tiết alarm (hiện trong tab Alarms). Cú pháp chung JS/TBEL: object literal, khóa có nháy.
ALARM_DETAILS_SCRIPT = ('return {"temperature": msg.temperature, '
                        '"temp_alarm": metadata.shared_temp_alarm};\n')

# ngôn ngữ script -> file đầu ra
OUTPUTS = {
    "JS": RULECHAIN_DIR / "room-climate-alarm.json",
    "TBEL": RULECHAIN_DIR / "room-climate-alarm-tbel.json",
}
LANGS = tuple(OUTPUTS)


def load_script(name: str) -> str:
    """Đọc nội dung 1 file .js; báo lỗi rõ ràng nếu thiếu file."""
    path = RULECHAIN_DIR / SCRIPT_FILES[name]
    try:
        return path.read_text(encoding="utf-8").strip() + "\n"
    except OSError as exc:
        raise SystemExit(f"Không đọc được {path}: {exc}") from exc


def to_tbel(js_source: str) -> str:
    """Chuyển script sang TBEL."""
    return js_source.replace("parseFloat(", "parseDouble(")


def script_config(name: str, lang: str) -> dict:
    js = load_script(name)
    return {"scriptLang": lang, "jsScript": js, "tbelScript": to_tbel(js)}


def make_node(cls: str, name: str, config: dict, x: int, y: int, description: str = "") -> dict:
    return {
        "type": f"{PKG}.{cls}",
        "name": name,
        "debugMode": False,
        "singletonMode": False,
        "configurationVersion": 0,
        "configuration": config,
        "additionalInfo": {"description": description, "layoutX": x, "layoutY": y},
    }


def alarm_details_config(lang: str) -> dict:
    return {"scriptLang": lang, "alarmDetailsBuildJs": ALARM_DETAILS_SCRIPT,
            "alarmDetailsBuildTbel": ALARM_DETAILS_SCRIPT}


def build_alarm_nodes(lang: str) -> list[tuple[str, dict]]:
    """4 node cảnh báo T13 (Cách 2), đặt dưới 2 filter quạt trên canvas."""
    create_cfg = {"alarmType": ALARM_TYPE, "severity": ALARM_SEVERITY,
                  "propagate": False, "propagateToOwner": False, "propagateToTenant": False,
                  "relationTypes": [], "useMessageAlarmData": False,
                  "overwriteAlarmDetails": False, "dynamicSeverity": False,
                  **alarm_details_config(lang)}
    clear_cfg = {"alarmType": ALARM_TYPE, **alarm_details_config(lang)}
    return [
        ("alarm_create", make_node("filter.TbJsFilterNode", "alarm_create",
                  script_config("alarm_create", lang), 1150, 460, "04_filter_alarm.js")),
        ("create_alarm", make_node("action.TbCreateAlarmNode", "Create alarm", create_cfg,
                  1450, 460, "Tạo alarm khi temperature > temp_alarm")),
        ("alarm_clear", make_node("filter.TbJsFilterNode", "alarm_clear",
                  script_config("alarm_clear", lang), 1150, 580, "05_filter_alarm_clear.js")),
        ("clear_alarm", make_node("action.TbClearAlarmNode", "Clear alarm", clear_cfg,
                  1450, 580, "Xóa alarm khi temperature < temp_alarm - 1")),
    ]


def build_nodes(lang: str) -> list[tuple[str, dict]]:
    """Danh sách (khóa, node)."""
    base = [
        ("profile", make_node("profile.TbDeviceProfileNode", "Device Profile Node",
                  {"persistAlarmRulesState": False, "fetchAlarmRulesStateOnStart": False},
                  300, 150, "Chạy Alarm rules của device profile (T13)")),
        ("switch", make_node("filter.TbMsgTypeSwitchNode", "Message Type Switch", {"version": 0}, 550, 150)),
        ("save_ts", make_node("telemetry.TbMsgTimeseriesNode", "Save Timeseries",
                  {"defaultTTL": 0, "skipLatestPersistence": False, "useServerTs": False},
                  850, 50, "Bắt buộc: thiếu node này dashboard trống")),
        ("save_attr", make_node("telemetry.TbMsgAttributesNode", "Save Client Attributes",
                  {"scope": "CLIENT_SCOPE", "notifyDevice": False,
                   "sendAttributesUpdatedNotification": False,
                   "updateAttributesOnlyOnValueChange": True},
                  850, 150)),
        ("orig_attr", make_node("metadata.TbGetAttributesNode", "Originator attributes",
                  {"tellFailureIfAbsent": False, "fetchToData": False,
                   "clientAttributeNames": [], "sharedAttributeNames": list(SHARED_KEYS),
                   "serverAttributeNames": [], "latestTsKeyNames": [],
                   "getLatestValueWithTs": False},
                  850, 280, "Lấy shared temp_on/temp_off/temp_alarm vào metadata (shared_*)")),
        ("fan_on", make_node("filter.TbJsFilterNode", "fan_on", script_config("fan_on", lang),
                  1150, 220, "01_filter_fan_on.js")),
        ("fan_off", make_node("filter.TbJsFilterNode", "fan_off", script_config("fan_off", lang),
                  1150, 340, "02_filter_fan_off.js")),
        ("rpc_fan", make_node("transform.TbTransformMsgNode", "rpc_fan", script_config("rpc_fan", lang),
                  1450, 280, "03_transform_rpc_fan.js")),
        ("rpc_call", make_node("rpc.TbSendRPCRequestNode", "RPC call request",
                  {"timeoutInSeconds": RPC_TIMEOUT_S}, 1750, 280)),
    ]
    return base + build_alarm_nodes(lang)


# (từ, đến, nhãn) — không nối nhánh False nào (PDF trang 5–6).
CONNECTIONS = [
    ("profile", "switch", "Success"),
    ("switch", "save_ts", "Post telemetry"),
    ("switch", "save_attr", "Post attributes"),
    ("switch", "orig_attr", "Post telemetry"),
    ("switch", "rpc_call", "RPC Request to Device"),
    ("orig_attr", "fan_on", "Success"),
    ("orig_attr", "fan_off", "Success"),
    ("fan_on", "rpc_fan", "True"),
    ("fan_off", "rpc_fan", "True"),
    ("rpc_fan", "rpc_call", "Success"),
]

# Nhánh cảnh báo (sơ đồ 5.1 PDF). Không nối nhánh False.
ALARM_CONNECTIONS = [
    ("orig_attr", "alarm_create", "Success"),
    ("alarm_create", "create_alarm", "True"),
    ("orig_attr", "alarm_clear", "Success"),
    ("alarm_clear", "clear_alarm", "True"),
]


def build_chain(lang: str) -> dict:
    if lang not in LANGS:
        raise ValueError(f"lang phải là một trong {list(LANGS)}")
    keyed = build_nodes(lang)
    index = {key: i for i, (key, _) in enumerate(keyed)}   # khóa -> index, sinh từ chính danh sách
    connections = CONNECTIONS + ALARM_CONNECTIONS
    purpose = "Điều khiển quạt theo nhiệt độ + có người (T12) + cảnh báo nhiệt độ cao (T13)"
    return {
        "ruleChain": {
            "additionalInfo": {"description": purpose + ". Sinh bởi tools/build_rulechain_json.py"},
            "name": CHAIN_NAME,
            "type": "CORE",
            "firstRuleNodeId": None,
            "root": False,
            "debugMode": False,
            "configuration": None,
        },
        "metadata": {
            "firstNodeIndex": index["profile"],
            "nodes": [node for _, node in keyed],
            "connections": [
                {"fromIndex": index[a], "toIndex": index[b], "type": label}
                for a, b, label in connections
            ],
            "ruleChainConnections": None,
        },
    }


def render(lang: str) -> str:
    """JSON ổn định (cùng đầu vào -> cùng từng byte) để so sánh khi --check."""
    return json.dumps(build_chain(lang), ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--check", action="store_true",
                    help="không ghi file, chỉ báo lỗi nếu JSON đã sinh lệch so với các file .js")
    args = ap.parse_args(argv)
    # Console Windows mặc định cp1252 không in được tiếng Việt.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    stale = []
    for lang, path in OUTPUTS.items():
        text = render(lang)
        if args.check:
            current = path.read_text(encoding="utf-8") if path.exists() else ""
            if current != text:
                stale.append(path.name)
            continue
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"Đã ghi {path.relative_to(ROOT)}")

    if stale:
        print("Cần chạy lại tools/build_rulechain_json.py: " + ", ".join(stale), file=sys.stderr)
        return 1
    if args.check:
        print("JSON khớp với các file .js")
    return 0


if __name__ == "__main__":
    sys.exit(main())
