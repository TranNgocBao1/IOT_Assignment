"""Test phần gateway cho nhà kính: aggregator, storage (đổi header), node_client, rpc_climate."""
import csv

import pytest
import requests

from aggregator import MinuteAggregator
from gateway import make_rpc_handler, node_mode
from node_client import NOT_SUPPORTED, UNKNOWN_RESULT, NodeMClient
from rpc_climate import parse_climate_params
from storage import FIELDS, CsvStorage

T0 = 1_700_000_040  # đầu một cửa sổ 60 s

GH = {"temperature": 25.0, "humidity": 60.0, "fan_state": False, "roof_state": True,
      "heater_state": False, "pump_state": False, "soil_moisture": 40.0, "soil_link": True,
      "irrigation_state": "IDLE", "irrigation_fault": False, "control_source": "cloud",
      "alarms": ["Dry soil", "Low humidity"], "fw_version": "gh-1.0.0"}


# --- aggregator ------------------------------------------------------------------
def _close(agg, samples):
    for i, s in enumerate(samples):
        agg.add(s, T0 + i * 5)
    return agg.add({}, T0 + 60)


def test_greenhouse_window_values():
    samples = [
        {**GH, "soil_moisture": 30.0, "pump_state": True},
        {**GH, "soil_moisture": 34.0, "roof_state": False, "heater_state": True},
        {**GH, "soil_moisture": None, "fan_state": True},
        {**GH, "soil_moisture": 38.0},
    ]
    v = _close(MinuteAggregator(window_s=60), samples)["values"]
    assert v["soil_moisture_avg_1m"] == 34.0 and v["soil_moisture_min_1m"] == 30.0
    assert v["pump_on_ratio_1m"] == 0.25 and v["heater_on_ratio_1m"] == 0.25
    assert v["roof_open_ratio_1m"] == 0.75 and v["fan_on_ratio_1m"] == 0.25
    assert v["samples"] == 4
    assert "occupied_ratio_1m" not in v


def test_window_with_soil_but_no_temperature_is_kept():
    v = _close(MinuteAggregator(window_s=60), [{**GH, "temperature": None}] * 3)["values"]
    assert "temperature_avg_1m" not in v and v["samples"] == 3
    assert v["soil_moisture_avg_1m"] == 40.0


# --- storage ---------------------------------------------------------------------
def test_old_header_is_migrated_without_losing_rows(tmp_path):
    from datetime import datetime

    store = CsvStorage(data_dir=tmp_path)
    path = store._path_for(datetime.fromtimestamp(T0))
    old = ["ts", "temperature", "humidity", "occupied", "fan_state", "fw_version"]
    path.write_text(",".join(old) + "\n2023-11-14T22:14:00,29.0,60.0,True,False,1.0\n2023-11-14T22:15", encoding="utf-8")
    store.append(GH, T0)
    store.append(GH, T0 + 5)
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert path.read_text(encoding="utf-8").splitlines()[0] == ",".join(FIELDS)
    assert len(rows) == 3                         # dòng ghi dở bị bỏ
    assert rows[0]["temperature"] == "29.0" and rows[0]["roof_state"] == ""
    assert rows[1]["alarms"] == "Dry soil;Low humidity" and "occupied" not in rows[1]
    assert not path.with_suffix(".csv.tmp").exists()


def test_migration_rewrites_file_once(tmp_path, monkeypatch):
    from datetime import datetime

    import storage

    store = CsvStorage(data_dir=tmp_path)
    path = store._path_for(datetime.fromtimestamp(T0))
    path.write_text("ts,temperature\n2023-11-14T22:14:00,29.0\n", encoding="utf-8")
    rewrites = []
    real_replace = storage.os.replace
    monkeypatch.setattr(storage.os, "replace", lambda a, b: (rewrites.append(b), real_replace(a, b)))
    for i in range(3):
        store.append(GH, T0 + i * 5)
    assert rewrites == [path]
    # file đã đúng header: tiến trình mới mở lại cũng không ghi lại
    CsvStorage(data_dir=tmp_path).append(GH, T0 + 20)
    assert rewrites == [path]


# --- node_client -------------------------------------------------------------------
class FakeResp:
    def __init__(self, status=200, body=None):
        self.status_code, self._body, self.text = status, body, str(body)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def client(monkeypatch):
    import node_client
    monkeypatch.setattr(node_client.time, "sleep", lambda s: None)

    def make(responses):
        c = NodeMClient(base_url="http://node")
        c.session = FakeSession(responses)
        return c
    return make


OK_STATES = {"ok": True, "fan_state": True, "roof_state": False, "heater_state": False, "pump_state": False}


def test_get_data_greenhouse_without_occupied(client):
    assert client([FakeResp(200, GH)]).get_data() == GH
    missing = {k: v for k, v in GH.items() if k != "heater_state"}
    assert client([FakeResp(200, missing)]).get_data() is None


def test_set_climate_encodes_params(client):
    c = client([FakeResp(200, OK_STATES)])
    assert c.set_climate(fan=True, roof=False)["ok"] is True
    url, params = c.session.calls[0]
    assert url == "http://node/api/climate" and params == {"fan": 1, "roof": 0, "src": "gateway"}


def test_set_climate_without_keys_does_not_call(client):
    c = client([])
    assert c.set_climate()["ok"] is False and c.session.calls == []


@pytest.mark.parametrize("failure", [requests.Timeout("t"), requests.ConnectionError("c"), FakeResp(500, {})])
def test_pump_command_is_never_retried(client, failure):
    c = client([failure, FakeResp(200, OK_STATES)])
    result = c.set_climate(pump=True, fan=True)
    assert len(c.session.calls) == 1 and result["ok"] is False
    if not isinstance(failure, FakeResp):
        assert result["error"] == UNKNOWN_RESULT


def test_idempotent_command_retried_once_on_5xx(client):
    c = client([FakeResp(500, {}), FakeResp(200, OK_STATES)])
    assert c.set_climate(roof=True)["ok"] is True and len(c.session.calls) == 2


def test_409_error_text_and_404_old_firmware(client):
    busy = client([FakeResp(409, {"ok": False, "error": "doi qua nhanh"})])
    assert busy.set_climate(fan=True) == {"ok": False, "error": "doi qua nhanh"}
    assert len(busy.session.calls) == 1
    old = client([FakeResp(404, "Not Found")])
    assert old.set_climate(fan=True) == {"ok": False, "error": NOT_SUPPORTED}


def test_resume_irrigation(client):
    c = client([requests.Timeout("t")])
    assert c.resume_irrigation()["error"] == UNKNOWN_RESULT and len(c.session.calls) == 1
    ok = client([FakeResp(200, {"ok": True, "irrigation_state": "IDLE"})])
    assert ok.resume_irrigation() == {"ok": True, "irrigation_state": "IDLE"}


# --- RPC -------------------------------------------------------------------------
class FakeNode:
    def __init__(self, data=None, climate=None, resume=None):
        self.data, self.climate, self.resume = data, climate or OK_STATES, resume or {"ok": True, "irrigation_state": "IDLE"}
        self.calls = []

    def get_data(self):
        return self.data

    def set_climate(self, **kw):
        self.calls.append(kw)
        return self.climate

    def resume_irrigation(self):
        self.calls.append("resume")
        return self.resume


@pytest.mark.parametrize("params, want", [
    ({"fan": True}, {"fan": True}),
    ({"roof": "on", "heater": 0, "junk": 1}, {"roof": True, "heater": False}),
    ({"pump": "1"}, {"pump": True}),
])
def test_parse_climate_params_ok(params, want):
    assert parse_climate_params(params) == (want, None)


@pytest.mark.parametrize("params", [True, None, {}, {"junk": 1}, {"fan": "maybe"}])
def test_set_climate_bad_params_do_not_call_node(params):
    node = FakeNode()
    out = make_rpc_handler(node)("setClimate", params)
    assert out["ok"] is False and "error" in out and node.calls == []


def test_set_climate_returns_states_confirmed_by_node():
    node = FakeNode()
    out = make_rpc_handler(node)("setClimate", {"fan": True})
    assert out == {"ok": True, "fan_state": True, "roof_state": False, "heater_state": False, "pump_state": False}
    assert node.calls == [{"fan": True}]


def test_set_climate_node_error_passed_through():
    node = FakeNode(climate={"ok": False, "error": NOT_SUPPORTED})
    assert make_rpc_handler(node)("setClimate", {"roof": True}) == {"ok": False, "error": NOT_SUPPORTED}


def test_get_climate():
    h = make_rpc_handler(FakeNode(data=GH))
    assert h("getClimate", None) == {"fan": False, "roof": True, "heater": False, "pump": False}
    assert make_rpc_handler(FakeNode(data=None))("getClimate", None) == dict.fromkeys(("fan", "roof", "heater", "pump"))


def test_resume_irrigation_rpc():
    assert make_rpc_handler(FakeNode())("resumeIrrigation", None) == {"ok": True, "irrigation_state": "IDLE"}
    bad = FakeNode(resume={"ok": False, "error": "khong o FAULT"})
    assert make_rpc_handler(bad)("resumeIrrigation", None) == {"ok": False, "error": "khong o FAULT"}


def test_node_mode():
    assert node_mode(None) is None
    assert node_mode(GH) == "greenhouse"
    assert node_mode({"temperature": 29, "occupied": True}) is None


def test_5xx_on_one_shot_reports_http_status_without_retry():
    import requests as rq
    from node_client import NodeMClient

    class R:
        status_code = 500
        text = "boom"

        def raise_for_status(self):
            raise rq.HTTPError("500", response=self)

    calls = []

    class S:
        def get(self, *a, **k):
            calls.append(1)
            return R()

    node = NodeMClient(base_url="http://x")
    node.session = S()
    out = node.set_climate(pump=True)
    assert len(calls) == 1
    assert out["ok"] is False and "HTTP 500" in out["error"]


def test_non_object_body_is_contract_error_not_exception():
    from node_client import NodeMClient, _Reply
    out = NodeMClient._command_result(_Reply(200, ["x"]), one_shot=False)
    assert out["ok"] is False and "error" in out


@pytest.mark.parametrize("bad", [2, 0.1, float("nan"), -1])
def test_climate_numbers_must_be_0_or_1(bad):
    from rpc_climate import parse_climate_params
    parsed, err = parse_climate_params({"pump": bad})
    assert parsed is None and "pump" in err
