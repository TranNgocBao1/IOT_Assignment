# RuleChain cho Node M (module M5)

Dựng trong CoreIOT: **Rule chains → + → tên `room-climate`**, gán làm rule chain của Device profile chứa `climate-node-m`. Hướng dẫn bấm từng bước: [docs/coreiot_setup.md](../../docs/coreiot_setup.md).

**Cách nhanh:** **Rule chains → + → Import rule chain** → [`room-climate-alarm.json`](room-climate-alarm.json) (hoặc [`room-climate-alarm-tbel.json`](room-climate-alarm-tbel.json) khi CoreIOT tắt JavaScript). Đủ sơ đồ bên dưới, có cả cảnh báo 04/05 → Create/Clear alarm. Chain tên `room-climate-alarm`. **Không** thêm Alarm rules trong Device profile (sẽ ra alarm trùng).

Hai file này được SINH từ các file `.js` bên dưới bằng `python tools/build_rulechain_json.py`, đừng sửa tay; `tools/tests/test_build_rulechain_json.py` kiểm tra file JSON còn khớp `.js`.

Sơ đồ (giống sơ đồ 5.1 của HuongDan_CoreIOT). File JSON có thêm node Device Profile ở đầu, đường `RPC Request to Device` → RPC call request như Root mặc định, và `Save timeseries` chạy song song với `Originator attributes` (cùng nhãn `Post telemetry`).

```
[Input]
   │
[Message type switch] ── Post telemetry ──┬──► [Save timeseries]   (GIỮ node này của rule chain mặc định)
                                          │
                                          ▼
                              [Originator attributes]  (Shared: temp_on, temp_off, temp_alarm)
                                          │
             ┌───────────────────┬────────┴─────────────┬────────────────────────┐
             ▼                   ▼                      ▼                        ▼
 [Script 01_filter_fan_on] [Script 02_filter_fan_off] [Script 04_filter_alarm] [Script 05_filter_alarm_clear]
             │ True              │ True                 │ True                   │ True
             └─────────┬─────────┘                      ▼                        ▼
                       ▼                          [Create alarm]           [Clear alarm]
         [Transform 03_transform_rpc_fan]          "High temperature"       "High temperature"
           (params = !fan_state, dùng chung)            │
                       ▼                                ▼
               [RPC call request]               (Notification / email)
```

| File | Loại node | Vào (nhãn) | Ra (nhãn) |
| --- | --- | --- | --- |
| `01_filter_fan_on.js` | Filter → Script | Originator attributes (`Success`) | 03 (`True`) |
| `02_filter_fan_off.js` | Filter → Script | Originator attributes (`Success`) | 03 (`True`) |
| `03_transform_rpc_fan.js` | Transformation → Script | 01, 02 (`True`) | RPC call request (`Success`) |
| `04_filter_alarm.js` | Filter → Script | Originator attributes (`Success`) | Create alarm (`True`) |
| `05_filter_alarm_clear.js` | Filter → Script | Originator attributes (`Success`) | Clear alarm (`True`) |

Lưu ý:
- **Giữ node `Save timeseries`** của rule chain mặc định, nếu không dashboard sẽ trống.
- Trong node `Originator attributes`, các key shared được đưa vào metadata với tiền tố `shared_` (vd. `shared_temp_on`). Kiểm tra bằng nút **Debug** của node.
- **Một node 03 dùng chung cho cả hai nhánh**: nhánh BẬT chỉ đi qua khi `fan_state=false` nên `params = true`; nhánh TẮT chỉ đi qua khi `fan_state=true` nên `params = false`.
- **Cảnh báo dùng 2 filter riêng (04 tạo, 05 xóa)**, không nối nhánh False của 04 vào Clear alarm, vì như vậy sẽ mất vùng trễ 1 °C. Không dùng thêm Alarm rules trong Device profile (sẽ ra alarm trùng).
- Script viết cho **JavaScript** (`var`, so sánh, `parseFloat`). Ở TBEL phải đổi `parseFloat` thành `parseDouble` (các bản `-tbel.json` đã đổi sẵn).
- Test bằng `tools/fake_telemetry.py` trước (kịch bản `rise`, `empty`, `leave`, `steady`), sau đó mới test với cảm biến thật.
- Chụp ảnh rule chain và màn hình alarm để đưa vào báo cáo.

---

# Chain nhà kính `glass-home` (Phase 2)

File import: `glass-home.json` (JavaScript) hoặc `glass-home-tbel.json` (khi CoreIOT tắt JavaScript). **Không sửa tay**: sinh bằng
`python tools/build_glasshome_json.py` (`--check` để kiểm tra). Luật khí hậu lấy nguyên văn từ `10–12_gh_*.js`;
14 script cảnh báo được sinh từ bảng ngưỡng của `gateway/greenhouse/soil_alarms.py` (một nguồn duy nhất).

```
Device Profile → Message Type Switch ─Post telemetry→ Save Timeseries
                                     ─Post attributes→ Save Client Attributes
                                     ─Post telemetry→ Originator attributes (14 shared key)
                                     ─RPC Request to Device→ RPC call request
Originator attributes → gh_decision (10) → gh_changed (11) ─True→ gh_rpc (12) → RPC call request
                      → <alarm>_create ─True→ Create alarm: <type>     (x7)
                      → <alarm>_clear  ─True→ Clear alarm: <type>      (x7)
```

| Alarm | Tạo | Xóa | Mức | Key |
| --- | --- | --- | --- | --- |
| High temperature | > 38 | < 36 | CRITICAL | `temperature` |
| Low temperature | < 12 | > 14 | CRITICAL | `temperature` |
| High humidity | > 95 | < 90 | MAJOR | `humidity` |
| Low humidity | < 40 | > 45 | MAJOR | `humidity` |
| Dry soil | < 20 | > 25 | MAJOR | `soil_moisture` |
| Irrigation fault | `true` | `false` | CRITICAL | `irrigation_fault` |
| Soil sensor offline | `false` | `true` | WARNING | `soil_link` |

Thiếu key thì cả filter tạo và xóa đều trả false, alarm giữ nguyên. "Dry soil" còn bỏ qua khi `soil_link = false`.
Vì vậy `irrigation_fault` và `soil_link` phải luôn có trong telemetry.

## Dùng

1. Rule chains → **+** → Import → chọn `glass-home.json` → Save. Đây là chain **riêng**, không đè `room-climate-alarm`.
2. Thử từng node script bằng **Test script function** trước khi chạy thật (bản TBEL chưa được thử trên CoreIOT). In script alarm để dán:
   `python tools/build_glasshome_json.py --print-script dry_soil_create`. Bộ msg thử gợi ý:
   - `gh_decision`: `{"temperature": 33, "humidity": 60, "roof_state": false, "fan_state": false, "heater_state": false}` → `gh_roof=true, gh_fan=true, gh_changed=true`.
   - `gh_decision`, thiếu `roof_state` → `gh_changed=false`.
   - `high_temperature_create`: `{"temperature": 38.5}` → true; `{}` → false.
3. Chỉ gán `glass-home` làm **Default rule chain** của device profile nhà kính khi firmware Node M đã gửi `roof_state`, `heater_state` và hiểu `setClimate` (Phase 5). Không gán cả `room-climate-alarm` và `glass-home` cho một profile: cả hai đều có alarm "High temperature" (chain cũ MAJOR theo `temp_alarm`, mặc định 35/34; chain mới CRITICAL 38/36).

## Lưu ý

- RuleChain không gửi `pump` và không chuyển `resumeIrrigation`: tưới do Node M tự quyết, widget dashboard gọi RPC thẳng tới device qua nhánh "RPC Request to Device".
- Lệnh tay cửa/quạt/sưởi trên dashboard sẽ bị luật tự động đảo lại ở gói telemetry kế tiếp (≤ 5 s) nếu `auto_enabled = true`. Muốn điều khiển tay thì đặt `auto_enabled = false`.
- Node M từ chối một lệnh (sưởi khi DHT20 lỗi, khóa đổi nhanh) thì RuleChain gửi lại mỗi 5 s cho tới khi trạng thái khớp.
- Bản TBEL: kiểm NaN bằng `x == x` và `parseDouble` với chuỗi lạ chưa được thử trên CoreIOT; dùng Test script function trước.
- `setClimate` luôn gửi đủ `fan`, `roof`, `heater`. Firmware có khóa đổi nhanh 2 s (`FAN_MIN_SWITCH_MS`, áp cho quạt, mái, sưởi): còn khóa thì từ chối CẢ lệnh (409, không áp key nào); telemetry kế tiếp vẫn khác nên RuleChain gửi lại.
