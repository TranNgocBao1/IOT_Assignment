// zone_trigger.h — Quyết định gửi telemetry sớm khi vùng khí hậu đổi (hàm thuần)
#pragma once
#include <stdint.h>

constexpr uint8_t kZoneNeverPublished = 0xFF;   // chưa gửi lần nào: lần đầu luôn khác

inline bool zonePublishDue(uint8_t zoneNow, uint8_t zonePublished, uint32_t now,
                           uint32_t lastPublishMs, uint32_t minGapMs) {
  return zoneNow != zonePublished && now - lastPublishMs >= minGapMs;
}
