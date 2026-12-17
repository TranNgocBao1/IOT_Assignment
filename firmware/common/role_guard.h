#pragma once
// role_guard.h — Chống nạp nhầm firmware giữa Node M và Node S (dùng chung 2 node)
#include <stdint.h>
#include <stdio.h>

constexpr int MAC_STR_LEN = 18;   // "AA:BB:CC:DD:EE:FF" + '\0'

inline bool macEqual(const uint8_t a[6], const uint8_t b[6]) {
  for (int i = 0; i < 6; ++i) {
    if (a[i] != b[i]) return false;
  }
  return true;
}

inline bool macIsZero(const uint8_t m[6]) {
  for (int i = 0; i < 6; ++i) {
    if (m[i] != 0) return false;
  }
  return true;
}

// true = board này chính là board của node kia (nạp nhầm firmware).
inline bool wrongBoard(const uint8_t selfMac[6], const uint8_t otherMac[6]) {
  return !macIsZero(otherMac) && macEqual(selfMac, otherMac);
}

inline const char* macToStr(const uint8_t m[6], char out[MAC_STR_LEN]) {
  snprintf(out, MAC_STR_LEN, "%02X:%02X:%02X:%02X:%02X:%02X", m[0], m[1], m[2], m[3], m[4], m[5]);
  return out;
}

#ifdef ARDUINO
#include <Arduino.h>
#include <esp_system.h>
#if __has_include(<esp_mac.h>)
#include <esp_mac.h>   // esp_read_mac (ESP-IDF 5 tách khỏi esp_system.h)
#endif

// Đúng board: trả về ngay; sai board: dừng và in lỗi mỗi 2 s.
inline void roleGuardHalt(const uint8_t otherMac[6], const char* thisFw, const char* otherNode,
                          const char* otherEnv) {
  uint8_t self[6] = {0};
  if (esp_read_mac(self, ESP_MAC_WIFI_STA) != ESP_OK) return;   // không đọc được: không chặn nhầm
  if (!wrongBoard(self, otherMac)) return;
  char s[MAC_STR_LEN];
  macToStr(self, s);
  for (;;) {
    Serial.printf("[ROLE] SAI FIRMWARE: board MAC %s la %s nhung dang chay firmware %s.\n", s, otherNode, thisFw);
    Serial.printf("[ROLE] Da dung (khong WiFi/ESP-NOW/MQTT, tai TAT). Nap lai: pio run -e %s -t upload --upload-port COMx\n",
                  otherEnv);
    delay(2000);
  }
}
#endif
