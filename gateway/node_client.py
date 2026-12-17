"""node_client.py — Giao tiếp HTTP với Node M."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

import requests

import config

log = logging.getLogger("node")

# Key bắt buộc của /api/data (firmware nhà kính).
GH_REQUIRED_KEYS = ("temperature", "humidity", "fan_state", "roof_state", "heater_state", "pump_state")
CLIMATE_KEYS = ("fan", "roof", "heater", "pump")
NOT_SUPPORTED = "firmware chua ho tro nha kinh"
UNKNOWN_RESULT = "khong ro ket qua (timeout), kiem tra bang getClimate"


def is_greenhouse(data: dict | None) -> bool:
    return isinstance(data, dict) and "roof_state" in data


@dataclass(frozen=True)
class _Reply:
    status: int | None
    body: dict | None


class NodeMClient:
    def __init__(self, base_url: str = config.NODE_M_URL, timeout: float = config.HTTP_TIMEOUT_S):
        self.base_url = base_url
        self.timeout = timeout
        self.session = requests.Session()  # giữ kết nối TCP, nhanh hơn tạo mới mỗi lần
        self._lock = threading.Lock()

    def _send(self, path: str, params: dict | None = None, retries: int = 2) -> _Reply:
        """GET có thử lại; trả cả mã HTTP để phân biệt 404 / 409 / lỗi mạng."""
        delay = 0.5
        last_status = None   # mã 5xx của lần cuối (giữ để báo lỗi rõ hơn "timeout")
        for attempt in range(retries + 1):
            try:
                with self._lock:
                    r = self.session.get(self.base_url + path, params=params, timeout=self.timeout)
                if 400 <= r.status_code < 500:
                    # Lỗi phía yêu cầu (400 sai tham số, 409 bị từ chối, 404 firmware cũ)
                    log.warning("GET %s bi tu choi: HTTP %d %s", path, r.status_code, r.text[:200])
                    try:
                        body = r.json()
                    except ValueError:
                        body = None
                    return _Reply(r.status_code, body if isinstance(body, dict) else None)
                r.raise_for_status()   # 5xx: lỗi tạm thời phía Node M -> thử lại
                return _Reply(r.status_code, r.json())
            except (requests.RequestException, ValueError) as e:
                response = getattr(e, "response", None)
                last_status = response.status_code if response is not None else None
                log.warning("GET %s loi (lan %d): %s", path, attempt + 1, e)
                if attempt < retries:   # lần cuối thì không cần chờ
                    time.sleep(delay)
                    delay *= 2
        return _Reply(last_status, None)

    def _get(self, path: str, params: dict | None = None, retries: int = 2) -> dict | None:
        """GET có thử lại."""
        reply = self._send(path, params, retries)
        ok = reply.status is not None and 200 <= reply.status < 300
        return reply.body if ok else None

    def get_data(self) -> dict | None:
        """Đọc /api/data."""
        data = self._get("/api/data")
        if data is None:
            return None
        if not isinstance(data, dict):
            log.warning("/api/data khong phai JSON object: %r", data)
            return None
        if not is_greenhouse(data):
            log.warning("/api/data khong co roof_state: firmware Node M khong phai ban nha kinh")
            return None
        missing = [k for k in GH_REQUIRED_KEYS if k not in data]
        if missing:
            # Thiếu key thường do firmware Node M khác phiên bản hợp đồng giao diện.
            log.warning("/api/data thieu key %s", missing)
            return None
        return data

    @staticmethod
    def _command_result(reply: _Reply, one_shot: bool) -> dict:
        """_Reply của lệnh nhà kính -> {"ok": True, ...} hoặc {"ok": False, "error": ...}."""
        if reply.status is None:
            return {"ok": False, "error": UNKNOWN_RESULT if one_shot else "Node M khong phan hoi"}
        if reply.status == 404:
            return {"ok": False, "error": NOT_SUPPORTED}
        if reply.status >= 500:
            suffix = " (khong ro da ap lenh chua, kiem tra bang getClimate)" if one_shot else ""
            return {"ok": False, "error": f"Node M loi HTTP {reply.status}{suffix}"}
        body = reply.body if isinstance(reply.body, dict) else {}
        if 200 <= reply.status < 300 and body.get("ok"):
            return {**body, "ok": True}
        error = body.get("error") or f"Node M tu choi (HTTP {reply.status})"
        return {"ok": False, "error": error}

    def set_climate(self, *, fan: bool | None = None, roof: bool | None = None,
                    heater: bool | None = None, pump: bool | None = None) -> dict:
        """Đổi thiết bị nhà kính."""
        wanted = {"fan": fan, "roof": roof, "heater": heater, "pump": pump}
        params = {k: 1 if v else 0 for k, v in wanted.items() if v is not None}
        if not params:
            return {"ok": False, "error": "can it nhat 1 trong fan, roof, heater, pump"}
        one_shot = pump is True
        reply = self._send("/api/climate", {**params, "src": "gateway"}, retries=0 if one_shot else 1)
        return self._command_result(reply, one_shot)

    def resume_irrigation(self) -> dict:
        """"Cho tưới lại" sau FAULT."""
        return self._command_result(self._send("/api/irrigation/resume", retries=0), one_shot=True)
