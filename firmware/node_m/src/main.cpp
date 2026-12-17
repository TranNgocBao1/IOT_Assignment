// main.cpp — Điểm vào firmware Node M (YoloUNO ESP32-S3)
#include <Arduino.h>
#include <WiFi.h>
#include "config.h"
#include "secrets.h"
#include "app_state.h"
#include "sensor.h"
#include "fan.h"
#include "espnow_rx.h"
#include "web_server.h"
#include "coreiot.h"
#include "ota.h"
#include "power_seq.h"
#include "motor_pwm.h"
#include "actuators.h"
#include "greenhouse_ctl.h"
#include "status_led.h"
#include "gh_display.h"
#include "boot_info.h"
#include "pump_remote.h"
#include "role_guard.h"

static bool connectWiFi(uint32_t timeoutMs) {
  WiFi.mode(WIFI_STA);   // STA để vừa vào router vừa dùng ESP-NOW
  WiFi.setSleep(false);  // tắt modem sleep: ESP-NOW nhận ổn định hơn
  WiFi.setTxPower(WIFI_TX_POWER);   // giảm dòng đỉnh khi phát (chống sụt nguồn USB laptop)
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.printf("[WIFI] ket noi %s", WIFI_SSID);
  uint32_t start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < timeoutMs) {
    delay(300);
    Serial.print('.');
  }
  Serial.println();
  if (WiFi.status() != WL_CONNECTED) return false;
  Serial.printf("[WIFI] IP %s  kenh %d  RSSI %d  TX %.1f dBm\n",
                WiFi.localIP().toString().c_str(), (int)WiFi.channel(), (int)WiFi.RSSI(),
                WiFi.getTxPower() / 4.0f);
  return true;
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.printf("\n=== Node M %s %s ===\n", FW_TITLE, FW_VERSION);
  Serial.printf("[BOOT] reset reason: %s%s\n", bootResetReasonLabel(),
                bootSafeMode() ? "  -> SAFE MODE: quat/bom chay cong suat thap" : "");

  fanBegin();                       // quạt TẮT ngay khi khởi động
  actuatorsBegin();                 // sưởi TẮT, mái ĐÓNG, chân bơm cũ TẮT ngay khi khởi động
  statusLedBegin();                 // đèn vàng, xanh TẮT
  roleGuardHalt(NODE_S_MAC, "Node M", "Node S", "node_s");
  if (!sensorBegin()) Serial.println(F("[SENSOR] khong tim thay cam bien!"));
  ghDisplayBegin();                 // SAU sensorBegin(): LCD dùng chung bus Wire 11/12 với DHT20

  if (!connectWiFi(20000)) {
    Serial.println(F("[WIFI] that bai, se thu lai trong loop()"));
  }
  if (!espnowBegin()) Serial.println(F("[ESPNOW] khoi tao loi"));
  else pumpRemoteBegin();          // bơm ở Node S: thêm peer để gửi lệnh

  webBegin();
  coreiotBegin();
  otaBegin();
  ghBegin();                        // nạp ngưỡng + thời gian bơm từ NVS
}

static void wifiLoop() {
  static uint32_t lastTryMs = 0;
  static bool     wasConnected = true;
  bool connected = WiFi.status() == WL_CONNECTED;
  if (connected) {
    if (!wasConnected) {
      Serial.printf("[WIFI] da ket noi lai, IP %s kenh %d\n",
                    WiFi.localIP().toString().c_str(), (int)WiFi.channel());
    }
    wasConnected = true;
    return;
  }
  if (wasConnected) Serial.println(F("[WIFI] mat ket noi, se thu lai"));
  wasConnected = false;
  uint32_t now = millis();
  if (now - lastTryMs >= WIFI_RETRY_MS) {
    lastTryMs = now;
    WiFi.reconnect();
  }
}

void loop() {
  wifiLoop();      // M4

  sensorLoop();    // M1
  espnowLoop();    // M2
  pumpRemoteLoop(); // lặp lệnh bơm cho Node S (pump_link.h)
  webLoop();       // M3
  coreiotLoop();   // M4, M5
  otaLoop();       // M6
  psLoop();        // bật tải đang chờ (chống sụt nguồn: boot hold + giãn cách)
  motorLoop();     // khởi động mềm quạt (tăng duty PWM)
  ghLoop();        // tưới xung, fallback khí hậu, cảnh báo
  statusLedLoop();
  ghDisplayLoop(); // LCD1602: số đo, trạng thái tưới, tiến độ OTA
  actuatorsLoop(); // ngắt xung servo sau khi quay xong

  delay(2);        // nhường CPU cho task WiFi
}
