"""Test cho tools/build_glasshome_json.py (chain "glass-home" của nhà kính)."""
from __future__ import annotations

import importlib.util
import json
import random
import re
import sys
from collections import deque
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))                     # để tool mới "import build_rulechain_json"
_spec = importlib.util.spec_from_file_location("build_glasshome_json", TOOLS / "build_glasshome_json.py")
bgh = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = bgh                      # @dataclass cần module có trong sys.modules
_spec.loader.exec_module(bgh)

from greenhouse import soil_alarms  # noqa: E402  (tool đã thêm gateway/ vào sys.path)

ALLOWED_LABELS = {"Success", "True", "Post telemetry", "Post attributes", "RPC Request to Device"}
INTERFACES_KEYS = [
    "temp_cold", "temp_warm", "temp_hot", "hum_high", "hum_low", "hyst_temp", "hyst_hum",
    "soil_dry", "soil_target", "pump_pulse_s", "pump_soak_s", "pump_max_pulses", "pump_budget_s",
    "auto_enabled",
]


@pytest.fixture(params=list(bgh.LANGS))
def chain(request):
    return bgh.build_chain(request.param), request.param


def _by_name(nodes):
    return {n["name"]: i for i, n in enumerate(nodes)}


def _edges(data):
    nodes = data["metadata"]["nodes"]
    return {(nodes[c["fromIndex"]]["name"], nodes[c["toIndex"]]["name"], c["type"])
            for c in data["metadata"]["connections"]}


# --- cấu trúc ------------------------------------------------------------------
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
    for i, node in enumerate(nodes):
        if node["type"].endswith("TbJsFilterNode"):
            assert any(c["fromIndex"] == i and c["type"] == "True" for c in conns), node["name"]


def test_every_node_reachable_from_first(chain):
    md = chain[0]["metadata"]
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
    assert md["nodes"][md["firstNodeIndex"]]["type"].endswith("TbDeviceProfileNode")


def test_node_count_and_unique_names(chain):
    nodes = chain[0]["metadata"]["nodes"]
    assert len(nodes) == 9 + 7 * 4
    names = [n["name"] for n in nodes]
    assert len(names) == len(set(names))


def test_core_wiring(chain):
    edges = _edges(chain[0])
    for e in [
        ("Device Profile Node", "Message Type Switch", "Success"),
        ("Message Type Switch", "Save Timeseries", "Post telemetry"),
        ("Message Type Switch", "Save Client Attributes", "Post attributes"),
        ("Message Type Switch", "Originator attributes", "Post telemetry"),
        ("Message Type Switch", "RPC call request", "RPC Request to Device"),
        ("Originator attributes", "gh_decision", "Success"),
        ("gh_decision", "gh_changed", "Success"),
        ("gh_changed", "gh_rpc", "True"),
        ("gh_rpc", "RPC call request", "Success"),
    ]:
        assert e in edges, e
    from_orig = [e for e in edges if e[0] == "Originator attributes"]
    assert len(from_orig) == 1 + 14
    alarm_actions = {n["name"] for n in chain[0]["metadata"]["nodes"] if "alarm: " in n["name"]}
    assert len(alarm_actions) == 14
    assert not [e for e in edges if e[0] in alarm_actions]


def test_originator_attributes_and_core_configs(chain):
    nodes = chain[0]["metadata"]["nodes"]
    idx = _by_name(nodes)
    cfg = nodes[idx["Originator attributes"]]["configuration"]
    assert cfg["sharedAttributeNames"] == INTERFACES_KEYS
    assert cfg["tellFailureIfAbsent"] is False
    assert nodes[idx["RPC call request"]]["configuration"]["timeoutInSeconds"] == 60
    assert nodes[idx["Save Client Attributes"]]["configuration"]["scope"] == "CLIENT_SCOPE"
    assert chain[0]["ruleChain"]["name"] == "glass-home" and chain[0]["ruleChain"]["root"] is False


def test_core_scripts_embedded_verbatim(chain):
    data, lang = chain
    nodes = data["metadata"]["nodes"]
    idx = _by_name(nodes)
    for name, file in bgh.GH_SCRIPT_FILES.items():
        cfg = nodes[idx[name]]["configuration"]
        js = (bgh.RULECHAIN_DIR / file).read_text(encoding="utf-8").strip() + "\n"
        assert cfg["jsScript"] == js
        assert cfg["scriptLang"] == lang
        assert "parseFloat(" not in cfg["tbelScript"]


def test_tbel_conversion(chain):
    for node in chain[0]["metadata"]["nodes"]:
        cfg = node["configuration"]
        if "jsScript" in cfg:
            assert cfg["tbelScript"] == cfg["jsScript"].replace("parseFloat(", "parseDouble(")
            if "parseFloat(" in cfg["jsScript"]:
                assert "parseDouble(" in cfg["tbelScript"]


# --- bảng cảnh báo ---------------------------------------------------------------
EXPECTED_ALARMS = [
    ("High temperature", "CRITICAL", "temperature", "above", 38.0, 36.0),
    ("Low temperature", "CRITICAL", "temperature", "below", 12.0, 14.0),
    ("High humidity", "MAJOR", "humidity", "above", 95.0, 90.0),
    ("Low humidity", "MAJOR", "humidity", "below", 40.0, 45.0),
    ("Dry soil", "MAJOR", "soil_moisture", "below", 20.0, 25.0),
    ("Irrigation fault", "CRITICAL", "irrigation_fault", "flag", "true", "false"),
    ("Soil sensor offline", "WARNING", "soil_link", "flag", "false", "true"),
]


def test_alarm_table_expected_values():
    got = [(s.type, s.severity, s.key, s.kind, s.raise_at, s.clear_at) for s in bgh.alarm_specs()]
    assert got == EXPECTED_ALARMS   # bảng gõ tay theo docs/interfaces.md, mục "Cảnh báo (7 loại)"
    assert [s.type for s in bgh.alarm_specs() if s.requires_link] == ["Dry soil"]
    assert {s.type for s in bgh.alarm_specs()} == set(soil_alarms.SEVERITY)


def test_alarm_nodes_config(chain):
    nodes = chain[0]["metadata"]["nodes"]
    idx = _by_name(nodes)
    for spec in bgh.alarm_specs():
        create = nodes[idx[f"Create alarm: {spec.type}"]]["configuration"]
        assert create["alarmType"] == spec.type and create["severity"] == spec.severity
        assert create["relationTypes"] == []
        assert not any(create[k] for k in ("propagate", "propagateToOwner", "propagateToTenant",
                                            "useMessageAlarmData", "overwriteAlarmDetails", "dynamicSeverity"))
        clear = nodes[idx[f"Clear alarm: {spec.type}"]]["configuration"]
        assert set(clear) == {"alarmType", "scriptLang", "alarmDetailsBuildJs", "alarmDetailsBuildTbel"}
        assert clear["alarmType"] == spec.type


@pytest.mark.parametrize("spec", bgh.alarm_specs(), ids=lambda s: s.slug)
@pytest.mark.parametrize("which", ["create", "clear"])
def test_alarm_scripts_portable(spec, which):
    script = bgh.alarm_script(spec, which)
    code = [line for line in script.splitlines() if not line.startswith("//")]
    assert len(code) == 1 and code[0].startswith("return (") and code[0].endswith(");")
    for banned in ("var ", "function", "parseDouble", "?"):
        assert banned not in code[0]
    # mọi lần dùng msg.<key> đều có bảo vệ != null đứng đầu
    assert code[0].startswith(f"return (msg.{spec.key} != null && ")
    assert ("msg.soil_link == null ||" in code[0]) == spec.requires_link


def test_bad_which_rejected():
    with pytest.raises(ValueError):
        bgh.alarm_script(bgh.alarm_specs()[0], "toggle")


# --- ngữ nghĩa: mô phỏng filter sinh ra, so với soil_alarms.evaluate_alarms -----------
def _js_str(value) -> str:
    """Giống ("" + x) của JS cho các kiểu có trong telemetry."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _compile(script: str):
    """Dịch script filter (một biểu thức return) sang hàm Python bằng regex."""
    line = next(ln for ln in script.splitlines() if ln.startswith("return ("))
    expr = line[len("return ("):-len(");")]
    expr = re.sub(r"msg\.(\w+)", r'm.get("\1")', expr)
    expr = re.sub(r'""\s*\+\s*(m\.get\("\w+"\))', r"_s(\1)", expr)   # giữ nguyên ngoặc bao ngoài
    expr = expr.replace("parseFloat(", "float(").replace("&&", " and ").replace("||", " or ")
    expr = expr.replace("null", "None")
    code = compile(expr, "<alarm>", "eval")
    return lambda m: bool(eval(code, {"__builtins__": {}, "float": float, "_s": _js_str}, {"m": m}))


FILTERS = {
    spec.type: (_compile(bgh.alarm_script(spec, "create")), _compile(bgh.alarm_script(spec, "clear")))
    for spec in bgh.alarm_specs()
}


def _walk(value, rng, lo, hi, step):
    return max(lo, min(hi, round(value + rng.uniform(-step, step), 1)))


def _simulate(seed: int) -> set[str]:
    """Chạy 14 filter sinh ra trên chuỗi telemetry ngẫu nhiên, so từng bước với"""
    rng = random.Random(seed)
    temp, hum, soil = 25.0, 60.0, 40.0
    active_chain: set[str] = set()
    active_py: frozenset[str] = frozenset()
    seen = set()
    for _ in range(3000):
        temp = _walk(temp, rng, 0, 50, 2.0)
        hum = _walk(hum, rng, 20, 100, 3.0)
        soil = _walk(soil, rng, 0, 80, 3.0)
        t = None if rng.random() < 0.05 else temp
        h = None if rng.random() < 0.05 else hum
        online = rng.random() > 0.1
        fault = rng.random() < 0.1
        msg = {"irrigation_fault": fault, "soil_link": online}
        if t is not None:
            msg["temperature"] = t
        if h is not None:
            msg["humidity"] = h
        if online or rng.random() < 0.5:
            msg["soil_moisture"] = soil       # có lúc firmware vẫn gửi số cũ khi offline
        for name, (create, clear) in FILTERS.items():
            c, x = create(msg), clear(msg)
            assert not (c and x), f"{name}: create và clear cùng đúng với {msg}"
            if c:
                active_chain.add(name)
            elif x:
                active_chain.discard(name)
        active_py = soil_alarms.evaluate_alarms(t, h, soil, online, fault, active_py)
        assert active_chain == set(active_py), msg
        seen |= active_py
    return seen


@pytest.mark.parametrize("seed", range(8))
def test_alarm_semantics_match_soil_alarms(seed):
    _simulate(seed)


def test_random_walks_reach_every_alarm():
    """Không có test này thì mô phỏng có thể 'đạt' mà chưa từng bật alarm nào."""
    seen: set[str] = set()
    for seed in range(8):
        seen |= _simulate(seed)
    assert seen == set(soil_alarms.SEVERITY)


def test_alarm_filters_on_string_values():
    """Giá trị tới dạng chuỗi (một số client gửi vậy) vẫn đúng."""
    create, _ = FILTERS["High temperature"]
    assert create({"temperature": "38.5"}) and not create({"temperature": "38"})
    assert not create({"temperature": ""}) and not create({})
    dry_create, dry_clear = FILTERS["Dry soil"]
    assert dry_create({"soil_moisture": 10}) and dry_create({"soil_moisture": 10, "soil_link": True})
    assert not dry_create({"soil_moisture": 10, "soil_link": False})
    assert not dry_clear({"soil_moisture": 50, "soil_link": "false"})
    fault_create, _ = FILTERS["Irrigation fault"]
    assert fault_create({"irrigation_fault": "true"}) and not fault_create({})


# --- file, CLI, chain cũ -------------------------------------------------------------
def test_files_on_disk_match_build():
    for lang, path in bgh.OUTPUTS.items():
        on_disk = json.loads(path.read_text(encoding="utf-8"))
        assert on_disk == bgh.build_chain(lang)
        langs = {n["configuration"].get("scriptLang") for n in on_disk["metadata"]["nodes"]} - {None}
        assert langs == {lang}


def test_generated_files_up_to_date():
    assert bgh.main(["--check"]) == 0


def test_render_is_deterministic():
    assert bgh.render("JS") == bgh.render("JS")


def test_no_ids_or_secrets():
    text = bgh.render("JS")
    for banned in ('"id"', "tenantId", "accessToken", "COREIOT_TOKEN"):
        assert banned not in text


def test_bad_lang_rejected():
    with pytest.raises(ValueError):
        bgh.build_chain("PYTHON")


def test_print_script(capsys):
    assert bgh.main(["--print-script", "dry_soil_create"]) == 0
    assert "soil_moisture" in capsys.readouterr().out
    assert bgh.main(["--print-script", "nope"]) == 2


def test_old_chain_untouched():
    brj = bgh.brj
    assert {p.name for p in brj.OUTPUTS.values()} == {"room-climate-alarm.json", "room-climate-alarm-tbel.json"}
    assert not set(brj.OUTPUTS.values()) & set(bgh.OUTPUTS.values())
    assert brj.main(["--check"]) == 0
