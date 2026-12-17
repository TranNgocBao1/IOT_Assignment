// config.h — Hằng số cấu hình Node M (chân, chu kỳ, ngưỡng mặc định); không chứa bí mật — bí mật để trong secrets.h.
#pragma once
#include <stdint.h>

#ifndef FW_TITLE
#define FW_TITLE "climate-node-m"
#endif
#ifndef FW_VERSION
#define FW_VERSION "0.0.0-dev"
#endif

#define PIN_I2C_SDA        11
#define PIN_I2C_SCL        12
// Quạt mini USB ở kênh 2 của module USB 2 kênh, cổng D10-D9 -> D10 = GPIO 21.
#define PIN_FAN_RELAY      21
#define RELAY_ACTIVE_LOW   false
#define FAN_SOFTSTART        1
#define FAN_LEDC_CHANNEL     6       // không dùng kênh 5: chung timer với servo
#define MOTOR_PWM_FREQ_HZ    1000    // như analogWrite mặc định
#define MOTOR_PWM_RES_BITS   8
#define MOTOR_SOFTSTART_MS   800
// PWM tối đa quạt: 180 bình thường, 120 sau BROWNOUT; cấp nguồn 5 V >= 2 A.
#define FAN_PWM_MAX          180
#define FAN_SAFE_PWM_MAX     120

// ----------------------------- Chu kỳ (ms) -----------------------------------
#define SENSOR_INTERVAL_MS     2000   // DHT20: không nên đọc nhanh hơn 1 lần/giây
#define TELEMETRY_INTERVAL_MS  5000   // gửi CoreIOT mỗi 5 s
// Vùng khí hậu (lạnh/ấm/nóng/khô/ẩm) đổi thì gửi ngay, không chờ 5 s, để RuleChain ra lệnh sớm.
#define TELEMETRY_ZONE_MIN_GAP_MS 1000
#define WIFI_RETRY_MS          5000
#define MQTT_BACKOFF_MIN_MS    1000   // backoff kết nối lại MQTT: 1 s -> 2 s -> 4 s ... tối đa 30 s
#define MQTT_BACKOFF_MAX_MS    30000

#define TEMP_MIN_VALID     -40.0f
#define TEMP_MAX_VALID     80.0f
#define HUM_MIN_VALID      0.0f
#define HUM_MAX_VALID      100.0f
#define SENSOR_AVG_WINDOW  3       // trung bình trượt N mẫu để số đỡ nhảy

#define FAN_MIN_SWITCH_S   2
#define FAN_MIN_SWITCH_MS  (FAN_MIN_SWITCH_S * 1000)

#define ACT_BOOT_HOLD_MS   2000    // 2 s đầu sau khởi động: chưa bật tải nào (WiFi đang kết nối)
#define ACT_STAGGER_MS     900     // mỗi tải bật cách tải trước >= 0.9 s: 3 tải xong trong 1.8 s
#define SERVO_SETTLE_MS    1000    // servo quay xong (~1 s) thì ngắt xung PWM: không ăn dòng giữ
// Công suất phát WiFi: 11 dBm đủ cho hotspot đặt gần (RSSI ~-50 dBm), giảm dòng đỉnh khi phát.
#define WIFI_TX_POWER      WIFI_POWER_11dBm

// ----------------------------- MQTT / OTA (M4, M6) ---------------------------
#define OTA_CHUNK_SIZE     4096                    // byte mỗi chunk firmware
#define MQTT_BUFFER_SIZE   (OTA_CHUNK_SIZE + 512)  // phải chứa được 1 chunk + topic
#define OTA_CHUNK_TIMEOUT_MS 10000                 // quá thời gian không nhận chunk => xin lại
#define OTA_MAX_RETRY      3

// ----------------------------- Web server (M3) -------------------------------
#define WEB_PORT           80

// Nhà kính (build -e yolo_uno_gh).
#define PIN_PUMP_RELAY     18
// "Sưởi" = đèn cắm cổng Grove D4-D3, D3 = GPIO 6.
#define PIN_HEATER_RELAY   6
#define PIN_HEATER_MIRROR  7
// Servo MG90 cửa mái ở hàng chân servo cột D11 = GPIO 38 (nâu G, đỏ V, cam S).
#define PIN_ROOF_SERVO     38
// Module USB và đèn LED: HIGH = bật. Nếu thiết bị bật ngay lúc khởi động thì đổi thành true.
#define PUMP_ACTIVE_LOW    false
#define HEATER_ACTIVE_LOW  false
// Servo: 1000 us = mái đóng (0°), 1500 us ≈ 90° = mái mở. Chỉnh theo cơ khí
#define ROOF_CLOSED_US     1000
#define ROOF_OPEN_US       1500

#define PIN_LED_WARN       7
#define PIN_LED_OK         8
// 0 = không xuất đèn cảnh báo ra GPIO 7 (chân đã nhường cho đèn sưởi, PIN_HEATER_MIRROR).
#define STATUS_LED_WARN_ENABLED 0
static_assert(!(STATUS_LED_WARN_ENABLED && PIN_HEATER_MIRROR == PIN_LED_WARN),
              "GPIO 7 khong the vua la den canh bao vua la den suoi");
#define LED_ACTIVE_LOW     false
#define LED_BLINK_MS       500
// LCD1602 I2C (mạch PCF8574): thử địa chỉ chính, địa chỉ phụ, rồi tự quét 0x20–0x27 / 0x39–0x3F.
#define LCD_I2C_ADDR       0x27
#define LCD_I2C_ADDR_ALT   0x3F
// Lệch nhịp với SENSOR_INTERVAL_MS (2000) để không chiếm bus I2C cùng lúc với DHT20.
#define LCD_UPDATE_MS      2100
#define LCD_REINIT_MS      60000
#define SOIL_LOG_MS        5000    // log "[ESPNOW] dat ..." tối đa mỗi 5 s (hoặc khi đổi >= 2 %)
#define SERVO_LEDC_CHANNEL 4
#define SERVO_FREQ_HZ      50
#define SERVO_RES_BITS     14

// ----------------------------- Chu kỳ, thời gian -----------------------------
#define GH_IRR_STEP_MS         200     // gọi irrigationStep() mỗi 200 ms (xung bơm chính xác ~0.2 s)
#define GH_DECIDE_INTERVAL_MS  5000    // luật khí hậu tại chỗ khi mất CoreIOT
#define GH_ALARM_INTERVAL_MS   1000
#define MQTT_FALLBACK_MS       60000   // mất MQTT liên tục > 60 s -> control_source = local_fallback
#define SOIL_TIMEOUT_MS        15000
#define ACT_MIN_SWITCH_MS      FAN_MIN_SWITCH_MS   // khóa đổi (2 s) cho mái, sưởi (quạt dùng fanSet)
// Bơm ở Node S: Node M gửi lệnh qua ESP-NOW tới NODE_S_MAC (toàn 0 = broadcast).
static const uint8_t NODE_S_MAC[6] = {0x94, 0xA9, 0x90, 0xF9, 0x0F, 0x0C};   // Node S (COM8), đọc từ serial 2026-12-11

// ----------------------------- Kiểm tra ràng buộc thời gian ------------------
static_assert(ACT_STAGGER_MS > MOTOR_SOFTSTART_MS,
              "ACT_STAGGER_MS phai lon hon MOTOR_SOFTSTART_MS (khong chong dong khoi dong 2 motor)");
static_assert(ACT_BOOT_HOLD_MS <= 2000 && FAN_MIN_SWITCH_MS <= 2000 && 2 * ACT_STAGGER_MS <= 2000,
              "Yeu cau: lenh -> thiet bi chay trong <= 2 s (boot hold, khoa doi, 3 tai gian cach)");
static_assert(TELEMETRY_ZONE_MIN_GAP_MS <= 1000, "Vung khi hau doi -> gui telemetry trong <= 1 s");
