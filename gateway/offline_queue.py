"""offline_queue.py — Hàng đợi gửi bù khi mất internet."""
from __future__ import annotations

import json
import threading
from pathlib import Path

import config


class OfflineQueue:
    def __init__(self, path: Path = config.QUEUE_FILE, max_items: int = config.QUEUE_MAX_ITEMS):
        self.path = path
        self.max_items = max_items
        self._lock = threading.Lock()
        self._items: list[dict] = self._load()

    def _load(self) -> list[dict]:
        if not self.path.exists():
            return []
        items = []
        with self.path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    items.append(json.loads(line))
                except json.JSONDecodeError:
                    # Dòng hỏng (ghi dở khi mất điện, sửa tay...): bỏ 1 dòng, giữ phần còn lại.
                    continue
        # File có thể lớn hơn giới hạn nếu QUEUE_MAX_ITEMS bị giảm giữa 2 lần chạy.
        return items[-self.max_items:] if self.max_items > 0 else items

    def _save(self) -> None:
        # Ghi ra file tạm rồi đổi tên => không hỏng file nếu tắt giữa chừng (atomic replace)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for it in self._items:
                f.write(json.dumps(it) + "\n")
        tmp.replace(self.path)

    def push(self, item: dict) -> None:
        with self._lock:
            self._items.append(item)
            # Đầy thì bỏ phần tử CŨ NHẤT: số liệu mới có giá trị hơn khi mất mạng lâu.
            overflow = len(self._items) - self.max_items
            if overflow > 0:
                del self._items[:overflow]
            self._save()

    def peek_batch(self, k: int = 50) -> list[dict]:
        with self._lock:
            return list(self._items[:k])

    def ack(self, k: int) -> None:
        with self._lock:
            if k <= 0:
                return
            del self._items[:k]
            self._save()

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)
