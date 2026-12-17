// espnow_tx.cpp — ESP-NOW phía Node S + tự dò kênh của Node M
#include "espnow_tx.h"
#include <Arduino.h>
#include <Preferences.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <esp_idf_version.h>
#include <string.h>
#include "config.h"
#include "espnow_packet.h"

enum class TxState : uint8_t { Locked, Searching, Backoff };
enum ProbeResult : uint8_t { PROBE_NONE = 0, PROBE_OK = 1, PROBE_FAIL = 2 };

static const uint8_t kZeroMac[6]      = {0, 0, 0, 0, 0, 0};
static const uint8_t kBroadcastMac[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
static const char*   kNvsNamespace    = "nodes";
static const char*   kNvsKeyChannel   = "ch";
static const uint8_t kChannelCount    = ESPNOW_CH_MAX - ESPNOW_CH_MIN + 1;

static const uint8_t* s_destMac     = NODE_M_MAC;
static bool           s_isBroadcast = false;
static uint32_t       s_seq         = 0;
static SoilPacket     s_lastPkt;                 // gói dữ liệu cuối (dùng làm probe)
static bool           s_havePkt     = false;

// ---- Trạng thái chỉ loop() đọc/ghi --------------------------------------------
static TxState  s_state          = TxState::Locked;
static uint8_t  s_channel        = ESPNOW_CHANNEL; // kênh đang khóa
static uint8_t  s_radioChannel   = 0;              // kênh radio đang đặt (0 = chưa đặt)
static bool     s_confirmed      = false;          // kênh khóa đã được dữ liệu có ACK xác nhận
static uint8_t  s_scanChannel    = ESPNOW_CHANNEL; // kênh đang thử khi dò
static uint8_t  s_scanTried      = 0;              // số kênh đã thử trong vòng quét này
static uint8_t  s_scanAcks       = 0;              // số ACK liên tiếp ở s_scanChannel
static bool     s_probeActive    = false;          // có probe đang chờ kết quả
static uint32_t s_probeSentMs    = 0;
static uint32_t s_nextProbeMs    = 0;
static uint32_t s_searchStartMs  = 0;
static uint32_t s_backoffUntilMs = 0;
static bool     s_reportedNotFound = false;        // chỉ log "không thấy" 1 lần mỗi đợt mất
static uint8_t  s_savedChannel   = 0;              // kênh đã lưu NVS (0 = chưa có)
static uint32_t s_lastNvsWriteMs = 0;
static bool     s_nvsWritten     = false;
static uint32_t s_lastStatsMs    = 0;

// ---- Ghép callback onSent với gói: mỗi biến chỉ một nơi ghi -------------------------------
static volatile uint32_t s_sentCount = 0;          // chỉ loop() ghi
static volatile uint32_t s_probeIdx  = 0;          // chỉ loop() ghi
static volatile bool     s_probeArmed = false;     // chỉ loop() ghi
static volatile uint32_t s_doneCount = 0;          // chỉ onSent() ghi
static volatile uint8_t  s_probeResult = PROBE_NONE; // onSent() ghi kết quả; loop() đặt NONE trước khi gửi
static volatile uint32_t s_sendOk = 0, s_sendFail = 0;  // chỉ onSent() ghi (thống kê gói dữ liệu)
static volatile uint32_t s_consecFail = 0;         // chỉ onSent() ghi: gói liên tiếp không ACK
static volatile uint32_t s_consecDataOk = 0;       // chỉ onSent() ghi: gói dữ liệu liên tiếp có ACK

// Chữ ký callback đổi từ ESP-IDF 5.5 (core 3.3.x): tham số đầu là wifi_tx_info_t.
#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 0)
static void onSent(const wifi_tx_info_t* info, esp_now_send_status_t status) {
#else
static void onSent(const uint8_t* mac, esp_now_send_status_t status) {
#endif
  // "x = x + 1" thay "x++" vì C++20 bỏ ++ trên biến volatile.
  const uint32_t idx = s_doneCount;
  s_doneCount = idx + 1;
  const bool ok = status == ESP_NOW_SEND_SUCCESS;
  if (ok) {
    s_consecFail = 0;
  } else {
    s_consecFail = s_consecFail + 1;
    s_consecDataOk = 0;
  }
  if (s_probeArmed && idx == s_probeIdx) {
    s_probeResult = ok ? PROBE_OK : PROBE_FAIL;
    return;
  }
  if (ok) {
    s_sendOk = s_sendOk + 1;
    s_consecDataOk = s_consecDataOk + 1;
  } else {
    s_sendFail = s_sendFail + 1;
  }
}

static bool validChannel(uint8_t ch) { return ch >= ESPNOW_CH_MIN && ch <= ESPNOW_CH_MAX; }
static uint8_t nextChannel(uint8_t ch) { return ch >= ESPNOW_CH_MAX ? ESPNOW_CH_MIN : (uint8_t)(ch + 1); }

// Còn gói đã gửi mà chưa có callback? (so sánh có dấu: an toàn khi đếm tràn)
static bool txPending() { return (int32_t)(s_sentCount - s_doneCount) > 0; }

static void setChannel(uint8_t ch) {
  if (ch == s_radioChannel) return;
  esp_wifi_set_promiscuous(true);
  esp_wifi_set_channel(ch, WIFI_SECOND_CHAN_NONE);
  esp_wifi_set_promiscuous(false);
  s_radioChannel = ch;
}

// Đưa gói vào hàng đợi; chỉ đếm khi thành công (thất bại thì không có callback).
static bool sendPacket() {
  s_sentCount = s_sentCount + 1;
  if (esp_now_send(s_destMac, (const uint8_t*)&s_lastPkt, sizeof(s_lastPkt)) == ESP_OK) return true;
  s_sentCount = s_sentCount - 1;
  return false;
}

static uint8_t loadChannel() {
  Preferences prefs;
  if (!prefs.begin(kNvsNamespace, true)) return ESPNOW_CHANNEL;   // lần đầu: chưa có namespace
  const uint8_t ch = prefs.getUChar(kNvsKeyChannel, 0);
  prefs.end();
  s_savedChannel = validChannel(ch) ? ch : 0;
  return validChannel(ch) ? ch : ESPNOW_CHANNEL;
}

// Chỉ ghi khi kênh đổi, tối đa 1 lần / ESPNOW_NVS_MIN_WRITE_MS. Bị chặn thì loop() gọi lại sau.
static void saveChannel(uint8_t ch, uint32_t now) {
  if (ch == s_savedChannel) return;
  if (s_nvsWritten && now - s_lastNvsWriteMs < ESPNOW_NVS_MIN_WRITE_MS) return;
  Preferences prefs;
  if (!prefs.begin(kNvsNamespace, false)) return;
  prefs.putUChar(kNvsKeyChannel, ch);
  prefs.end();
  s_savedChannel   = ch;
  s_lastNvsWriteMs = now;
  s_nvsWritten     = true;
  Serial.printf("[ESPNOW] da luu kenh %u vao NVS\n", ch);
}

static void chooseDestMac() {
  s_isBroadcast = memcmp(NODE_M_MAC, kZeroMac, sizeof(kZeroMac)) == 0;
  s_destMac     = s_isBroadcast ? kBroadcastMac : NODE_M_MAC;
}

bool espnowTxBegin() {
  chooseDestMac();
  if (s_isBroadcast) {
    Serial.println(F("[ESPNOW] CANH BAO: NODE_M_MAC chua dien (toan 0) trong include/config.h"));
    Serial.println(F("[ESPNOW] -> dang gui BROADCAST: khong co ACK, KHONG tu do kenh"));
  }
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  s_channel = s_isBroadcast ? (uint8_t)ESPNOW_CHANNEL : loadChannel();
  setChannel(s_channel);

  if (esp_now_init() != ESP_OK) return false;
  esp_now_register_send_cb(onSent);

  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, s_destMac, 6);
  peer.channel = 0;                     // 0 = kênh hiện tại: đổi kênh không cần sửa peer
  peer.ifidx   = WIFI_IF_STA;
  peer.encrypt = false;                 // broadcast bắt buộc không mã hóa
  if (esp_now_add_peer(&peer) != ESP_OK) return false;

  Serial.printf("[ESPNOW] MAC Node S: %s, kenh bat dau %u%s\n", WiFi.macAddress().c_str(),
                s_channel, s_savedChannel ? " (tu NVS)" : "");
  return true;
}

bool espnowIsBroadcast() { return s_isBroadcast; }
uint8_t espnowChannel() { return s_channel; }

// Kênh bắt đầu vòng quét: kênh đã được dữ liệu xác nhận, nếu không thì kênh NVS.
static uint8_t trustedChannel() {
  if (s_confirmed || s_savedChannel == 0) return s_channel;
  return s_savedChannel;
}

static void startScan(uint32_t now) {
  s_state       = TxState::Searching;
  s_scanChannel = trustedChannel();
  s_scanTried   = 0;
  s_scanAcks    = 0;
  s_probeActive = false;
  s_nextProbeMs = now;
}

static void lockChannel(uint8_t ch, uint32_t now) {
  Serial.printf("[ESPNOW] khoa kenh %u (%u ACK, do mat %lu ms)\n", ch, ESPNOW_CONFIRM_ACKS,
                (unsigned long)(now - s_searchStartMs));
  s_channel          = ch;
  s_state            = TxState::Locked;
  s_confirmed        = false;           // chờ ESPNOW_NVS_CONFIRM_PKTS gói dữ liệu có ACK
  s_reportedNotFound = false;
}

static void enterBackoff(uint32_t now) {
  s_state          = TxState::Backoff;
  s_backoffUntilMs = now + ESPNOW_SEARCH_BACKOFF_MS;
  if (!s_reportedNotFound) {
    Serial.printf("[ESPNOW] khong thay Node M o kenh %u-%u, thu lai moi %u ms\n",
                  ESPNOW_CH_MIN, ESPNOW_CH_MAX, ESPNOW_SEARCH_BACKOFF_MS);
    s_reportedNotFound = true;
  }
}

// Probe xong mà thất bại: sang kênh kế, hoặc nghỉ nếu đã thử đủ 13 kênh.
static void advanceScan(uint32_t now) {
  s_scanAcks = 0;
  s_scanTried++;
  if (s_scanTried >= kChannelCount) {
    enterBackoff(now);
    return;
  }
  s_scanChannel = nextChannel(s_scanChannel);
  s_nextProbeMs = now;
}

// Đọc kết quả probe đang chờ. Trả false nếu vẫn đang chờ.
static bool collectProbe(uint32_t now) {
  const uint8_t result = s_probeResult;
  if (result == PROBE_NONE) {
    if (now - s_probeSentMs < ESPNOW_PROBE_TIMEOUT_MS) return false;
    // Watchdog: callback không về (không nên xảy ra). Đồng bộ lại bộ đếm, coi như không ACK.
    s_sentCount = s_doneCount;
  }
  s_probeActive = false;
  s_probeArmed  = false;
  if (result != PROBE_OK) {
    advanceScan(now);
    return true;
  }
  s_scanAcks++;
  if (s_scanAcks >= ESPNOW_CONFIRM_ACKS) {
    lockChannel(s_scanChannel, now);
  } else {
    s_nextProbeMs = now + ESPNOW_CONFIRM_GAP_MS;   // probe xác nhận ở cùng kênh, sau một quãng
  }
  return true;
}

static void stepScan(uint32_t now) {
  if (s_probeActive) {
    collectProbe(now);
    return;
  }
  // Chưa đến giờ, hoặc còn gói dữ liệu cũ đang bay: không đổi kênh / không gửi probe.
  if ((int32_t)(now - s_nextProbeMs) < 0 || txPending()) return;
  setChannel(s_scanChannel);
  s_probeResult = PROBE_NONE;
  s_probeIdx    = s_sentCount;          // không có gói đang bay -> callback kế tiếp là của probe
  s_probeArmed  = true;
  s_probeActive = true;
  s_probeSentMs = now;
  if (!sendPacket()) s_probeResult = PROBE_FAIL;   // không vào hàng đợi: coi như không ACK
}

static void stepLocked(uint32_t now) {
  if (s_consecFail >= ESPNOW_FAILS_BEFORE_SEARCH) {
    s_searchStartMs = now;
    Serial.printf("[ESPNOW] mat ACK o kenh %u -> do kenh\n", s_channel);
    startScan(now);
    return;
  }
  if (s_consecDataOk >= ESPNOW_NVS_CONFIRM_PKTS) {
    s_confirmed = true;
    saveChannel(s_channel, now);        // bị giới hạn tần suất thì vòng sau thử lại
  }
}

void espnowTxLoop() {
  if (s_isBroadcast || !s_havePkt) return;   // broadcast không có ACK; chưa có gói để làm probe
  const uint32_t now = millis();
  switch (s_state) {
    case TxState::Locked:
      stepLocked(now);
      break;
    case TxState::Searching:
      stepScan(now);
      break;
    case TxState::Backoff:
      if ((int32_t)(now - s_backoffUntilMs) >= 0) startScan(now);
      break;
  }
}

bool espnowSendSoil(uint8_t pct, uint16_t raw, bool pumpOn, uint32_t cmdSeq) {
  s_lastPkt.version  = ESPNOW_SOIL_PKT_VERSION;
  s_lastPkt.node_id  = NODE_ID;
  s_lastPkt.soil_pct = pct;
  s_lastPkt.soil_raw = raw;
  s_lastPkt.pump_on  = pumpOn ? 1 : 0;
  s_lastPkt.cmd_seq  = cmdSeq;
  if (s_state != TxState::Locked) {
    // Đang dò kênh: chỉ cập nhật số đo cho probe, KHÔNG tăng seq, không gửi.
    if (!s_havePkt) s_lastPkt.seq = s_seq;
    s_havePkt = true;
    return false;
  }
  s_lastPkt.seq = s_seq++;
  s_havePkt = true;
  // Đưa vào hàng đợi; ACK thật sự báo về ở onSent().
  if (!sendPacket()) {
    Serial.printf("[ESPNOW] gui loi seq=%lu\n", (unsigned long)s_lastPkt.seq);
    return false;
  }
  return true;
}

void espnowStatsLoop() {
  if (millis() - s_lastStatsMs < STATS_INTERVAL_MS) return;
  s_lastStatsMs = millis();
  const uint32_t ok = s_sendOk, fail = s_sendFail;
  const uint32_t total = ok + fail;
  Serial.printf("[ESPNOW] thong ke: ok=%lu loi=%lu (%.1f%% loi) kenh %u%s\n",
                (unsigned long)ok, (unsigned long)fail,
                total ? 100.0f * fail / total : 0.0f, s_channel,
                s_isBroadcast ? " [BROADCAST, khong ACK - khong dung cho bao cao]" : "");
}
