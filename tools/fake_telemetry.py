"""fake_telemetry.py — Gửi telemetry GIẢ lên CoreIOT để dựng dashboard và test RuleChain / cảnh báo khi chưa có phần cứng."""
from __future__ import annotations

import argparse
import json
import random
import time
from dataclasses import dataclass, field

ROOM_SCENARIOS = ("rise", "empty", "leave", "steady")
GH_SCENARIOS = ("cold", "hot", "humid", "dry_air", "dry_soil", "tank_empty", "soil_offline")

SOIL_DRY, SOIL_TARGET, MAX_PULSES, PULSE_S, SOIL_GAIN = 35.0, 60.0, 6, 5, 6.0


def scenario_values(name: str):
    """Kịch bản phòng: sinh lần lượt (temperature, occupied)."""
    if name == "rise":
        up = [27 + i * 0.5 for i in range(19)]          # 27.0 -> 36.0
        for t in up + up[::-1]:
            yield t, True
    elif name == "empty":
        for i in range(10):
            yield 31 + i * 0.2, False
    elif name == "leave":
        for _ in range(8):
            yield 32.0, True
        for _ in range(8):
            yield 32.0, False
    elif name == "steady":
        for _ in range(30):
            yield round(29 + random.uniform(-0.8, 0.8), 1), True
    else:
        raise SystemExit(f"scenario khong hop le: {name}")


def _ramp(a: float, b: float, step: float) -> list[float]:
    n = int(round(abs(b - a) / step))
    sign = 1 if b >= a else -1
    up = [round(a + sign * step * i, 1) for i in range(n + 1)]
    return up + up[-2::-1]


def gh_frames(name: str) -> list[dict]:
    """Kịch bản nhà kính: danh sách khung, mỗi khung ghi đè đầu vào của thiết bị giả."""
    base = {"temperature": 25.0, "humidity": 65.0, "soil_drift": 0.0, "soil_link": True, "tank_empty": False}
    if name == "cold":
        return [{**base, "temperature": t} for t in _ramp(20, 10, 1)]
    if name == "hot":
        return [{**base, "temperature": t} for t in _ramp(26, 40, 1)]
    if name == "humid":
        return [{**base, "humidity": h} for h in _ramp(80, 97, 1)]
    if name == "dry_air":
        return [{**base, "humidity": h} for h in _ramp(60, 35, 2.5)]
    if name == "dry_soil":
        return [{**base, "soil_start": 40.0, "soil_drift": -1.5}] + [{**base, "soil_drift": -1.5}] * 29
    if name == "tank_empty":
        return [{**base, "soil_start": 26.0, "soil_drift": -1.0, "tank_empty": True}] + \
               [{**base, "soil_drift": -1.0, "tank_empty": True}] * 19
    if name == "soil_offline":
        return [{**base, "soil_link": False}] * 8 + [base] * 4
    raise SystemExit(f"scenario khong hop le: {name}")


def _bool(v) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str) and v.strip().lower() in ("true", "1", "on", "false", "0", "off"):
        return v.strip().lower() in ("true", "1", "on")
    return None


@dataclass
class FakeDevice:
    """Node M giả: giữ trạng thái thiết bị, sinh payload, đáp RPC."""
    greenhouse: bool = True
    fan: bool = False
    roof: bool = False
    heater: bool = False
    soil: float = 45.0
    fault: bool = False
    pulses: int = 0
    pump_used_s: float = 0.0
    temperature: float | None = 25.0
    _manual_pump: bool = False
    _watering: bool = False      # đang trong một đợt tưới tự động (tới SOIL_TARGET)
    _last: dict = field(default_factory=dict)

    def _irrigate(self, frame: dict) -> bool:
        """Tưới rút gọn mỗi khung: 1 khung bơm = 1 xung."""
        manual, self._manual_pump = self._manual_pump, False
        auto = False
        if frame["soil_link"] and not self.fault:
            if self.soil < SOIL_DRY:
                self._watering = True
            auto = self._watering
        else:
            self._watering = False
        if not (manual or auto):
            return False
        self.pump_used_s += PULSE_S
        if not frame["tank_empty"]:
            self.soil = min(100.0, self.soil + SOIL_GAIN)
        if not auto:
            return True
        if self.soil >= SOIL_TARGET:
            self._watering, self.pulses = False, 0
            return True
        self.pulses += 1
        if self.pulses >= MAX_PULSES and frame["tank_empty"]:
            self.fault, self._watering = True, False
        return True

    def payload(self, frame: dict) -> dict:
        """Payload telemetry nhà kính cho một khung."""
        if "soil_start" in frame:
            self.soil = frame["soil_start"]
        self.soil = max(0.0, min(100.0, self.soil + frame["soil_drift"]))
        self.temperature = frame["temperature"]
        pump = self._irrigate(frame)
        out = {
            "temperature": frame["temperature"], "humidity": frame["humidity"],
            "fan_state": self.fan, "roof_state": self.roof, "heater_state": self.heater, "pump_state": pump,
            "soil_link": frame["soil_link"], "irrigation_fault": self.fault,
            # Xung thứ 6 vẫn là PUMPING; FAULT báo từ khung sau, khi bơm đã tắt (như firmware).
            "irrigation_state": "PUMPING" if pump else ("FAULT" if self.fault else "IDLE"),
            "pump_used_24h_s": self.pump_used_s, "control_source": "cloud", "fw_version": "fake-gh",
        }
        if frame["soil_link"]:
            out["soil_moisture"] = round(self.soil)
        self._last = out
        return out

    def handle_rpc(self, method: str, params) -> dict:
        if method == "setFan":
            on = _bool(params.get("on") if isinstance(params, dict) else params)
            if on is None:
                return {"error": "params phai la true/false"}
            self.fan = on
            return {"ok": True, "fan_state": self.fan}
        if method == "setClimate":
            return self._set_climate(params)
        if method == "getClimate":
            return {"fan": self.fan, "roof": self.roof, "heater": self.heater,
                    "pump": bool(self._last.get("pump_state")) or self._manual_pump}
        if method == "resumeIrrigation":
            if not self.fault:
                return {"ok": False, "error": "khong o FAULT"}
            self.fault, self.pulses = False, 0
            return {"ok": True, "irrigation_state": "IDLE"}
        return {"ok": True}

    def _set_climate(self, params) -> dict:
        if not isinstance(params, dict):
            return {"error": "params phai la object"}
        wanted = {}
        for key in ("fan", "roof", "heater", "pump"):
            if key in params:
                value = _bool(params[key])
                if value is None:
                    return {"error": f"{key} phai la true/false"}
                wanted[key] = value
        if not wanted:
            return {"error": "can it nhat 1 trong fan, roof, heater, pump"}
        if wanted.get("heater") and self.temperature is None:
            return {"error": "DHT20 loi: khong bat suoi"}
        if wanted.get("pump") and self.fault:
            return {"error": "tuoi dang FAULT"}
        for key in ("fan", "roof", "heater"):
            if key in wanted:
                setattr(self, key, wanted[key])
        if "pump" in wanted:
            self._manual_pump = wanted["pump"]   # pump=false hủy xung tay đang chờ
            if not wanted["pump"]:
                self._watering = False
        return {"ok": True, "fan_state": self.fan, "roof_state": self.roof,
                "heater_state": self.heater, "pump_state": self._manual_pump}


def room_payloads(device: FakeDevice, name: str):
    for temp, occupied in scenario_values(name):
        yield {"temperature": temp, "humidity": 63, "occupied": occupied,
               "fan_state": device.fan, "fw_version": "fake"}


def main():
    import paho.mqtt.client as mqtt

    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="app.coreiot.io")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--token", required=True)
    ap.add_argument("--scenario", default="rise", choices=ROOM_SCENARIOS + GH_SCENARIOS)
    ap.add_argument("--interval", type=float, default=5)
    a = ap.parse_args()

    device = FakeDevice(greenhouse=a.scenario in GH_SCENARIOS)
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    c.username_pw_set(a.token)

    def on_message(client, userdata, msg):
        req_id = msg.topic.rsplit("/", 1)[-1]
        try:
            req = json.loads(msg.payload)
        except ValueError:
            return
        resp = device.handle_rpc(req.get("method"), req.get("params"))
        print(f"  <- RPC {req.get('method')} {req.get('params')} => {resp}")
        client.publish(f"v1/devices/me/rpc/response/{req_id}", json.dumps(resp))

    c.on_message = on_message
    c.connect(a.host, a.port, 30)
    c.subscribe("v1/devices/me/rpc/request/+")
    c.loop_start()

    payloads = (device.payload(f) for f in gh_frames(a.scenario)) if device.greenhouse \
        else room_payloads(device, a.scenario)
    for payload in payloads:
        c.publish("v1/devices/me/telemetry", json.dumps(payload))
        print(f"-> {payload}")
        time.sleep(a.interval)

    c.loop_stop()
    c.disconnect()


if __name__ == "__main__":
    main()
