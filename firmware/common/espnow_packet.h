// espnow_packet.h — Cấu trúc gói ESP-NOW dùng CHUNG cho Node S (gửi) và Node M (nhận), T06 ESP-NOW
#pragma once
#include <stdint.h>

// Nhà kính (glass-home): Node S gửi độ ẩm đất + trạng thái bơm thật.
#define ESPNOW_SOIL_PKT_VERSION 4
#define SOIL_PCT_INVALID 255

typedef struct __attribute__((packed)) {
  uint8_t  version;      // = ESPNOW_SOIL_PKT_VERSION
  uint8_t  node_id;
  uint8_t  soil_pct;     // 0..100, SOIL_PCT_INVALID khi đọc lỗi
  uint16_t soil_raw;     // giá trị ADC thô (chẩn đoán, hiệu chuẩn)
  uint32_t seq;
  uint8_t  pump_on;      // 1 = bơm trên Node S đang chạy thật
  uint32_t cmd_seq;
} SoilPacket;

static_assert(sizeof(SoilPacket) == 14, "SoilPacket phai 14 byte (packed)");

// Node M -> Node S: lệnh bơm (trạng thái mong muốn).
#define ESPNOW_PUMP_CMD_VERSION 0x41

typedef struct __attribute__((packed)) {
  uint8_t  version;      // = ESPNOW_PUMP_CMD_VERSION
  uint8_t  on;           // 1 = bơm, 0 = tắt
  uint32_t max_ms;
  uint32_t seq;
} PumpCmdPacket;

static_assert(sizeof(PumpCmdPacket) == 10, "PumpCmdPacket phai 10 byte (packed)");
static_assert(ESPNOW_PUMP_CMD_VERSION != ESPNOW_SOIL_PKT_VERSION, "hai loai goi phai khac byte dau");
