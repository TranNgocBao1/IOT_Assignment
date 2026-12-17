# Import device profile và device cho chế độ nhà kính

Hai file thay cho bước 2–4 của `docs/HuongDan_CoreIOT_NhaKinh.pdf`. **Import profile trước, device sau.**

| File | Import ở đâu | Làm gì |
| --- | --- | --- |
| `glass-home-profile.json` | Profiles → Device profiles → **+** → **Import device profile** | tạo profile `glass-home-profile`, Default rule chain = chain `glass-home` |
| `climate-node-m-glasshome.csv` | Entities → Devices → **+** → **Import device** | chuyển device `climate-node-m` sang profile mới + ghi 14 shared attributes |

## 1. Profile (`glass-home-profile.json`)

- `defaultRuleChainId` = `420d4550-f3a7-11f1-bf78-4164591af315`, lấy từ URL chain `glass-home` trên tài khoản CoreIOT hiện tại
  (`app.coreiot.io/ruleChains/<id>`). Import lại chain thì id đổi: sửa id trong file, hoặc sau khi import mở profile → Edit → chọn lại Default rule chain `glass-home`.
- Kiểm tra sau khi import: mở profile → tab **Details** phải ghi Default rule chain `glass-home`; tab **Alarm rules** trống.

## 2. Device (`climate-node-m-glasshome.csv`)

File **không** có cột access token, nên token cũ của `climate-node-m` (trong `secrets.h`) giữ nguyên.

Các bước trong hộp thoại Import device:
1. Chọn file CSV.
2. Cấu hình: Delimiter `,` · tick **First line contains column names** · tick **Update entities** (bắt buộc, vì device `climate-node-m` đã có).
3. Chọn kiểu cột:
   - `name` → **Name**
   - `type` → **Type** (= device profile)
   - 14 cột còn lại (`temp_cold` … `auto_enabled`) → **Shared attribute**
4. Bấm Import. Kết quả phải là "Updated: 1".

Kiểm tra: device `climate-node-m` → Details: Device profile = `glass-home-profile`; Attributes → Shared attributes: đủ 14 key
(`auto_enabled` = true kiểu Boolean, `hyst_temp` = 1.5; các số nguyên như 18 được lưu kiểu Long, firmware và chain đều đọc được).

Nếu import tạo ra device **mới** tên `climate-node-m` thay vì cập nhật (quên tick Update entities, hoặc tên gõ khác) thì xóa device mới đó,
vì nó có token khác và dashboard sẽ tìm nhầm.

Quay lại chế độ phòng: đổi Device profile của `climate-node-m` về `climate-node-m-profile` bằng tay (mục 10 của PDF).
