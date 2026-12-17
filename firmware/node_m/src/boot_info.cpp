// boot_info.cpp — Đọc esp_reset_reason() một lần, ánh xạ ra nhãn/token (boot_info.h)
#include <esp_system.h>
#include "boot_info.h"

namespace {

struct ReasonName {
  esp_reset_reason_t reason;
  const char* token;
  const char* label;
};

constexpr ReasonName kNames[] = {
  {ESP_RST_POWERON,   "POWERON",   "POWERON (cap nguon)"},
  {ESP_RST_SW,        "SW",        "SW (esp_restart, vd. sau OTA)"},
  {ESP_RST_PANIC,     "PANIC",     "PANIC (loi phan mem / crash)"},
  {ESP_RST_INT_WDT,   "INT_WDT",   "INT_WDT (watchdog ngat)"},
  {ESP_RST_TASK_WDT,  "TASK_WDT",  "TASK_WDT (watchdog task)"},
  {ESP_RST_WDT,       "WDT",       "WDT (watchdog khac)"},
  {ESP_RST_BROWNOUT,  "BROWNOUT",  "BROWNOUT (sut nguon)"},
  {ESP_RST_DEEPSLEEP, "DEEPSLEEP", "DEEPSLEEP"},
  {ESP_RST_EXT,       "EXT",       "EXT (chan reset)"},
  {ESP_RST_SDIO,      "SDIO",      "SDIO"},
};
constexpr ReasonName kUnknown = {ESP_RST_UNKNOWN, "UNKNOWN", "UNKNOWN"};

// Lý do reset không đổi trong suốt lần chạy: đọc một lần, giữ hằng.
esp_reset_reason_t lastReason() {
  static const esp_reset_reason_t r = esp_reset_reason();
  return r;
}

const ReasonName& lookup(esp_reset_reason_t r) {
  for (const ReasonName& n : kNames) {
    if (n.reason == r) return n;
  }
  return kUnknown;
}

}  // namespace

const char* bootResetReasonLabel() { return lookup(lastReason()).label; }
const char* bootResetReason() { return lookup(lastReason()).token; }
bool bootSafeMode() { return lastReason() == ESP_RST_BROWNOUT; }
