"""Test client HTTP tới Node M (node_client.py) bằng session giả, không cần mạng."""
import pytest
import requests

import node_client
from node_client import NodeMClient

GOOD = {"temperature": 29.1, "humidity": 60.0, "fan_state": False, "roof_state": False,
        "heater_state": False, "pump_state": False, "fw_version": "2.0.0"}


class FakeResp:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body
        self.text = str(body)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class FakeSession:
    """Trả lần lượt các phản hồi trong danh sách (Exception thì ném ra)."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params, timeout))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(node_client.time, "sleep", lambda s: None)


def make(responses):
    c = NodeMClient("http://node", timeout=1)
    c.session = FakeSession(responses)
    return c


def test_get_data_ok():
    c = make([FakeResp(200, GOOD)])
    assert c.get_data() == GOOD
    assert c.session.calls[0][0] == "http://node/api/data"


def test_get_data_null_temperature_is_valid():
    c = make([FakeResp(200, {**GOOD, "temperature": None})])
    assert c.get_data()["temperature"] is None


def test_get_data_missing_key_returns_none():
    body = dict(GOOD)
    del body["pump_state"]
    assert make([FakeResp(200, body)]).get_data() is None


def test_get_data_room_firmware_returns_none():
    room = {"temperature": 29.1, "humidity": 60.0, "occupied": True, "fan_state": False}
    assert make([FakeResp(200, room)]).get_data() is None


def test_get_data_retries_then_succeeds():
    c = make([requests.ConnectionError("x"), requests.Timeout("y"), FakeResp(200, GOOD)])
    assert c.get_data() == GOOD
    assert len(c.session.calls) == 3


def test_get_data_gives_up_after_retries():
    c = make([requests.ConnectionError("x")] * 3)
    assert c.get_data() is None
    assert len(c.session.calls) == 3   # 1 lần + 2 lần thử lại


def test_get_data_bad_json():
    assert make([FakeResp(200, ValueError("not json"))] * 3).get_data() is None
