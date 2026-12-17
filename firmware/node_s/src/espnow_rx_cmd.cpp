// espnow_rx_cmd.cpp — Node S nhận lệnh bơm từ Node M
#include "espnow_rx_cmd.h"
#include <Arduino.h>
#include <esp_now.h>
#include <string.h>
#include "config.h"

static portMUX_TYPE   s_mux = portMUX_INITIALIZER_UNLOCKED;
static PumpCmdPacket  s_pending;
static volatile bool  s_hasPending = false;
static const uint8_t  kZeroMac[6] = {0, 0, 0, 0, 0, 0};

// NODE_M_MAC chưa điền (toàn 0) thì không lọc theo MAC nguồn.
static bool fromNodeM(const uint8_t* src) {
  if (memcmp(NODE_M_MAC, kZeroMac, sizeof(kZeroMac)) == 0) return true;
  return src != nullptr && memcmp(src, NODE_M_MAC, sizeof(kZeroMac)) == 0;
}

#if ESP_ARDUINO_VERSION_MAJOR >= 3
static void onRecv(const esp_now_recv_info_t* info, const uint8_t* data, int len) {
  const uint8_t* src = info ? info->src_addr : nullptr;
#else
static void onRecv(const uint8_t* src, const uint8_t* data, int len) {
#endif
  if (len != (int)sizeof(PumpCmdPacket) || data[0] != ESPNOW_PUMP_CMD_VERSION) return;
  if (!fromNodeM(src)) return;
  portENTER_CRITICAL(&s_mux);
  memcpy(&s_pending, data, sizeof(PumpCmdPacket));
  s_hasPending = true;
  portEXIT_CRITICAL(&s_mux);
}

bool espnowRxCmdBegin() {
  return esp_now_register_recv_cb(onRecv) == ESP_OK;
}

bool espnowTakeCmd(PumpCmdPacket* out) {
  if (!s_hasPending) return false;
  portENTER_CRITICAL(&s_mux);
  *out = s_pending;
  s_hasPending = false;
  portEXIT_CRITICAL(&s_mux);
  return true;
}
