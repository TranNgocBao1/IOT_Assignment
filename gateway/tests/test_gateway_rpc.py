"""Test xử lý RPC của gateway (gateway.make_rpc_handler) với Node M giả."""
import pytest

from gateway import make_rpc_handler
from rpc_climate import to_bool as _to_bool


class FakeNode:
    def __init__(self, set_ok=True, data=None):
        self.set_ok = set_ok
        self.data = data
        self.calls = []

    def get_data(self):
        return self.data


@pytest.mark.parametrize("v, want", [
    (True, True), (False, False), (1, True), (0, False),
    ("true", True), ("false", False), ("1", True), ("0", False),
    ("abc", None), (None, None),
])
def test_to_bool(v, want):
    assert _to_bool(v) is want


@pytest.mark.parametrize("method", ["setFan", "getFan"])
def test_room_fan_rpc_removed(method):
    assert "error" in make_rpc_handler(FakeNode())(method, True)


def test_unknown_method():
    assert "error" in make_rpc_handler(FakeNode())("reboot", None)
