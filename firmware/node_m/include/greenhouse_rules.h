// greenhouse_rules.h — Luật khí hậu nhà kính (C++ thuần, không cần Arduino.h)
#pragma once

namespace gh {

struct Actuators {
  bool roof;
  bool fan;
  bool heater;
};

struct ClimateParams {
  float tempCold = 18.0f;
  float tempWarm = 28.0f;
  float tempHot = 32.0f;
  float humHigh = 85.0f;
  float humLow = 50.0f;
  float hystTemp = 1.5f;
  float hystHum = 5.0f;
  bool autoEnabled = true;
};

enum class Zone { NoTemp, Cold, Hot, Dry, Humid, Warm, Normal };

inline bool climateParamsValid(const ClimateParams& p) {
  return p.tempCold < p.tempWarm && p.tempWarm < p.tempHot &&
         p.humLow < p.humHigh && p.hystTemp > 0.0f && p.hystHum > 0.0f;
}

inline Zone climateZone(bool tempValid, float t, bool humValid, float h,
                        const Actuators& cur, const ClimateParams& p) {
  if (!tempValid) return Zone::NoTemp;
  if (t < p.tempCold || (cur.heater && t < p.tempCold + p.hystTemp)) return Zone::Cold;
  if (t > p.tempHot || (cur.fan && t > p.tempHot - p.hystTemp)) return Zone::Hot;
  if (humValid) {
    const float dryLimit = cur.roof ? p.humLow - p.hystHum : p.humLow;
    if (h < dryLimit) return Zone::Dry;
    if (h > p.humHigh || (cur.fan && h > p.humHigh - p.hystHum)) return Zone::Humid;
  }
  if (t > p.tempWarm || (cur.roof && t > p.tempWarm - p.hystTemp)) return Zone::Warm;
  return Zone::Normal;
}

inline Actuators decideClimate(bool tempValid, float t, bool humValid, float h,
                               const Actuators& cur, const ClimateParams& p) {
  if (!p.autoEnabled) return cur;
  switch (climateZone(tempValid, t, humValid, h, cur, p)) {
    case Zone::NoTemp: return Actuators{cur.roof, cur.fan, false};  // DHT20 lỗi: tắt sưởi
    case Zone::Cold:   return Actuators{false, false, true};
    case Zone::Hot:    return Actuators{true, true, false};
    case Zone::Dry:    return Actuators{false, false, false};
    case Zone::Humid:  return Actuators{true, true, false};
    case Zone::Warm:   return Actuators{true, false, false};
    case Zone::Normal: default: return Actuators{false, false, false};
  }
}

}  // namespace gh
