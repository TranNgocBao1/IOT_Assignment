// greenhouse_alarms.h — 7 cảnh báo nhà kính do Node M tự tính (C++ thuần)
#pragma once
#include <stdint.h>

namespace gh {

// Thứ tự bit = thứ tự chữ cái của tên, nên duyệt bit từ 0 cho ra danh sách đã sắp xếp.
enum AlarmBit : uint8_t {
  ALARM_DRY_SOIL = 1 << 0,
  ALARM_HIGH_HUM = 1 << 1,
  ALARM_HIGH_TEMP = 1 << 2,
  ALARM_IRRIGATION_FAULT = 1 << 3,
  ALARM_LOW_HUM = 1 << 4,
  ALARM_LOW_TEMP = 1 << 5,
  ALARM_SOIL_OFFLINE = 1 << 6,
};
constexpr uint8_t ALARM_COUNT = 7;

inline const char* alarmName(uint8_t index) {
  static const char* const NAMES[ALARM_COUNT] = {
      "Dry soil", "High humidity", "High temperature", "Irrigation fault",
      "Low humidity", "Low temperature", "Soil sensor offline"};
  return index < ALARM_COUNT ? NAMES[index] : "";
}

struct AlarmBand {
  uint8_t bit;
  bool above;      // true: báo khi VƯỢT LÊN raiseAt
  float raiseAt;
  float clearAt;
};

constexpr AlarmBand BAND_HIGH_TEMP{ALARM_HIGH_TEMP, true, 38.0f, 36.0f};
constexpr AlarmBand BAND_LOW_TEMP{ALARM_LOW_TEMP, false, 12.0f, 14.0f};
constexpr AlarmBand BAND_HIGH_HUM{ALARM_HIGH_HUM, true, 95.0f, 90.0f};
constexpr AlarmBand BAND_LOW_HUM{ALARM_LOW_HUM, false, 40.0f, 45.0f};
constexpr AlarmBand BAND_DRY_SOIL{ALARM_DRY_SOIL, false, 20.0f, 25.0f};

inline bool bandActive(const AlarmBand& b, bool valid, float value, bool wasActive) {
  if (!valid) return wasActive;
  if (b.above) return value > b.raiseAt || (wasActive && value >= b.clearAt);
  return value < b.raiseAt || (wasActive && value <= b.clearAt);
}

inline uint8_t evaluateAlarms(bool tempValid, float temp, bool humValid, float hum,
                              bool soilValid, float soil, bool soilOnline,
                              bool irrigationFault, uint8_t active) {
  uint8_t out = 0;
  const bool soilOk = soilOnline && soilValid;
  const AlarmBand* bands[] = {&BAND_HIGH_TEMP, &BAND_LOW_TEMP, &BAND_HIGH_HUM, &BAND_LOW_HUM, &BAND_DRY_SOIL};
  const bool valid[] = {tempValid, tempValid, humValid, humValid, soilOk};
  const float value[] = {temp, temp, hum, hum, soil};
  for (int i = 0; i < 5; ++i) {
    if (bandActive(*bands[i], valid[i], value[i], (active & bands[i]->bit) != 0)) out |= bands[i]->bit;
  }
  if (irrigationFault) out |= ALARM_IRRIGATION_FAULT;
  if (!soilOnline) out |= ALARM_SOIL_OFFLINE;
  return out;
}

}  // namespace gh
