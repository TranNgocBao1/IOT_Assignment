"""Test tools/fake_telemetry.py: kịch bản nhà kính và thiết bị giả (không cần MQTT/CoreIOT)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("fake_telemetry", TOOLS / "fake_telemetry.py")
ft = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = ft
_spec.loader.exec_module(ft)


def run(name: str, device=None):
    device = device or ft.FakeDevice()
    return device, [device.payload(f) for f in ft.gh_frames(name)]


@pytest.mark.parametrize("name, key, low, high", [
    ("cold", "temperature", 11.9, 18.1),     # qua 18 (sưởi), dưới 12 (alarm), trên 14 (xóa)
    ("hot", "temperature", 25.9, 38.1),      # qua 28, 32, trên 38, dưới 36
    ("humid", "humidity", 79.9, 95.1),
    ("dry_air", "humidity", 39.9, 50.1),
])
def test_threshold_scenarios_cross_alarm_and_rule_thresholds(name, key, low, high):
    _, payloads = run(name)
    values = [p[key] for p in payloads]
    assert min(values) < low + 0.2 and max(values) > high - 0.2
    assert values[0] == values[-1]           # đi lên rồi về


def test_greenhouse_payload_contract():
    _, payloads = run("hot")
    p = payloads[0]
    for key in ("temperature", "humidity", "fan_state", "roof_state", "heater_state", "pump_state",
                "soil_moisture", "soil_link", "irrigation_fault", "irrigation_state", "pump_used_24h_s"):
        assert key in p, key
    assert "occupied" not in p


def test_dry_soil_is_irrigated_back_up():
    _, payloads = run("dry_soil")
    assert any(p["pump_state"] for p in payloads)
    assert max(p["soil_moisture"] for p in payloads) >= 35
    assert not any(p["irrigation_fault"] for p in payloads)


def test_tank_empty_goes_dry_soil_then_fault_and_resume_clears():
    device, payloads = run("tank_empty")
    assert min(p["soil_moisture"] for p in payloads) < 20
    assert payloads[-1]["irrigation_fault"] is True and payloads[-1]["irrigation_state"] == "FAULT"
    assert sum(p["pump_state"] for p in payloads) == ft.MAX_PULSES
    assert device.handle_rpc("setClimate", {"pump": True})["error"] == "tuoi dang FAULT"
    assert device.handle_rpc("resumeIrrigation", None) == {"ok": True, "irrigation_state": "IDLE"}
    assert device.handle_rpc("resumeIrrigation", None)["ok"] is False


def test_soil_offline_drops_soil_moisture():
    _, payloads = run("soil_offline")
    assert all("soil_moisture" not in p and p["soil_link"] is False for p in payloads[:8])
    assert all("soil_moisture" in p for p in payloads[8:])


def test_set_and_get_climate():
    device = ft.FakeDevice()
    out = device.handle_rpc("setClimate", {"roof": True, "fan": "on", "junk": 1})
    assert out == {"ok": True, "fan_state": True, "roof_state": True, "heater_state": False, "pump_state": False}
    assert device.handle_rpc("getClimate", None) == {"fan": True, "roof": True, "heater": False, "pump": False}
    assert "error" in device.handle_rpc("setClimate", {})
    assert "error" in device.handle_rpc("setClimate", {"fan": "maybe"})
    assert "error" in device.handle_rpc("setClimate", True)


def test_manual_pump_runs_one_frame():
    device = ft.FakeDevice()
    device.handle_rpc("setClimate", {"pump": True})
    frame = ft.gh_frames("hot")[0]
    assert device.payload(frame)["pump_state"] is True
    assert device.payload(frame)["pump_state"] is False


def test_heater_refused_without_temperature():
    device = ft.FakeDevice(temperature=None)
    assert device.handle_rpc("setClimate", {"heater": True})["error"].startswith("DHT20")


def test_room_mode_unchanged():
    device = ft.FakeDevice(greenhouse=False)
    payloads = list(ft.room_payloads(device, "rise"))
    assert payloads[0]["occupied"] is True and "roof_state" not in payloads[0]
    assert device.handle_rpc("setFan", True) == {"ok": True, "fan_state": True}
    assert device.handle_rpc("unknownMethod", None) == {"ok": True}


@pytest.mark.parametrize("name", ["nope"])
def test_bad_scenario(name):
    with pytest.raises(SystemExit):
        ft.gh_frames(name)
    with pytest.raises(SystemExit):
        list(ft.scenario_values(name))


def test_dry_soil_waters_up_to_target():
    _, payloads = run("dry_soil")
    soils = [p["soil_moisture"] for p in payloads]
    assert max(soils[soils.index(min(soils)):]) >= ft.SOIL_TARGET


def test_manual_pump_works_without_soil_link_and_is_not_queued():
    device = ft.FakeDevice()
    offline = {**ft.gh_frames("soil_offline")[0]}
    device.handle_rpc("setClimate", {"pump": True})
    assert device.handle_rpc("getClimate", None)["pump"] is True
    assert device.payload(offline)["pump_state"] is True
    assert device.payload(offline)["pump_state"] is False


def test_pump_false_cancels_pending_manual_pulse():
    device = ft.FakeDevice()
    device.handle_rpc("setClimate", {"pump": True})
    device.handle_rpc("setClimate", {"pump": False})
    assert device.payload(ft.gh_frames("hot")[0])["pump_state"] is False


def test_fault_reported_only_after_pump_stops():
    _, payloads = run("tank_empty")
    assert not any(p["pump_state"] and p["irrigation_state"] == "FAULT" for p in payloads)
