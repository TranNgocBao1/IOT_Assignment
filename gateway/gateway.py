"""gateway.py — Chương trình chính của gateway trên PC."""
from __future__ import annotations

import json
import logging
import signal
import time

import config
from aggregator import MinuteAggregator
from coreiot_client import CoreIotClient
from node_client import NodeMClient, is_greenhouse
from offline_queue import OfflineQueue
from rpc_climate import handle_get_climate, handle_resume, handle_set_climate
from storage import CsvStorage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)-8s %(levelname)s %(message)s")
log = logging.getLogger("gateway")

_running = True


def _stop(*_):
    global _running
    _running = False


def make_rpc_handler(node: NodeMClient):
    """Tạo hàm xử lý RPC; truyền vào CoreIotClient."""

    def handle(method: str, params) -> dict:
        if method == "setClimate":
            return handle_set_climate(node, params)
        if method == "getClimate":
            return handle_get_climate(node)
        if method == "resumeIrrigation":
            return handle_resume(node)
        return {"error": f"unknown method {method}"}

    return handle


def node_mode(sample: dict | None) -> str | None:
    """"greenhouse" khi có mẫu nhà kính; None khi Node M offline hoặc không phải firmware nhà kính."""
    return "greenhouse" if is_greenhouse(sample) else None


def write_status(status: dict) -> None:
    tmp = config.STATUS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
    tmp.replace(config.STATUS_FILE)


def main() -> None:
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    node = NodeMClient()
    storage = CsvStorage()
    agg = MinuteAggregator()
    queue = OfflineQueue()
    cloud = CoreIotClient(queue, make_rpc_handler(node))
    cloud.start()
    log.info("gateway chay: Node M=%s, chu ky %.0f s, hang doi ton %d",
             config.NODE_M_URL, config.POLL_INTERVAL_S, len(queue))

    stats = {"polls": 0, "poll_fail": 0, "sent_minutes": 0}

    while _running:
        t0 = time.time()

        sample = node.get_data()
        if sample is None:
            stats["poll_fail"] += 1
        else:
            stats["polls"] += 1
            try:
                storage.append(sample, t0)
            except OSError as e:   # vd. ui_app đang mở file lúc đổi header: thử lại chu kỳ sau
                log.warning("khong ghi duoc CSV: %s", e)
            minute = agg.add(sample, t0)
            if minute:
                log.info("tong hop 1 phut: %s", minute["values"])
                cloud.send_telemetry(minute)
                stats["sent_minutes"] += 1

        # Gửi bù mỗi chu kỳ (không đợi phút sau): vừa có mạng lại là hàng đợi được xả ngay.
        cloud.flush()

        write_status({
            "updated": time.strftime("%Y-%m-%d %H:%M:%S"),
            "node_online": sample is not None,
            "cloud_connected": cloud.connected,
            "queue_len": len(queue),
            "last_sample": sample,
            "node_mode": node_mode(sample),
            **stats,
        })

        elapsed = time.time() - t0
        time.sleep(max(0.0, config.POLL_INTERVAL_S - elapsed))

    cloud.stop()
    log.info("gateway dung")


if __name__ == "__main__":
    main()
