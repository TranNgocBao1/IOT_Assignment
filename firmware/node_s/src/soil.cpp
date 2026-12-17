// soil.cpp — Đọc độ ẩm đất trên Node S
#include "soil.h"
#include <Arduino.h>
#include <math.h>
#include "config.h"
#include "espnow_packet.h"

static float    s_rawFiltered = NAN;
static uint32_t s_samples     = 0;
static uint32_t s_lastSampleMs = 0;

void soilBegin() {
  analogReadResolution(12);
  analogSetPinAttenuation(PIN_SOIL, ADC_11db);   // dải ~0..3.1 V cho cảm biến 3.3 V
  pinMode(PIN_SOIL, INPUT);
}

static uint16_t readAveraged() {
  uint32_t sum = 0;
  for (uint8_t i = 0; i < SOIL_OVERSAMPLE; ++i) sum += (uint32_t)analogRead(PIN_SOIL);
  return (uint16_t)(sum / SOIL_OVERSAMPLE);
}

bool soilLoop() {
  const uint32_t now = millis();
  if (s_samples > 0 && now - s_lastSampleMs < SOIL_SAMPLE_MS) return false;
  s_lastSampleMs = now;
  const float raw = (float)readAveraged();
  s_rawFiltered = isnan(s_rawFiltered) ? raw : s_rawFiltered + SOIL_EMA_ALPHA * (raw - s_rawFiltered);
  s_samples++;
  return true;
}

SoilReading soilLatest() {
  SoilReading r{0, SOIL_PCT_INVALID, false};
  if (isnan(s_rawFiltered)) return r;
  r.raw   = (uint16_t)lroundf(s_rawFiltered);
  r.ready = s_samples >= SOIL_WARMUP_SAMPLES;
  const bool valid = r.raw >= SOIL_RAW_MIN_VALID && r.raw <= SOIL_RAW_MAX_VALID;
  r.pct = valid ? soilRawToPct(r.raw, SOIL_RAW_DRY, SOIL_RAW_WET) : SOIL_PCT_INVALID;
  return r;
}
