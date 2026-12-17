# glass-home-iot – Nhà kính thông minh

Đồ án môn IoT: giám sát và điều khiển nhà kính bằng ESP32-S3 (Yolo UNO) và nền tảng CoreIOT. Hệ thống đo nhiệt độ, độ ẩm không khí và độ ẩm đất, tự điều khiển quạt, cửa mái, đèn sưởi và bơm tưới, đồng thời cảnh báo khi vượt ngưỡng.

## Kiến trúc hệ thống

```mermaid
flowchart LR
  SOIL["Cảm biến độ ẩm đất"] --> NS["Node S<br/>ESP32-S3"]
  NS --> PUMP["Bơm tưới"]
  NS <-- "ESP-NOW<br/>độ ẩm đất / lệnh bơm" --> NM["Node M<br/>ESP32-S3"]
  DHT["DHT20"] --> NM
  NM --> ACT["Quạt, cửa mái,<br/>đèn sưởi, LCD"]
  NM <-- "MQTT, RPC, OTA" --> C["CoreIOT<br/>RuleChain, Dashboard, Alarm"]
  WEB["Trình duyệt trong LAN"] <-- "HTTP" --> NM
  GW["Gateway trên PC<br/>Python"] <-- "HTTP" --> NM
  GW <-- "MQTT, RPC" --> C
  GW --> UI["Giao diện Streamlit"]
```

- **Node M** là node chính: đọc DHT20, điều khiển thiết bị, chạy luật tưới, có trang web riêng và kết nối CoreIOT.
- **Node S** đo độ ẩm đất và bật/tắt bơm theo lệnh của Node M.
- **CoreIOT** chạy luật khí hậu (RuleChain), cảnh báo, dashboard và phát hành firmware OTA. Khi mất kết nối CoreIOT quá 60 giây, Node M tự chạy luật khí hậu tại chỗ.
- **Gateway** lấy số liệu từ Node M, lưu CSV, gửi số liệu tổng hợp lên CoreIOT và gửi bù sau khi mất mạng.

## Cấu trúc thư mục

```
.
├── platformio.ini            Cấu hình build chung: yolo_uno_gh (Node M), node_s (Node S)
├── firmware/
│   ├── common/               Gói tin ESP-NOW và phần dùng chung của hai node
│   ├── node_m/
│   │   ├── include/          Header, config.h (chân, chu kỳ), secrets.h.example
│   │   ├── src/              Cảm biến, thiết bị, web server, CoreIOT, OTA, luật nhà kính
│   │   └── partitions_ota.csv
│   ├── node_s/
│   │   ├── include/
│   │   └── src/              Đo độ ẩm đất, điều khiển bơm, ESP-NOW
│   └── test_native/          Test phần C++ thuần trên máy tính
├── gateway/
│   ├── gateway.py            Chương trình chính của gateway
│   ├── ui_app.py             Giao diện Streamlit
│   ├── mock_node_m.py        Node M giả để chạy thử khi không có board
│   ├── greenhouse/           Luật khí hậu, luật tưới, cảnh báo (bản Python)
│   ├── .env.example          Mẫu cấu hình
│   └── tests/
├── coreiot/
│   ├── rulechain/            Script và file import RuleChain
│   ├── dashboard/            File import dashboard
│   └── device/               File import device và device profile
├── tools/                    Sinh file CoreIOT, chuẩn bị OTA, đo độ trễ, xem serial
│   └── tests/
└── scripts/                  Script chạy gateway trên Windows và Linux/macOS
```

## Phân công

| Thành viên | MSSV | Phần phụ trách |
| --- | --- | --- |
| Lê Tuấn Kiệt | 2452632 | Phần cục bộ: ESP-NOW, Node S, web server, driver Node M, gateway và giao diện |
| Trần Ngọc Bảo | 2452144 | Phần cloud: MQTT/CoreIOT, RuleChain, dashboard, cảnh báo, OTA và luật nhà kính |

| Mã | Chức năng | Người làm | Code chính |
| --- | --- | --- | --- |
| T06 | ESP-NOW | Kiệt | `firmware/common/`, `firmware/node_s/`, `firmware/node_m/src/espnow_rx.cpp`, `firmware/node_m/src/pump_remote.cpp` |
| T07 | Web server trên thiết bị | Kiệt | `firmware/node_m/src/web_server.cpp`, `firmware/node_m/include/web_page.h` |
| T08 | Gateway cục bộ | Kiệt | `gateway/gateway.py`, `gateway/node_client.py`, `gateway/aggregator.py`, `gateway/offline_queue.py`, `gateway/storage.py` |
| T10 | Giao diện gateway | Kiệt | `gateway/ui_app.py`, `gateway/ui_greenhouse.py`, `gateway/ui_greenhouse_view.py`, `gateway/gh_scene.py` |
| – | Driver cảm biến, thiết bị, LCD | Kiệt | `firmware/node_m/src/sensor.cpp`, `firmware/node_m/src/actuators.cpp`, `firmware/node_m/src/fan.cpp`, `firmware/node_m/src/gh_display.cpp` |
| T11 | Dashboard CoreIOT | Bảo | `firmware/node_m/src/coreiot.cpp`, `coreiot/dashboard/`, `coreiot/device/` |
| T12 | RuleChain | Bảo | `coreiot/rulechain/` |
| T13 | Cảnh báo ngưỡng | Bảo | `coreiot/rulechain/glass-home.json`, `firmware/node_m/include/greenhouse_alarms.h` |
| T14 | Cập nhật firmware OTA | Bảo | `firmware/node_m/src/ota.cpp`, `firmware/node_m/partitions_ota.csv`, `tools/ota_prepare.py` |
| – | Luật khí hậu và luật tưới | Bảo | `firmware/node_m/src/greenhouse_ctl.cpp`, `gateway/greenhouse/` |

## Cài đặt và chạy

Cần có: PlatformIO, Python 3.10 trở lên và tài khoản CoreIOT.

### 1. Firmware

1. Chép `firmware/node_m/include/secrets.h.example` thành `secrets.h` trong cùng thư mục, rồi điền WiFi và token CoreIOT.
2. Điền địa chỉ MAC của hai board: `NODE_S_MAC` trong `firmware/node_m/include/config.h` và `NODE_M_MAC` trong `firmware/node_s/include/config.h`.
3. Tại thư mục gốc, cắm từng board rồi nạp:

```bash
pio run -e yolo_uno_gh -t upload
pio run -e node_s -t upload
```

Khi Node M đã vào WiFi, mở `http://<IP của Node M>/` để xem trang web trên thiết bị.

### 2. CoreIOT

Import `coreiot/rulechain/glass-home.json`, `coreiot/device/glass-home-profile.json` và `coreiot/dashboard/glass-home-dashboard.json`. Xem thêm `coreiot/rulechain/README_rulechain.md` và `coreiot/device/README_device.md`.

### 3. Gateway (Windows)

```bat
scripts\run_gateway.bat setup
copy gateway\.env.example gateway\.env
```

Điền `NODE_M_URL` và `GATEWAY_TOKEN` trong `gateway/.env`, rồi chạy mỗi lệnh ở một cửa sổ riêng:

```bat
scripts\run_gateway.bat gateway
scripts\run_gateway.bat ui
```

Nếu không có board, chạy thêm `scripts\run_gateway.bat mock` và đặt `NODE_M_URL=http://127.0.0.1:5000`. Trên Linux/macOS dùng `scripts/run_gateway.sh`.

### 4. Chạy test

```bat
scripts\run_gateway.bat test
gateway\.venv\Scripts\python.exe -m pytest tools/tests -q
```

`secrets.h` và `gateway/.env` chứa mật khẩu và token nên không được đưa lên repo.
