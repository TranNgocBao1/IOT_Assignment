"""Test mock Node M ở chế độ nhà kính (mock_greenhouse.py) qua Flask test client, đồng hồ giả."""
import pytest

import mock_greenhouse
import mock_node_m
from gateway import make_rpc_handler
from greenhouse import irrigation
from node_client import NOT_SUPPORTED, NodeMClient


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t

    def tick(self, seconds):
        self.t += seconds


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def gh(clock):
    sim = mock_greenhouse.enable(mock_greenhouse.GreenhouseSim(clock=clock, min_switch_s=0))
    yield sim, mock_node_m.app.test_client(), clock
    mock_greenhouse.disable()


def get(client, url):
    r = client.get(url)
    return r.status_code, r.get_json()


def test_default_sim_is_created_on_demand():
    mock_greenhouse.disable()
    c = mock_node_m.app.test_client()
    assert c.get("/api/climate?roof=1").status_code in (200, 409)
    data = c.get("/api/data").get_json()
    assert "roof_state" in data and "occupied" not in data
    mock_greenhouse.disable()


def test_data_has_greenhouse_contract(gh):
    _, c, _ = gh
    code, data = get(c, "/api/data")
    assert code == 200 and "occupied" not in data and "level" not in data
    for key in ("roof_state", "heater_state", "pump_state", "soil_moisture", "soil_link",
                "irrigation_state", "irrigation_fault", "pump_used_24h_s", "control_source",
                "alarms", "climate_zone"):
        assert key in data, key
    assert len(data["thresholds"]) == 14
    assert data["reset_reason"] == "POWERON" and data["safe_mode"] is False


def test_cold_turns_heater_on_then_hot_opens_roof_and_fan(gh):
    sim, c, clock = gh
    c.get("/mock/temp?value=15")
    clock.tick(5)
    data = get(c, "/api/data")[1]
    assert data["heater_state"] is True and data["roof_state"] is False and data["climate_zone"] == "cold"
    c.get("/mock/temp?value=35")
    clock.tick(5)
    data = get(c, "/api/data")[1]
    assert (data["heater_state"], data["roof_state"], data["fan_state"]) == (False, True, True)


def test_bad_params_are_400(gh):
    _, c, _ = gh
    for url in ("/api/climate", "/api/climate?fan=2", "/api/climate?fan=1&door=1"):
        assert c.get(url).status_code == 400, url


def test_heater_refused_when_sensor_fails(gh):
    _, c, _ = gh
    c.get("/mock/sensor?ok=0")
    code, body = get(c, "/api/climate?heater=1")
    assert code == 409 and "DHT20" in body["error"] and body["heater_state"] is False
    c.get("/mock/sensor?ok=1")


def test_switch_lock(clock):
    """Khóa đổi mặc định 2 s như firmware (FAN_MIN_SWITCH_S): lệnh đảo trong 2 s bị 409."""
    sim = mock_greenhouse.enable(mock_greenhouse.GreenhouseSim(clock=clock))
    assert sim.min_switch_ms == 2000
    sim.set_params({"auto_enabled": False})
    c = mock_node_m.app.test_client()
    try:
        assert c.get("/api/climate?roof=1").status_code == 200
        clock.tick(1)
        code, body = get(c, "/api/climate?roof=0")
        assert code == 409 and body["error"] == "roof doi qua nhanh (< 2 s)"
        clock.tick(1)
        assert c.get("/api/climate?roof=0").status_code == 200
    finally:
        mock_greenhouse.disable()


def test_manual_pump_pulse_and_noop(gh):
    sim, c, clock = gh
    sim.set_params({"auto_enabled": False})
    code, body = get(c, "/api/climate?pump=1")
    assert code == 200 and body["pump_state"] is True
    clock.tick(2)
    assert get(c, "/api/climate?pump=1")[1]["pump_state"] is True   # no-op, không xung mới
    clock.tick(3.5)
    data = get(c, "/api/data")[1]
    assert data["pump_state"] is False and data["pump_used_24h_s"] == 5.0


def test_tank_empty_leads_to_fault_then_resume(gh):
    sim, c, clock = gh
    c.get("/mock/tank?empty=1")
    c.get("/mock/soil?value=20")
    for _ in range(80):                     # 6 xung x (5 s + 30 s) = 210 s
        clock.tick(5)
        data = get(c, "/api/data")[1]
        if data["irrigation_fault"]:
            break
    assert data["irrigation_state"] == "FAULT" and "Irrigation fault" in data["alarms"]
    code, body = get(c, "/api/climate?pump=1")
    assert code == 409 and "FAULT" in body["error"]
    assert get(c, "/api/irrigation/resume") == (200, {"ok": True, "irrigation_state": "PUMPING"})
    assert get(c, "/api/irrigation/resume")[0] == 409


def test_ota_and_budget_refuse_pump(gh):
    sim, c, clock = gh
    sim.set_params({"auto_enabled": False})
    c.get("/mock/ota?on=1")
    assert get(c, "/api/climate?pump=1")[0] == 409
    c.get("/mock/ota?on=0")
    hour = int(clock() * 1000) // irrigation.HOUR_MS
    sim.irr = irrigation.IrrState(buckets=((hour, 120_000),))
    code, body = get(c, "/api/climate?pump=1")
    assert code == 409 and "ngan sach" in body["error"]


def test_soil_offline_and_alarm_hysteresis(gh):
    sim, c, clock = gh
    c.get("/mock/soil_link?on=0")
    data = get(c, "/api/data")[1]
    assert data["soil_moisture"] is None and "Soil sensor offline" in data["alarms"]
    c.get("/mock/soil_link?on=1")
    sim.set_params({"auto_enabled": False})
    c.get("/mock/temp?value=39")
    assert "High temperature" in get(c, "/api/data")[1]["alarms"]
    c.get("/mock/temp?value=37")
    assert "High temperature" in get(c, "/api/data")[1]["alarms"]      # chưa xuống dưới 36
    c.get("/mock/temp?value=35")
    assert "High temperature" not in get(c, "/api/data")[1]["alarms"]


def test_mqtt_off_is_local_fallback_and_params_validation(gh):
    _, c, _ = gh
    c.get("/mock/mqtt?on=0")
    assert get(c, "/api/data")[1]["control_source"] == "local_fallback"
    c.get("/mock/mqtt?on=1")
    assert get(c, "/mock/params?temp_hot=30")[1]["thresholds"]["temp_hot"] == 30.0
    assert c.get("/mock/params?temp_warm=40").status_code == 400     # warm > hot: giữ bộ cũ


def test_gateway_end_to_end_through_mock(gh):
    """gateway RPC -> NodeMClient -> mock Flask (thay requests bằng test client)."""
    sim, c, clock = gh
    sim.set_params({"auto_enabled": False})

    class Resp:
        def __init__(self, r):
            self.status_code, self.text, self._json = r.status_code, r.get_data(as_text=True), r.get_json()

        def json(self):
            return self._json

        def raise_for_status(self):
            return None

    class Session:
        """Chuyển requests sang Flask test client; old_firmware=True giả firmware cũ (404 /api/climate)."""
        old_firmware = False

        def get(self, url, params=None, timeout=None):
            path = url.replace("http://mock", "")
            if self.old_firmware and path.startswith("/api/climate"):
                return Resp(c.get("/khong-co-route"))
            return Resp(c.get(path, query_string=params))

    node = NodeMClient(base_url="http://mock")
    node.session = Session()
    handle = make_rpc_handler(node)
    assert handle("setClimate", {"roof": True, "fan": "on"})["roof_state"] is True
    assert handle("getClimate", None) == {"fan": True, "roof": True, "heater": False, "pump": False}
    assert handle("resumeIrrigation", None) == {"ok": False, "error": "khong o FAULT"}
    assert node.get_data()["roof_state"] is True
    node.session.old_firmware = True
    assert handle("setClimate", {"roof": False})["error"] == NOT_SUPPORTED


def test_long_idle_does_not_inflate_pump_budget(gh):
    """Bơm tay rồi 700 s không ai hỏi: chỉ ghi ~5 s vào ngân sách (không phải ~100 s)."""
    sim, c, clock = gh
    assert get(c, "/api/climate?pump=1")[0] == 200
    clock.tick(700)
    status, data = get(c, "/api/data")
    assert status == 200 and data["pump_state"] is False
    assert data["pump_used_24h_s"] <= sim.irr_params.pulse_ms / 1000 + 0.5
    assert get(c, "/api/climate?pump=1")[0] == 200


def test_sim_methods_hold_lock(gh):
    """Phương thức công khai giữ RLock: luồng khác không chen vào giữa advance()."""
    import threading
    sim, _, _ = gh
    entered = []
    sim.lock.acquire()
    t = threading.Thread(target=lambda: entered.append(sim.snapshot()))
    t.start()
    t.join(0.2)
    assert entered == []
    sim.lock.release()
    t.join(2)
    assert len(entered) == 1


def test_sensor_toggle(gh):
    _, c, _ = gh
    assert get(c, "/mock/sensor?ok=0")[1] == {"sensor_ok": False}
    assert get(c, "/api/data")[1]["temperature"] is None
