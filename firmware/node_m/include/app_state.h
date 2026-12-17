// app_state.h — Trạng thái dùng chung của toàn bộ Node M
#pragma once
#include <Arduino.h>
#include <math.h>
#include "config.h"

// Ai ra lệnh bật/tắt quạt — dùng để ghi log và đưa vào báo cáo.
enum class FanSource : uint8_t {
  NONE,
  RPC_CLOUD,   // RPC setFan từ CoreIOT (nút dashboard hoặc RuleChain)
  WEB_LOCAL,   // trang web trên board (/api/fan)
  GATEWAY,     // gateway Python gọi /api/fan
  BOOT,        // trạng thái lúc khởi động
  LOCAL_FALLBACK  // nhà kính: luật khí hậu tại chỗ khi mất CoreIOT
};

struct AppState {
  // --- Cảm biến DHT20 (M1) ---
  float temperature = NAN;
  float humidity    = NAN;
  bool  sensorValid = false;

  // --- ESP-NOW từ Node S đất (M2) ---
  uint32_t espnowRx     = 0;       // số gói nhận được
  uint32_t espnowLost   = 0;       // số gói bị mất (tính từ seq)

  // --- Quạt (M1, M4, M5) ---
  bool      fanOn     = false;
  FanSource fanSource = FanSource::BOOT;

  // --- Cloud (M4) ---
  bool mqttConnected = false;

  // --- Nhà kính (greenhouse_ctl.cpp, actuators.cpp, espnow_rx.cpp) ---
  bool  roofOpen  = false;
  bool  heaterOn  = false;
  bool  pumpOn    = false;
  float soilPct   = NAN;           // NAN khi chưa có / Node S gửi lỗi
  bool  soilLink  = false;         // còn nhận SoilPacket (< SOIL_TIMEOUT_MS)
  uint16_t soilRaw = 0;
};

extern AppState g_state;

// Tên nguồn lệnh quạt, để in log.
const char* fanSourceName(FanSource s);
