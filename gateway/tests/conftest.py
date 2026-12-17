"""conftest.py — Cấu hình chung cho pytest của gateway."""
import sys
from pathlib import Path

# Cho phép "import aggregator" như khi chạy gateway.py trong thư mục gateway/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest


@pytest.fixture(autouse=True)
def _greenhouse_mock_off():
    """Mỗi test bắt đầu và kết thúc ở chế độ phòng: _sim toàn cục không rò sang test sau."""
    import mock_greenhouse
    mock_greenhouse.disable()
    yield
    mock_greenhouse.disable()
