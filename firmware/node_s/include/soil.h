// soil.h — Đọc cảm biến độ ẩm đất (analog) trên Node S
#pragma once
#include <stdint.h>

// Kết quả đo mới nhất (bản sao, không chia sẻ biến).
struct SoilReading {
  uint16_t raw;     // ADC 12 bit đã lọc
  uint8_t  pct;     // 0..100, hoặc SOIL_PCT_INVALID (255) khi raw ngoài dải hợp lệ
  bool     ready;   // đã đủ SOIL_WARMUP_SAMPLES lần đọc
};

void soilBegin();
// Gọi mỗi vòng loop(): tự đọc khi tới SOIL_SAMPLE_MS. Trả true nếu vừa có số đo mới.
bool soilLoop();
SoilReading soilLatest();

// Hàm thuần: raw -> % theo hiệu chuẩn, giới hạn 0..100. Chạy được cả 2 loại cảm biến
inline uint8_t soilRawToPct(uint16_t raw, uint16_t rawDry, uint16_t rawWet) {
  if (rawDry == rawWet) return 0;   // hiệu chuẩn sai: tránh chia cho 0
  const bool wetIsHigher = rawWet > rawDry;
  const uint32_t span = wetIsHigher ? (uint32_t)(rawWet - rawDry) : (uint32_t)(rawDry - rawWet);
  uint32_t gain;                    // khoảng cách từ mốc khô về phía mốc ướt
  if (wetIsHigher) {
    if (raw <= rawDry) return 0;
    if (raw >= rawWet) return 100;
    gain = (uint32_t)(raw - rawDry);
  } else {
    if (raw >= rawDry) return 0;
    if (raw <= rawWet) return 100;
    gain = (uint32_t)(rawDry - raw);
  }
  return (uint8_t)((gain * 100u + span / 2u) / span);   // làm tròn
}
