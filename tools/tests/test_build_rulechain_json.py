"""Test cho tools/build_rulechain_json.py (không cần mạng, không cần CoreIOT)."""
from __future__ import annotations

import importlib.util
import json
from collections import deque
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("build_rulechain_json", TOOLS / "build_rulechain_json.py")
brj = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(brj)

ALLOWED_LABELS = {"Success", "True", "Post telemetry", "Post attributes", "RPC Request to Device"}


@pytest.fixture(params=list(brj.LANGS))
def chain(request):
    return brj.build_chain(request.param), request.param


def _by_name(nodes):
    return {n["name"]: i for i, n in enumerate(nodes)}


def test_connections_valid(chain):
    data, _ = chain
    nodes, conns = data["metadata"]["nodes"], data["metadata"]["connections"]
    n = len(nodes)
    assert 0 <= data["metadata"]["firstNodeIndex"] < n
    pairs = set()
    for c in conns:
        assert 0 <= c["fromIndex"] < n and 0 <= c["toIndex"] < n
        assert c["type"] in ALLOWED_LABELS
        key = (c["fromIndex"], c["toIndex"], c["type"])
        assert key not in pairs, f"trùng cạnh {key}"
        pairs.add(key)


def test_every_node_reachable_from_first(chain):
    data, _ = chain
    md = data["metadata"]
    adj = {}
    for c in md["connections"]:
        adj.setdefault(c["fromIndex"], []).append(c["toIndex"])
    seen, queue = {md["firstNodeIndex"]}, deque([md["firstNodeIndex"]])
    while queue:
        for nxt in adj.get(queue.popleft(), []):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    assert seen == set(range(len(md["nodes"])))


def test_wiring_matches_guide(chain):
    """Đúng bảng 5.3 của HuongDan_CoreIOT.pdf: Success vào script, True ra rpc_fan, không có False."""
    data, _ = chain
    idx = _by_name(data["metadata"]["nodes"])
    edges = {(c["fromIndex"], c["toIndex"], c["type"]) for c in data["metadata"]["connections"]}
    expect = [
        ("Message Type Switch", "Save Timeseries", "Post telemetry"),
        ("Message Type Switch", "Save Client Attributes", "Post attributes"),
        ("Message Type Switch", "Originator attributes", "Post telemetry"),
        ("Originator attributes", "fan_on", "Success"),
        ("Originator attributes", "fan_off", "Success"),
        ("fan_on", "rpc_fan", "True"),
        ("fan_off", "rpc_fan", "True"),
        ("rpc_fan", "RPC call request", "Success"),
    ]
    for a, b, label in expect:
        assert (idx[a], idx[b], label) in edges, f"thiếu {a} -{label}-> {b}"
    assert all(c["type"] != "False" for c in data["metadata"]["connections"])


def test_node_configs(chain):
    data, lang = chain
    nodes = data["metadata"]["nodes"]
    cfg = {n["name"]: n["configuration"] for n in nodes}
    attrs = cfg["Originator attributes"]
    assert attrs["sharedAttributeNames"] == ["temp_on", "temp_off", "temp_alarm"]
    assert attrs["tellFailureIfAbsent"] is False
    assert cfg["Save Client Attributes"]["scope"] == "CLIENT_SCOPE"
    assert cfg["RPC call request"]["timeoutInSeconds"] == 60
    for name in ("fan_on", "fan_off", "rpc_fan"):
        assert cfg[name]["scriptLang"] == lang
    assert data["ruleChain"]["name"] == "room-climate-alarm"
    assert data["ruleChain"]["root"] is False


def test_scripts_embedded_verbatim(chain):
    data, _ = chain
    cfg = {n["name"]: n["configuration"] for n in data["metadata"]["nodes"]}
    for name, fname in brj.SCRIPT_FILES.items():
        src = (brj.RULECHAIN_DIR / fname).read_text(encoding="utf-8").strip() + "\n"
        assert cfg[name]["jsScript"] == src
        assert "parseFloat(" not in cfg[name]["tbelScript"]


EXPECTED_CLASSES = {
    "Device Profile Node": "profile.TbDeviceProfileNode",
    "Message Type Switch": "filter.TbMsgTypeSwitchNode",
    "Save Timeseries": "telemetry.TbMsgTimeseriesNode",
    "Save Client Attributes": "telemetry.TbMsgAttributesNode",
    "Originator attributes": "metadata.TbGetAttributesNode",
    "fan_on": "filter.TbJsFilterNode",
    "fan_off": "filter.TbJsFilterNode",
    "rpc_fan": "transform.TbTransformMsgNode",
    "RPC call request": "rpc.TbSendRPCRequestNode",
}


ALARM_CLASSES = {
    "alarm_create": "filter.TbJsFilterNode",
    "Create alarm": "action.TbCreateAlarmNode",
    "alarm_clear": "filter.TbJsFilterNode",
    "Clear alarm": "action.TbClearAlarmNode",
}


def test_node_classes(chain):
    data, _ = chain
    got = {n["name"]: n["type"] for n in data["metadata"]["nodes"]}
    expect = {**EXPECTED_CLASSES, **ALARM_CLASSES}
    assert got == {k: "org.thingsboard.rule.engine." + v for k, v in expect.items()}


@pytest.mark.parametrize("lang", brj.LANGS)
def test_alarm_wiring_matches_guide(lang):
    """Sơ đồ 5.1: attrs -Success-> 04 -True-> Create alarm; attrs -Success-> 05 -True-> Clear alarm."""
    data = brj.build_chain(lang)
    idx = _by_name(data["metadata"]["nodes"])
    edges = {(c["fromIndex"], c["toIndex"], c["type"]) for c in data["metadata"]["connections"]}
    for a, b, label in [("Originator attributes", "alarm_create", "Success"),
                        ("alarm_create", "Create alarm", "True"),
                        ("Originator attributes", "alarm_clear", "Success"),
                        ("alarm_clear", "Clear alarm", "True")]:
        assert (idx[a], idx[b], label) in edges, f"thiếu {a} -{label}-> {b}"
    # Create/Clear alarm là node cuối: không có cạnh đi ra.
    assert not any(c["fromIndex"] in (idx["Create alarm"], idx["Clear alarm"])
                   for c in data["metadata"]["connections"])


@pytest.mark.parametrize("lang", brj.LANGS)
def test_alarm_node_configs(lang):
    cfg = {n["name"]: n["configuration"] for n in brj.build_chain(lang)["metadata"]["nodes"]}
    create, clear = cfg["Create alarm"], cfg["Clear alarm"]
    assert create["alarmType"] == clear["alarmType"] == "High temperature"
    assert create["severity"] == "MAJOR"
    for key in ("propagate", "propagateToOwner", "propagateToTenant",
                "useMessageAlarmData", "overwriteAlarmDetails", "dynamicSeverity"):
        assert create[key] is False, key
    assert create["relationTypes"] == []
    assert set(clear) == {"alarmType", "scriptLang", "alarmDetailsBuildJs", "alarmDetailsBuildTbel"}
    for c in (create, clear):
        assert c["scriptLang"] == lang
        assert c["alarmDetailsBuildJs"] == c["alarmDetailsBuildTbel"] == brj.ALARM_DETAILS_SCRIPT
    for name in ("alarm_create", "alarm_clear"):
        assert cfg[name]["scriptLang"] == lang


def test_only_alarm_outputs():
    """Bản chỉ-quạt (room-climate.json) đã bỏ: chỉ còn 2 file -alarm."""
    assert {p.name for p in brj.OUTPUTS.values()} == {"room-climate-alarm.json",
                                                      "room-climate-alarm-tbel.json"}


def test_first_node_is_device_profile(chain):
    data, _ = chain
    md = data["metadata"]
    assert md["nodes"][md["firstNodeIndex"]]["name"] == "Device Profile Node"


def test_tbel_script_conversion(chain):
    data, _ = chain
    cfg = {n["name"]: n["configuration"] for n in data["metadata"]["nodes"]}
    for name in ("fan_on", "fan_off", "alarm_create", "alarm_clear"):
        tbel = cfg[name]["tbelScript"]
        assert "parseDouble(" in tbel
        assert tbel == cfg[name]["jsScript"].replace("parseFloat(", "parseDouble(")


def test_scripts_portable_syntax():
    """Cú pháp chung JS/TBEL: không dùng chuỗi làm điều kiện `? :`, khóa object có nháy."""
    for fname in brj.SCRIPT_FILES.values():
        code = [ln for ln in (brj.RULECHAIN_DIR / fname).read_text(encoding="utf-8").splitlines()
                if not ln.lstrip().startswith("//")]
        text = "\n".join(code)
        assert "metadata.shared_temp_on ?" not in text and "metadata.shared_temp_off ?" not in text
        assert "metadata.shared_temp_alarm ?" not in text
        assert "method:" not in text and "params:" not in text


@pytest.mark.parametrize("lang", brj.LANGS)
def test_files_on_disk_parse(lang):
    data = json.loads(brj.OUTPUTS[lang].read_text(encoding="utf-8"))
    assert data == brj.build_chain(lang)
    langs = {n["configuration"].get("scriptLang") for n in data["metadata"]["nodes"]} - {None}
    assert langs == {lang}


def test_no_ids_or_secrets(chain):
    text = json.dumps(chain[0])
    for bad in ('"id"', "tenantId", "accessToken", "password"):
        assert bad not in text


def test_render_is_deterministic():
    assert brj.render("JS") == brj.render("JS")
    assert brj.render("TBEL") == brj.render("TBEL")


def test_generated_files_up_to_date():
    """File .json trong repo phải được sinh lại sau mỗi lần sửa .js."""
    assert brj.main(["--check"]) == 0


def test_bad_lang_rejected():
    with pytest.raises(ValueError):
        brj.build_chain("python")


def test_outputs_distinct():
    assert len(set(brj.OUTPUTS.values())) == len(brj.OUTPUTS) == 2
