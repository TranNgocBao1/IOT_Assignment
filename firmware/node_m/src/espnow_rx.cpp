// espnow_rx.cpp — Node M nhận SoilPacket từ Node S qua ESP-NOW, đếm mất gói, timeout liên kết
#include <Arduino.h>
#include <WiFi.h>
#include <esp_now.h>
#include "espnow_rx.h"
#include "espnow_packet.h"
#include "app_state.h"
#include "config.h"
#include "pump_remote.h"

// Node M nhận SoilPacket v4 (độ ẩm đất + trạng thái bơm thật) từ Node S.
typedef SoilPacket RxPacket;
#define RX_VERSION     ESPNOW_SOIL_PKT_VERSION
#define RX_TIMEOUT_MS  SOIL_TIMEOUT_MS

static portMUX_TYPE   s_mux = portMUX_INITIALIZER_UNLOCKED;
static volatile bool  s_hasPending = false;
static RxPacket       s_pending;
static uint32_t       s_lastPacketMs = 0;
static bool           s_haveLastSeq  = false;
static uint32_t       s_lastSeq      = 0;
static bool           s_failSafeActive = false;  // đã áp fail-safe cho lần mất liên lạc hiện tại

// Callback nhận. Chữ ký khác nhau giữa arduino-esp32 v2 và v3.
#if ESP_ARDUINO_VERSION_MAJOR >= 3
static void onRecv(const esp_now_recv_info_t* info, const uint8_t* data, int len) {
#else
static void onRecv(const uint8_t* mac, const uint8_t* data, int len) {
#endif
  if (len != sizeof(RxPacket)) return;   // sai kích thước -> bỏ
  portENTER_CRITICAL(&s_mux);
  memcpy(&s_pending, data, sizeof(RxPacket));
  s_hasPending = true;
  portEXIT_CRITICAL(&s_mux);
}

bool espnowBegin() {
  Serial.printf("[ESPNOW] MAC Node M: %s  kenh WiFi: %d\n",
                WiFi.macAddress().c_str(), (int)WiFi.channel());
  // In MAC này ra để điền vào NODE_M_MAC trong firmware Node S.
  uint8_t mac[6] = {0};
  WiFi.macAddress(mac);
  Serial.printf("[ESPNOW] Dan vao node_s/include/config.h:\n"
                "static const uint8_t NODE_M_MAC[6] = {0x%02X, 0x%02X, 0x%02X, 0x%02X, 0x%02X, 0x%02X};\n",
                mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);

  // Mốc timeout tính từ lúc khởi động: nếu Node S chưa từng gửi gói (sai MAC/kênh)
  s_lastPacketMs = millis();

  if (esp_now_init() != ESP_OK) return false;
  // Nhận không cần peer; gửi lệnh bơm cho Node S thì pumpRemoteBegin() thêm peer Node S.
  if (esp_now_register_recv_cb(onRecv) != ESP_OK) return false;
  return true;
}

// Cập nhật bộ đếm mất gói theo seq mới nhận.
static void updateLossCounter(uint32_t seq) {
  if (s_haveLastSeq && seq == s_lastSeq) return;
  if (!s_haveLastSeq || seq < s_lastSeq) {
    // Gói đầu tiên, hoặc Node S khởi động lại (seq về 0): đặt mốc mới, không tính mất.
  } else if (seq > s_lastSeq + 1) {
    g_state.espnowLost += seq - s_lastSeq - 1;   // khoảng trống trong dãy seq = số gói mất
  }
  s_lastSeq     = seq;
  s_haveLastSeq = true;
  g_state.espnowRx++;
}

// Log số đo đất: mỗi SOIL_LOG_MS, hoặc ngay khi đổi >= 2 % / đổi giữa hợp lệ và lỗi.
static void logSoil(const SoilPacket& pkt, bool ok) {
  static uint32_t s_lastLogMs = 0;
  static int      s_lastLogPct = -100;   // -1 = lỗi đọc; -100 = chưa log lần nào
  const int pct = ok ? (int)pkt.soil_pct : -1;
  const uint32_t now = millis();
  const bool changed = abs(pct - s_lastLogPct) >= 2 || ((pct < 0) != (s_lastLogPct < 0));
  if (!changed && now - s_lastLogMs < SOIL_LOG_MS) return;
  s_lastLogMs  = now;
  s_lastLogPct = pct;
  if (ok) {
    Serial.printf("[ESPNOW] dat %u%% raw=%u seq=%lu\n", pkt.soil_pct, pkt.soil_raw, (unsigned long)pkt.seq);
  } else {
    Serial.printf("[ESPNOW] dat LOI (Node S doc loi) raw=%u seq=%lu\n", pkt.soil_raw, (unsigned long)pkt.seq);
  }
}

void espnowLoop() {
  // 1) Lấy gói đang chờ (nếu có)
  if (s_hasPending) {
    RxPacket pkt;
    portENTER_CRITICAL(&s_mux);
    pkt = s_pending;
    s_hasPending = false;
    portEXIT_CRITICAL(&s_mux);

    if (pkt.version == RX_VERSION) {
      updateLossCounter(pkt.seq);
      const bool ok = pkt.soil_pct <= 100;   // SOIL_PCT_INVALID (255) = Node S đọc lỗi
      if (!g_state.soilLink) {
        Serial.printf("[ESPNOW] co lai Node S dat (seq=%lu, node %u)\n", (unsigned long)pkt.seq, pkt.node_id);
      }
      logSoil(pkt, ok);
      g_state.soilPct  = ok ? (float)pkt.soil_pct : NAN;
      g_state.soilRaw  = pkt.soil_raw;
      g_state.soilLink = true;
      s_lastPacketMs   = millis();
      pumpRemoteOnStatus(pkt.pump_on != 0, pkt.cmd_seq);   // bơm thật ở Node S
      s_failSafeActive = false;
    }
  }

  // 2) Kiểm tra timeout (kể cả khi chưa từng nhận gói nào từ Node S)
  if (!s_failSafeActive && millis() - s_lastPacketMs > RX_TIMEOUT_MS) {
    s_failSafeActive       = true;
    // Mất Node S đất: không tự tưới (irrigationStep thấy soilOnline=false), alarm Soil sensor offline.
    g_state.soilLink = false;
    g_state.soilPct  = NAN;
    pumpRemoteLinkLost();
    Serial.println(F("[ESPNOW] mat lien lac Node S dat -> dung tu tuoi"));
  }
}

float espnowLossPercent() {
  uint32_t total = g_state.espnowRx + g_state.espnowLost;
  if (total == 0) return 0;
  return 100.0f * g_state.espnowLost / total;
}
