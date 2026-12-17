"""Test hàng đợi gửi bù lưu trên đĩa (offline_queue.py)."""
from offline_queue import OfflineQueue


def item(i):
    return {"ts": 1_700_000_000_000 + i * 60_000, "values": {"temperature_avg_1m": 28 + i}}


def test_fifo_peek_ack(tmp_path):
    q = OfflineQueue(tmp_path / "q.jsonl", max_items=100)
    for i in range(5):
        q.push(item(i))
    assert len(q) == 5
    assert q.peek_batch(2) == [item(0), item(1)]   # FIFO
    assert len(q) == 5                             # peek không xóa
    q.ack(2)
    assert q.peek_batch(10) == [item(2), item(3), item(4)]


def test_survives_restart(tmp_path):
    path = tmp_path / "q.jsonl"
    q = OfflineQueue(path, max_items=100)
    for i in range(3):
        q.push(item(i))
    q.ack(1)
    q2 = OfflineQueue(path, max_items=100)   # "khởi động lại gateway"
    assert q2.peek_batch(10) == [item(1), item(2)]


def test_drop_oldest_when_full(tmp_path):
    q = OfflineQueue(tmp_path / "q.jsonl", max_items=3)
    for i in range(5):
        q.push(item(i))
    assert q.peek_batch(10) == [item(2), item(3), item(4)]


def test_corrupt_line_is_skipped(tmp_path):
    path = tmp_path / "q.jsonl"
    path.write_text('{"ts": 1, "values": {}}\n{hong\n\n{"ts": 2, "values": {}}\n', encoding="utf-8")
    q = OfflineQueue(path, max_items=100)
    assert [x["ts"] for x in q.peek_batch(10)] == [1, 2]


def test_ack_zero_or_more_than_len(tmp_path):
    q = OfflineQueue(tmp_path / "q.jsonl", max_items=100)
    q.push(item(0))
    q.ack(0)
    assert len(q) == 1
    q.ack(10)
    assert len(q) == 0


def test_no_tmp_file_left(tmp_path):
    q = OfflineQueue(tmp_path / "q.jsonl", max_items=100)
    q.push(item(0))
    assert not (tmp_path / "q.tmp").exists()   # ghi nguyên tử: file tạm đã được đổi tên
