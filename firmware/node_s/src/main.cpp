// main.cpp — Firmware Node S (Yolo UNO #2 ở luống cây): đọc độ ẩm đất, chạy bơm theo lệnh
#include <Arduino.h>
#include <stdlib.h>
#include "config.h"
#include "espnow_packet.h"
#include "espnow_tx.h"
#include "soil.h"
#include "pump.h"
#include "espnow_rx_cmd.h"
#include "pump_link.h"
#include "role_guard.h"

static bool     s_sentOnce   = false;
static uint8_t  s_lastSentPct = SOIL_PCT_INVALID;
static uint32_t s_lastSendMs = 0;
static uint32_t s_lastLogMs  = 0;
static bool     s_lastSentPump = false;
static uint32_t s_lastSentCmdSeq = 0;
static uint32_t s_lastPumpTryMs = 0;

static bool shouldSend(const SoilReading& r, uint32_t now) {
  if (!r.ready) return false;
  if (!s_sentOnce) return true;                       // gói đầu tiên sau khi đủ mẫu
  const uint32_t sinceLast = now - s_lastSendMs;
  if (sinceLast >= HEARTBEAT_MS) return true;         // nhịp tim
  if (sinceLast < SOIL_SEND_MIN_GAP_MS) return false;
  const bool wasInvalid = s_lastSentPct == SOIL_PCT_INVALID;
  const bool isInvalid  = r.pct == SOIL_PCT_INVALID;
  if (wasInvalid != isInvalid) return true;           // đổi giữa đọc được / lỗi
  return !isInvalid && abs((int)r.pct - (int)s_lastSentPct) >= SOIL_SEND_DELTA;
}

static bool pumpReportDue(uint32_t now) {
  if (now - s_lastPumpTryMs < PUMP_REPORT_RETRY_MS) return false;
  if (pumpIsOn() != s_lastSentPump || pumpCmdSeq() != s_lastSentCmdSeq) return true;
  return pumpIsOn() && now - s_lastSendMs >= PUMP_CMD_REPEAT_MS;
}

static void sendReading(const SoilReading& r, uint32_t now) {
  const bool pumpOn = pumpIsOn();
  const uint32_t cmdSeq = pumpCmdSeq();
  const bool sent = espnowSendSoil(r.pct, r.raw, pumpOn, cmdSeq);
  // Mốc đất cập nhật kể cả khi esp_now_send lỗi, để không gửi dồn mỗi vòng loop().
  s_sentOnce      = true;
  s_lastSentPct   = r.pct;
  s_lastSendMs    = now;
  s_lastPumpTryMs = now;
  // Trạng thái bơm chỉ coi là đã báo khi gói thật sự vào hàng đợi (đang dò kênh thì chưa)
  if (sent) {
    s_lastSentPump   = pumpOn;
    s_lastSentCmdSeq = cmdSeq;
  }
}

static void logReading(const SoilReading& r, uint32_t now) {
  if (now - s_lastLogMs < SOIL_LOG_MS) return;
  s_lastLogMs = now;
  if (r.pct == SOIL_PCT_INVALID) Serial.printf("[SOIL] raw=%u pct=LOI\n", r.raw);
  else                           Serial.printf("[SOIL] raw=%u pct=%u%%\n", r.raw, r.pct);
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println(F("\n=== Node S (cam bien do am dat - luong cay) ==="));
  pumpBegin();          // bơm TẮT ngay khi khởi động (trước WiFi)
  // Nạp nhầm vào board Node M (MAC = NODE_M_MAC): dừng ở đây, bơm TẮT, không ESP-NOW. Xem role_guard.h.
  roleGuardHalt(NODE_M_MAC, "Node S", "Node M", "yolo_uno_gh");
  soilBegin();
#if !SOIL_CALIBRATED
  Serial.printf("[SOIL] CANH BAO: chua hieu chuan (DRY=%d WET=%d la gia tri tam) - xem config.h\n",
                SOIL_RAW_DRY, SOIL_RAW_WET);
#endif
  if (!espnowTxBegin()) Serial.println(F("[ESPNOW] khoi tao loi"));
  else if (!espnowRxCmdBegin()) Serial.println(F("[ESPNOW] khong dang ky duoc nhan lenh bom"));
}

void loop() {
  const uint32_t now = millis();
  PumpCmdPacket cmd;
  if (espnowTakeCmd(&cmd)) pumpOnCommand(cmd, now);
  pumpLoop(now);       // tự tắt khi mất lệnh / hết xung; khởi động mềm
  if (soilLoop()) logReading(soilLatest(), now);
  const SoilReading r = soilLatest();
  if (shouldSend(r, now) || (r.ready && pumpReportDue(now))) sendReading(r, now);
  espnowTxLoop();      // tự dò kênh khi mất ACK (không chặn: mỗi vòng 1 bước)
  espnowStatsLoop();
  delay(10);
}
