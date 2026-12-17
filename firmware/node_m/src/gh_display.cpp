// gh_display.cpp — Ghép nội dung LCD1602 từ g_state + ghGetStatus()
#include "gh_display.h"

#include <Arduino.h>
#include <math.h>
#include <stdio.h>
#include "app_state.h"
#include "lcd1602.h"
#include "ota.h"

static constexpr size_t LINE_BUF = 17;   // 16 ký tự + '\0'
static uint32_t s_lastDrawMs = 0;
static uint32_t s_lastRefreshMs = 0;

const char* ghIrrigationShort(GhIrrigation irr, bool autoEnabled) {
  switch (irr) {
    case GhIrrigation::Pumping: return "TUOI";
    case GhIrrigation::Soaking: return "NGAM";
    case GhIrrigation::Resting: return "NGHI";
    case GhIrrigation::Fault:   return "LOI";
    case GhIrrigation::Idle:
    default:                    return autoEnabled ? "OK" : "OFF";
  }
}

void ghFormatLine1(char* out, size_t size, bool valid, float tempC, float humPct, bool fallback) {
  const char* mark = fallback ? "L" : "";
  if (!valid || isnan(tempC) || isnan(humPct)) {
    snprintf(out, size, "T:--C KK:--%% %s", mark);
    return;
  }
  snprintf(out, size, "T:%.1fC KK:%d%% %s", tempC, (int)lroundf(humPct), mark);
}

void ghFormatLine2(char* out, size_t size, bool soilLink, float soilPct, const char* irrShort) {
  if (!soilLink) {
    snprintf(out, size, "Dat:-- MAT TH");
    return;
  }
  if (isnan(soilPct)) {
    snprintf(out, size, "Dat:-- LOI CB");   // Node S còn gửi nhưng báo cảm biến đọc lỗi
    return;
  }
  snprintf(out, size, "Dat:%d%% %s", (int)lroundf(soilPct), irrShort);
}

void ghDisplayBegin() {
  if (lcdBegin(LCD_I2C_ADDR, LCD_I2C_ADDR_ALT)) {
    lcdWriteLine(0, "glass-home");
    lcdWriteLine(1, "dang khoi dong..");
  }
  s_lastDrawMs    = millis();
  s_lastRefreshMs = s_lastDrawMs;
}

static void drawOta() {
  char line1[LINE_BUF];
  snprintf(line1, sizeof(line1), "OTA %3u%%", (unsigned)otaProgressPct());
  lcdWriteLine(0, line1);
  lcdWriteLine(1, "DANG CAP NHAT");
}

static void drawClimate() {
  const GhStatus st = ghGetStatus();
  char line1[LINE_BUF];
  char line2[LINE_BUF];
  ghFormatLine1(line1, sizeof(line1), g_state.sensorValid, g_state.temperature, g_state.humidity,
                st.fallback);
  ghFormatLine2(line2, sizeof(line2), g_state.soilLink, g_state.soilPct,
                ghIrrigationShort(st.irrigation, st.autoEnabled));
  lcdWriteLine(0, line1);
  lcdWriteLine(1, line2);
}

void ghDisplayLoop() {
  if (!lcdReady()) return;
  const uint32_t now = millis();
  if (now - s_lastDrawMs < LCD_UPDATE_MS) return;
  s_lastDrawMs = now;
  // Khởi tạo lại định kỳ (không khi OTA, để không chặn thêm lúc ghi flash).
  if (!otaBusy() && now - s_lastRefreshMs >= LCD_REINIT_MS) {
    s_lastRefreshMs = now;
    lcdRefresh();
  }
  if (otaBusy()) drawOta();
  else           drawClimate();
}
