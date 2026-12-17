"""Test gửi bù (flush) của coreiot_client.py bằng MQTT client giả, không cần CoreIOT."""
import json

import paho.mqtt.client as mqtt

from coreiot_client import CoreIotClient
from offline_queue import OfflineQueue


class FakeInfo:
    def __init__(self, rc=mqtt.MQTT_ERR_SUCCESS, acked=True):
        self.rc = rc
        self._acked = acked

    def wait_for_publish(self, timeout=None):
        pass

    def is_published(self):
        return self._acked


class FakeMqtt:
    def __init__(self, infos):
        self.infos = list(infos)
        self.published = []

    def publish(self, topic, payload, qos=0):
        self.published.append((topic, json.loads(payload), qos))
        return self.infos.pop(0)


def make(tmp_path, infos, n_items):
    q = OfflineQueue(tmp_path / "q.jsonl", max_items=100)
    for i in range(n_items):
        q.push({"ts": i, "values": {"samples": i}})
    c = CoreIotClient(q, lambda m, p: {})
    c.client = FakeMqtt(infos)
    c.connected = True
    return c, q


def test_flush_sends_in_batches_and_acks(tmp_path):
    c, q = make(tmp_path, [FakeInfo(), FakeInfo(), FakeInfo()], n_items=5)
    assert c.flush(batch=2) == 5
    assert len(q) == 0
    topic, payload, qos = c.client.published[0]
    assert topic == "v1/devices/me/telemetry" and qos == 1
    assert payload == [{"ts": 0, "values": {"samples": 0}}, {"ts": 1, "values": {"samples": 1}}]


def test_flush_keeps_items_without_puback(tmp_path):
    c, q = make(tmp_path, [FakeInfo(acked=False)], n_items=3)
    assert c.flush() == 0
    assert len(q) == 3   # chưa xác nhận => giữ để gửi lại (at-least-once)


def test_flush_stops_on_publish_error(tmp_path):
    c, q = make(tmp_path, [FakeInfo(), FakeInfo(rc=mqtt.MQTT_ERR_NO_CONN)], n_items=4)
    assert c.flush(batch=2) == 2
    assert len(q) == 2


def test_flush_noop_when_disconnected(tmp_path):
    c, q = make(tmp_path, [], n_items=2)
    c.connected = False
    assert c.flush() == 0 and len(q) == 2
