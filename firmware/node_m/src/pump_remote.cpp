// pump_remote.cpp — Node M gửi lệnh bơm cho Node S qua ESP-NOW
#include "pump_remote.h"
#include <Arduino.h>
#include <esp_now.h>
#include <esp_random.h>
#include <WiFi.h>
#include <string.h>
#include "app_state.h"
#include "config.h"
#include "espnow_packet.h"
#include "pump_link.h"

static const uint8_t kZeroMac[6]      = {0, 0, 0, 0, 0, 0};
static const uint8_t kBroadcastMac[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};

static const uint8_t* s_dest      = NODE_S_MAC;
static bool     s_ready      = false;
static bool     s_desired    = false;
static uint32_t s_seq        = 0;
static uint32_t s_lastSentMs = 0;
static uint8_t  s_offSent    = 0;     // số gói TẮT đã gửi từ lần đổi sang TẮT
static uint32_t s_onSinceMs  = 0;
static uint32_t s_ackSeq     = 0;     // cmd_seq Node S báo gần nhất

bool pumpRemoteBegin() {
  const bool broadcast = memcmp(NODE_S_MAC, kZeroMac, sizeof(kZeroMac)) == 0;
  s_dest = broadcast ? kBroadcastMac : NODE_S_MAC;
  s_seq  = esp_random();
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, s_dest, 6);
  peer.channel = 0;              // 0 = kênh hiện tại của WiFi STA (Node S dò theo kênh này)
  peer.ifidx   = WIFI_IF_STA;
  peer.encrypt = false;
  if (esp_now_add_peer(&peer) != ESP_OK) {
    Serial.println(F("[PUMP] khong them duoc peer Node S"));
    return false;
  }
  s_ready = true;
  Serial.printf("[PUMP] bom o Node S %02X:%02X:%02X:%02X:%02X:%02X%s\n", s_dest[0], s_dest[1], s_dest[2],
                s_dest[3], s_dest[4], s_dest[5], broadcast ? " (BROADCAST: NODE_S_MAC chua dien)" : "");
  return true;
}

static void sendCmd(uint32_t now) {
  s_lastSentMs = now;
  if (!s_ready) return;
  const PumpCmdPacket pkt = {ESPNOW_PUMP_CMD_VERSION, static_cast<uint8_t>(s_desired ? 1 : 0),
                             PUMP_PULSE_HARD_MAX_MS, s_seq};
  esp_now_send(s_dest, reinterpret_cast<const uint8_t*>(&pkt), sizeof(pkt));   // lỗi: lần lặp sau gửi lại
}

void pumpRemoteSet(bool on) {
  if (on == s_desired) return;
  const uint32_t now = millis();
  s_desired = on;
  s_seq     = s_seq + 1;
  s_offSent = on ? 0 : 1;          // gói gửi ngay dưới đây là gói TẮT thứ nhất
  if (on) s_onSinceMs = now;
  sendCmd(now);
  Serial.printf("[PUMP] lenh %s -> Node S (seq=%lu)\n", on ? "BAT" : "TAT", (unsigned long)s_seq);
}

bool pumpRemoteDesired() { return s_desired; }

bool pumpRemoteConfirmFailed() {
  const bool ackOk = g_state.pumpOn && s_ackSeq == s_seq;
  return pumpConfirmFailed(s_desired, ackOk, millis(), s_onSinceMs);
}

void pumpRemoteLoop() {
  const uint32_t now = millis();
  if (!pumpCmdDue(s_desired, s_offSent, now, s_lastSentMs)) return;
  if (!s_desired) s_offSent = static_cast<uint8_t>(s_offSent + 1);
  sendCmd(now);
}

void pumpRemoteOnStatus(bool pumpOn, uint32_t cmdSeq) {
  if (pumpOn != g_state.pumpOn) {
    Serial.printf("[PUMP] Node S bao %s (cmd_seq=%lu)\n", pumpOn ? "DANG BOM" : "DA TAT", (unsigned long)cmdSeq);
  }
  g_state.pumpOn = pumpOn;
  s_ackSeq       = cmdSeq;
}

void pumpRemoteLinkLost() {
  // Node S im lặng > SOIL_TIMEOUT_MS: nó đã tự tắt bơm sau PUMP_CMD_TIMEOUT_MS (nếu còn sống).
  g_state.pumpOn = false;
}
