// config.h — Cấu hình Node S (Yolo UNO #2 + cảm biến độ ẩm đất 2 chân LM393 của kit AIoT)
#pragma once
#include <stdint.h>

static const uint8_t NODE_M_MAC[6] = {0xA4, 0xCB, 0x8F, 0xE5, 0xE7, 0xD4};   // Node M (COM9), đọc từ serial 2026-12-10

// PHẢI ĐIỀN: kênh WiFi của router (Node M in ra "kenh N").
#define ESPNOW_CHANNEL      13      // WiFi "REDMI Note TK" kênh 13, đo 2026-12-10

#define ESPNOW_CH_MIN             1
#define ESPNOW_CH_MAX             13
#define ESPNOW_FAILS_BEFORE_SEARCH 2
#define ESPNOW_PROBE_TIMEOUT_MS   300
#define ESPNOW_CONFIRM_GAP_MS     200
#define ESPNOW_CONFIRM_ACKS       2       // cần 2 ACK liên tiếp ở cùng kênh mới khóa
#define ESPNOW_NVS_CONFIRM_PKTS   3       // chỉ lưu kênh vào NVS sau 3 gói dữ liệu liên tiếp có ACK
#define ESPNOW_SEARCH_BACKOFF_MS  3000    // quét hết 13 kênh không thấy -> nghỉ rồi quét lại
#define ESPNOW_NVS_MIN_WRITE_MS   30000   // ghi kênh vào NVS tối đa 1 lần / 30 s (giữ tuổi thọ flash)

#define NODE_ID             1

#define PIN_SOIL            1

// HIỆU CHUẨN (bắt buộc trước demo, que kim loại bị oxy hóa nên làm lại trước buổi demo)
#define SOIL_RAW_DRY        0       // đã đo: que khô ngoài không khí
#define SOIL_RAW_WET        2500    // TẠM (tay ẩm ~2000); PHẢI ĐO LẠI khi nhúng nước
#define SOIL_CALIBRATED     0       // 0 = còn dùng giá trị tạm -> serial in cảnh báo
static_assert(SOIL_RAW_DRY != SOIL_RAW_WET, "SOIL_RAW_DRY phai khac SOIL_RAW_WET");

// raw ngoài [MIN, MAX] coi là lỗi đọc -> gửi soil_pct = 255 (LCD Node M hiện "LOI CB").
#define SOIL_RAW_MIN_VALID  0
#define SOIL_RAW_MAX_VALID  4095

#define SOIL_SAMPLE_MS      200     // đọc ADC mỗi 200 ms
#define SOIL_OVERSAMPLE     8       // mỗi lần đọc lấy trung bình 8 mẫu (ADC S3 nhiễu)
#define SOIL_EMA_ALPHA      0.3f    // lọc trung bình mũ trên raw: 0.3 = đáp ứng ~1 s
#define SOIL_WARMUP_SAMPLES 5       // đủ 5 lần đọc (1 s) mới gửi gói đầu tiên
#define SOIL_LOG_MS         1000    // in "[SOIL] raw=..." mỗi 1 s (dùng để hiệu chuẩn)

// ----------------------------- Gửi -------------------------------------------
#define SOIL_SEND_DELTA     2       // gửi ngay khi % đất đổi >= 2 so với lần gửi trước
#define SOIL_SEND_MIN_GAP_MS 1000   // nhưng không quá 1 gói/giây
#define HEARTBEAT_MS        5000    // và luôn gửi lại mỗi 5 s (Node M timeout 15 s)
#define STATS_INTERVAL_MS   60000   // in thống kê gửi mỗi 60 s cho bảng đo trong báo cáo

#define PIN_PUMP            18
#define PIN_PUMP_MIRROR     21
#define PUMP_ACTIVE_LOW     false   // HIGH = cấp điện (giống Node M)
#define PUMP_LEDC_CH        0       // Node S chưa dùng LEDC nào khác
#define PUMP_LEDC_CH_MIRROR 1
#define PUMP_PWM_FREQ_HZ    1000
#define PUMP_PWM_RES_BITS   8
#define PUMP_PWM_MAX        180
static_assert(PUMP_PWM_MAX > 0 && PUMP_PWM_MAX <= 255, "PUMP_PWM_MAX phai 1..255 (8 bit)");
