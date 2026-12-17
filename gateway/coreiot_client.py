"""coreiot_client.py — Kết nối MQTT của gateway tới CoreIOT."""
from __future__ import annotations

import json
import logging
import threading
from typing import Callable

import paho.mqtt.client as mqtt

import config
from offline_queue import OfflineQueue

log = logging.getLogger("coreiot")

TOPIC_TELEMETRY = "v1/devices/me/telemetry"
TOPIC_RPC_REQ = "v1/devices/me/rpc/request/+"
TOPIC_RPC_RESP = "v1/devices/me/rpc/response/{}"
PUBACK_TIMEOUT_S = 5

RpcHandler = Callable[[str, object], dict]   # (method, params) -> dict trả lời


class CoreIotClient:
    def __init__(self, queue: OfflineQueue, rpc_handler: RpcHandler):
        self.queue = queue
        self.rpc_handler = rpc_handler
        self.connected = False
        # flush() có thể được gọi từ nhiều chỗ; khóa để 2 lần flush không gửi trùng 1 lô.
        self._flush_lock = threading.Lock()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="climate-gateway-py")
        # ThingsBoard: username = access token, không có password
        self.client.username_pw_set(config.GATEWAY_TOKEN)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)

    # ---------------------------------------------------------------- kết nối
    def start(self) -> None:
        if not config.GATEWAY_TOKEN:
            raise RuntimeError("Chua dat GATEWAY_TOKEN trong .env")
        self.client.connect_async(config.COREIOT_HOST, config.COREIOT_PORT, keepalive=30)
        self.client.loop_start()

    def stop(self) -> None:
        # disconnect() trước khi dừng vòng mạng để gói DISCONNECT kịp gửi đi (ngắt gọn).
        self.client.disconnect()
        self.client.loop_stop()

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code != 0:
            log.error("ket noi CoreIOT that bai: %s", reason_code)
            return
        self.connected = True
        log.info("da ket noi CoreIOT")
        # Subscribe lại mỗi lần kết nối: phiên mới (clean session) không nhớ subscription cũ.
        client.subscribe(TOPIC_RPC_REQ, qos=1)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.connected = False
        log.warning("mat ket noi CoreIOT: %s", reason_code)

    # ---------------------------------------------------------------- RPC
    def _on_message(self, client, userdata, msg):
        if not msg.topic.startswith("v1/devices/me/rpc/request/"):
            return
        req_id = msg.topic.rsplit("/", 1)[-1]
        try:
            req = json.loads(msg.payload.decode())
        except ValueError:
            log.warning("RPC JSON loi: %r", msg.payload)
            return
        method = req.get("method", "")
        params = req.get("params")
        log.info("RPC %s %s", method, params)
        try:
            resp = self.rpc_handler(method, params)
        except Exception as e:  # lỗi trong handler không được làm chết luồng MQTT
            log.exception("RPC %s loi", method)
            resp = {"error": str(e)}
        client.publish(TOPIC_RPC_RESP.format(req_id), json.dumps(resp), qos=1)

    # ---------------------------------------------------------------- gửi
    def send_telemetry(self, item: dict) -> None:
        """item = {"ts": ms, "values": {...}}."""
        self.queue.push(item)
        self.flush()

    def flush(self, batch: int = 50) -> int:
        """Gửi bù các phần tử đang chờ."""
        if not self.connected:
            return 0
        sent = 0
        with self._flush_lock:
            while self.connected:
                items = self.queue.peek_batch(batch)
                if not items:
                    break
                # ThingsBoard nhận được mảng [{"ts":..,"values":..}, ...] trong 1 lần publish
                info = self.client.publish(TOPIC_TELEMETRY, json.dumps(items), qos=1)
                if info.rc != mqtt.MQTT_ERR_SUCCESS:
                    break
                try:
                    info.wait_for_publish(timeout=PUBACK_TIMEOUT_S)
                except (RuntimeError, ValueError) as e:
                    log.warning("gui bu that bai: %s", e)
                    break
                if not info.is_published():
                    log.warning("chua nhan PUBACK, giu %d phan tu de gui lai", len(items))
                    break
                self.queue.ack(len(items))
                sent += len(items)
        if sent:
            log.info("da gui %d phan tu len CoreIOT (con %d trong hang doi)", sent, len(self.queue))
        return sent
