"""build_glasshome_json.py — Sinh file JSON Rule Chain "glass-home" (nhà kính) để IMPORT vào CoreIOT"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))
if str(ROOT / "gateway") not in sys.path:
    sys.path.append(str(ROOT / "gateway"))   # cuối path: không che module trùng tên của tools/

import build_rulechain_json as brj  # noqa: E402  (make_node, to_tbel, RPC_TIMEOUT_S)
from greenhouse import soil_alarms  # noqa: E402

RULECHAIN_DIR = ROOT / "coreiot" / "rulechain"
CHAIN_NAME = "glass-home"
OUTPUTS = {
    "JS": RULECHAIN_DIR / "glass-home.json",
    "TBEL": RULECHAIN_DIR / "glass-home-tbel.json",
}
LANGS = tuple(OUTPUTS)

GH_SCRIPT_FILES = {
    "gh_decision": "10_gh_climate_decision.js",
    "gh_changed": "11_gh_filter_changed.js",
    "gh_rpc": "12_gh_transform_rpc_climate.js",
}

# 14 shared attribute, đúng thứ tự bảng trong docs/interfaces.md
SHARED_KEYS = [
    "temp_cold", "temp_warm", "temp_hot", "hum_high", "hum_low", "hyst_temp", "hyst_hum",
    "soil_dry", "soil_target", "pump_pulse_s", "pump_soak_s", "pump_max_pulses", "pump_budget_s",
    "auto_enabled",
]

# nguồn trong soil_alarms -> key telemetry
_SOURCE_KEY = {"temp": "temperature", "hum": "humidity", "soil": "soil_moisture"}


@dataclass(frozen=True)
class AlarmSpec:
    type: str
    severity: str
    key: str
    kind: str          # "above" | "below" | "flag"
    raise_at: float | str
    clear_at: float | str
    requires_link: bool = False

    @property
    def slug(self) -> str:
        return self.type.lower().replace(" ", "_")


def alarm_specs() -> tuple[AlarmSpec, ...]:
    """7 cảnh báo theo thứ tự bảng PDF / interfaces.md."""
    bands = tuple(
        AlarmSpec(
            type=b.name,
            severity=soil_alarms.SEVERITY[b.name],
            key=_SOURCE_KEY[b.source],
            kind="above" if b.above else "below",
            raise_at=b.raise_at,
            clear_at=b.clear_at,
            requires_link=b.source == "soil",
        )
        for b in soil_alarms._BANDS
    )
    flags = (
        AlarmSpec(soil_alarms.IRRIGATION_FAULT, soil_alarms.SEVERITY[soil_alarms.IRRIGATION_FAULT],
                  "irrigation_fault", "flag", "true", "false"),
        AlarmSpec(soil_alarms.SOIL_OFFLINE, soil_alarms.SEVERITY[soil_alarms.SOIL_OFFLINE],
                  "soil_link", "flag", "false", "true"),
    )
    return bands + flags


def _num(x: float) -> str:
    """Số -> chữ không làm tròn: 38.0 -> "38", 37.5 -> "37.5"."""
    value = float(x)
    return str(int(value)) if value.is_integer() else repr(value)


def alarm_script(spec: AlarmSpec, which: str) -> str:
    """Script filter: MỘT biểu thức return, không var/function (chạy được cả JS lẫn TBEL)."""
    if which not in ("create", "clear"):
        raise ValueError("which phải là 'create' hoặc 'clear'")
    k = f"msg.{spec.key}"
    if spec.kind == "flag":
        want = spec.raise_at if which == "create" else spec.clear_at
        comment = f"// {spec.type} ({which}): {spec.key} == {want}"
        expr = f'{k} != null && ("" + {k}) == "{want}"'
    else:
        above_create = spec.kind == "above"
        if which == "create":
            op, limit = (">" if above_create else "<"), spec.raise_at
        else:
            op, limit = ("<" if above_create else ">"), spec.clear_at
        comment = f"// {spec.type} ({which}): {spec.key} {op} {_num(limit)}"
        link = '(msg.soil_link == null || ("" + msg.soil_link) != "false") && ' if spec.requires_link else ""
        if spec.requires_link:
            comment += ", bỏ qua khi soil_link == false"
        expr = f'{k} != null && ("" + {k}) != "" && {link}parseFloat("" + {k}) {op} {_num(limit)}'
    return f"{comment}\nreturn ({expr});\n"


def alarm_details_script(spec: AlarmSpec) -> str:
    return f'return {{"{spec.key}": msg.{spec.key}}};\n'


def load_script(name: str) -> str:
    path = RULECHAIN_DIR / GH_SCRIPT_FILES[name]
    try:
        return path.read_text(encoding="utf-8").strip() + "\n"
    except OSError as exc:
        raise SystemExit(f"Không đọc được {path}: {exc}") from exc


def script_config(js: str, lang: str) -> dict:
    return {"scriptLang": lang, "jsScript": js, "tbelScript": brj.to_tbel(js)}


def alarm_details_config(js: str, lang: str) -> dict:
    return {"scriptLang": lang, "alarmDetailsBuildJs": js, "alarmDetailsBuildTbel": js}


def build_alarm_nodes(lang: str) -> list[tuple[str, dict]]:
    """Mỗi alarm 4 node: filter create -> Create alarm, filter clear -> Clear alarm."""
    out: list[tuple[str, dict]] = []
    for i, spec in enumerate(alarm_specs()):
        y_create, y_clear = 460 + 180 * i, 550 + 180 * i
        details = alarm_details_config(alarm_details_script(spec), lang)
        create_cfg = {"alarmType": spec.type, "severity": spec.severity,
                      "propagate": False, "propagateToOwner": False, "propagateToTenant": False,
                      "relationTypes": [], "useMessageAlarmData": False,
                      "overwriteAlarmDetails": False, "dynamicSeverity": False, **details}
        clear_cfg = {"alarmType": spec.type, **details}
        s = spec.slug
        out += [
            (f"{s}_create", brj.make_node("filter.TbJsFilterNode", f"{s}_create",
                                          script_config(alarm_script(spec, "create"), lang),
                                          1150, y_create, f"Tạo {spec.type} ({spec.severity})")),
            (f"{s}_create_alarm", brj.make_node("action.TbCreateAlarmNode", f"Create alarm: {spec.type}",
                                                create_cfg, 1450, y_create)),
            (f"{s}_clear", brj.make_node("filter.TbJsFilterNode", f"{s}_clear",
                                         script_config(alarm_script(spec, "clear"), lang),
                                         1150, y_clear, f"Xóa {spec.type}")),
            (f"{s}_clear_alarm", brj.make_node("action.TbClearAlarmNode", f"Clear alarm: {spec.type}",
                                               clear_cfg, 1450, y_clear)),
        ]
    return out


def build_nodes(lang: str) -> list[tuple[str, dict]]:
    """(khóa, node); thứ tự trong list = index trong JSON."""
    mk = brj.make_node
    core = [
        ("profile", mk("profile.TbDeviceProfileNode", "Device Profile Node",
                       {"persistAlarmRulesState": False, "fetchAlarmRulesStateOnStart": False},
                       300, 150, "Không thêm Alarm rules trong profile: alarm sẽ trùng")),
        ("switch", mk("filter.TbMsgTypeSwitchNode", "Message Type Switch", {"version": 0}, 550, 150)),
        ("save_ts", mk("telemetry.TbMsgTimeseriesNode", "Save Timeseries",
                       {"defaultTTL": 0, "skipLatestPersistence": False, "useServerTs": False},
                       850, 50, "Bắt buộc: thiếu node này dashboard trống")),
        ("save_attr", mk("telemetry.TbMsgAttributesNode", "Save Client Attributes",
                         {"scope": "CLIENT_SCOPE", "notifyDevice": False,
                          "sendAttributesUpdatedNotification": False,
                          "updateAttributesOnlyOnValueChange": True},
                         850, 150)),
        ("orig_attr", mk("metadata.TbGetAttributesNode", "Originator attributes",
                         {"tellFailureIfAbsent": False, "fetchToData": False,
                          "clientAttributeNames": [], "sharedAttributeNames": list(SHARED_KEYS),
                          "serverAttributeNames": [], "latestTsKeyNames": [],
                          "getLatestValueWithTs": False},
                         850, 300, "14 shared attribute nhà kính vào metadata (shared_*)")),
        ("gh_decision", mk("transform.TbTransformMsgNode", "gh_decision",
                           script_config(load_script("gh_decision"), lang),
                           1150, 220, GH_SCRIPT_FILES["gh_decision"])),
        ("gh_changed", mk("filter.TbJsFilterNode", "gh_changed",
                          script_config(load_script("gh_changed"), lang),
                          1450, 220, GH_SCRIPT_FILES["gh_changed"])),
        ("gh_rpc", mk("transform.TbTransformMsgNode", "gh_rpc",
                      script_config(load_script("gh_rpc"), lang),
                      1750, 220, GH_SCRIPT_FILES["gh_rpc"])),
        ("rpc_call", mk("rpc.TbSendRPCRequestNode", "RPC call request",
                        {"timeoutInSeconds": brj.RPC_TIMEOUT_S}, 2050, 220)),
    ]
    return core + build_alarm_nodes(lang)


CORE_CONNECTIONS = [
    ("profile", "switch", "Success"),
    ("switch", "save_ts", "Post telemetry"),
    ("switch", "save_attr", "Post attributes"),
    ("switch", "orig_attr", "Post telemetry"),
    ("switch", "rpc_call", "RPC Request to Device"),
    ("orig_attr", "gh_decision", "Success"),
    ("gh_decision", "gh_changed", "Success"),
    ("gh_changed", "gh_rpc", "True"),
    ("gh_rpc", "rpc_call", "Success"),
]


def build_connections() -> list[tuple[str, str, str]]:
    alarm = []
    for spec in alarm_specs():
        s = spec.slug
        alarm += [
            ("orig_attr", f"{s}_create", "Success"),
            (f"{s}_create", f"{s}_create_alarm", "True"),
            ("orig_attr", f"{s}_clear", "Success"),
            (f"{s}_clear", f"{s}_clear_alarm", "True"),
        ]
    return CORE_CONNECTIONS + alarm


def build_chain(lang: str) -> dict:
    if lang not in LANGS:
        raise ValueError(f"lang phải là một trong {list(LANGS)}")
    keyed = build_nodes(lang)
    index = {key: i for i, (key, _) in enumerate(keyed)}
    purpose = "Nhà kính: điều khiển cửa mái/quạt/sưởi qua setClimate (T12) + 7 cảnh báo (T13)"
    return {
        "ruleChain": {
            "additionalInfo": {"description": purpose + ". Sinh bởi tools/build_glasshome_json.py"},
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
                for a, b, label in build_connections()
            ],
            "ruleChainConnections": None,
        },
    }


def render(lang: str) -> str:
    return json.dumps(build_chain(lang), ensure_ascii=False, indent=2) + "\n"


def _print_script(name: str) -> int:
    for spec in alarm_specs():
        for which in ("create", "clear"):
            if name == f"{spec.slug}_{which}":
                print(alarm_script(spec, which), end="")
                return 0
    names = [f"{s.slug}_{w}" for s in alarm_specs() for w in ("create", "clear")]
    print("Không có script này. Chọn một trong: " + ", ".join(names), file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--check", action="store_true",
                    help="không ghi file, báo lỗi nếu JSON đã sinh lệch so với nguồn")
    ap.add_argument("--print-script", metavar="SLUG_WHICH",
                    help="in script filter alarm, vd. dry_soil_create, high_temperature_clear")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    if args.print_script:
        return _print_script(args.print_script)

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
        print("Cần chạy lại tools/build_glasshome_json.py: " + ", ".join(stale), file=sys.stderr)
        return 1
    if args.check:
        print("JSON khớp với nguồn")
    return 0


if __name__ == "__main__":
    sys.exit(main())
