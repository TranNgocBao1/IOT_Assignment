"""mock_node_m.py — Node M GIẢ (bản nhà kính) bằng Flask, để làm gateway (M7) và giao diện (M8)"""
from __future__ import annotations

import re
from pathlib import Path

from flask import Flask, Response, jsonify, request

import mock_greenhouse

app = Flask(__name__)
app.register_blueprint(mock_greenhouse.bp)

WEB_PAGE_H = Path(__file__).resolve().parent.parent / "firmware" / "node_m" / "include" / "web_page.h"
_RAW_LITERAL = re.compile(r'R"rawliteral\((.*?)\)rawliteral"', re.S)


def _flag(name: str) -> bool:
    """Tham số bật/tắt của /mock/*: chỉ "0" là tắt."""
    return request.args.get(name) != "0"


@app.get("/")
def index():
    """Trả trang INDEX_HTML lấy từ web_page.h (đọc lại mỗi lần để thấy ngay chỗ vừa sửa)."""
    try:
        match = _RAW_LITERAL.search(WEB_PAGE_H.read_text(encoding="utf-8"))
    except OSError as exc:
        return Response(f"Khong doc duoc {WEB_PAGE_H}: {exc}", status=503, mimetype="text/plain")
    if match is None:
        return Response("Khong tim thay INDEX_HTML trong web_page.h", status=503, mimetype="text/plain")
    return Response(match.group(1), mimetype="text/html; charset=utf-8")


@app.get("/api/data")
def api_data():
    return jsonify(mock_greenhouse.current().snapshot())


@app.get("/api/fan")
def api_fan():
    on = request.args.get("on")
    if on not in ("0", "1"):
        return jsonify(error="on phai la 0 hoac 1"), 400
    status, body = mock_greenhouse.current().command(fan=on == "1")
    return jsonify(ok=body["ok"], fan_state=body["fan_state"]), status


@app.get("/mock/temp")
def mock_temp():
    """/mock/temp?value=36 ép nhiệt độ; sau đó nhiệt độ lại trôi theo mô phỏng."""
    try:
        value = float(request.args.get("value", ""))
    except ValueError:
        return jsonify(error="value phai la so"), 400
    sim = mock_greenhouse.current()
    with sim.lock:
        sim.advance()
        sim.temp = min(50.0, max(0.0, value))
        return jsonify(temperature=sim.temp)


@app.get("/mock/sensor")
def mock_sensor():
    """/mock/sensor?ok=0: DHT20 lỗi, /api/data trả temperature/humidity = null."""
    sim = mock_greenhouse.current()
    with sim.lock:
        sim.advance()
        sim.sensor_ok = _flag("ok")
        return jsonify(sensor_ok=sim.sensor_ok)


@app.get("/mock/mqtt")
def mock_mqtt():
    """/mock/mqtt?on=0: giả lập mất kết nối CoreIOT."""
    sim = mock_greenhouse.current()
    with sim.lock:
        sim.advance()
        sim.mqtt = _flag("on")
        return jsonify(mqtt=sim.mqtt)


if __name__ == "__main__":
    mock_greenhouse.current()
    print("mock Node M: nha kinh (http://127.0.0.1:5000)")
    app.run(host="0.0.0.0", port=5000, debug=False)
