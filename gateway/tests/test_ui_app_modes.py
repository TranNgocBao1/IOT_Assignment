"""Smoke test ui_app.py bằng streamlit AppTest: trang nhà kính render và nút điều khiển gọi đúng NodeMClient."""
import json
import time
from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

import config  # noqa: E402
import node_client  # noqa: E402

APP = str(Path(__file__).resolve().parent.parent / "ui_app.py")
GH_SAMPLE = {
    "temperature": 33.0, "humidity": 70.0, "fan_state": False, "roof_state": False, "heater_state": False,
    "pump_state": False, "soil_moisture": 40.0, "soil_link": True, "irrigation_state": "FAULT",
    "irrigation_fault": True, "pump_used_24h_s": 30.0, "control_source": "cloud",
    "alarms": ["Irrigation fault"], "climate_zone": "hot", "thresholds": {}, "fw_version": "mock-gh-1.0.0",
}


@pytest.fixture
def status_file(tmp_path, monkeypatch):
    path = tmp_path / "gateway_status.json"
    monkeypatch.setattr(config, "STATUS_FILE", path)

    def write(sample, mode):
        path.write_text(json.dumps({"updated": time.strftime("%Y-%m-%d %H:%M:%S"), "node_online": True,
                                    "cloud_connected": True, "queue_len": 0, "last_sample": sample,
                                    "node_mode": mode}), encoding="utf-8")
    return write


@pytest.fixture
def calls(monkeypatch):
    log = []
    monkeypatch.setattr(node_client.NodeMClient, "set_climate",
                        lambda self, **kw: log.append(("set_climate", kw)) or {"ok": True})
    monkeypatch.setattr(node_client.NodeMClient, "resume_irrigation",
                        lambda self: log.append(("resume", {})) or {"ok": True})
    return log


def test_page_without_data_does_not_crash(status_file):
    status_file(None, None)
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert "Mở mái" in [b.label for b in at.button]


def test_page_without_status_file(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STATUS_FILE", tmp_path / "missing.json")
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception


def test_greenhouse_page_and_controls(status_file, calls):
    status_file(GH_SAMPLE, "greenhouse")
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    buttons = {b.label: b for b in at.button}
    assert {"Mở mái", "Bật quạt", "Bật sưởi", "Bơm 1 xung", "Dừng bơm",
            "Cho tưới lại (đã kiểm tra bể nước)"} <= set(buttons)
    buttons["Mở mái"].click().run()
    assert ("set_climate", {"roof": True}) in calls
    at.button(key="gh_pump_on").click().run()
    assert ("set_climate", {"pump": True}) in calls
    assert at.button(key="gh_pump_on").disabled        # khóa chống bấm đúp
    at.button(key="gh_resume").click().run()
    assert ("resume", {}) in calls
    assert not at.exception


def test_greenhouse_resume_hidden_without_fault(status_file):
    status_file({**GH_SAMPLE, "irrigation_state": "IDLE", "irrigation_fault": False, "alarms": []},
                "greenhouse")
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert "gh_resume" not in {b.key for b in at.button}


def test_greenhouse_charts_tolerate_text_cells(status_file, monkeypatch):
    """CSV cũ có ô chuỗi/rỗng ở cột số: biểu đồ ép về số, không lỗi."""
    import pandas as pd
    import storage
    df = pd.DataFrame({"ts": pd.date_range(pd.Timestamp.now() - pd.Timedelta("1min"), periods=3, freq="5s"),
                       "temperature": ["25.0", "", "bad"], "humidity": [60, 61, None],
                       "soil_moisture": ["True", "40", "41"]})
    monkeypatch.setattr(storage.CsvStorage, "read_recent", lambda self, n=720: df)
    status_file(GH_SAMPLE, "greenhouse")
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
