// espnow_tx.h — Gửi SoilPacket v4 (đất + trạng thái bơm) từ Node S sang Node M qua ESP-NOW, tự dò kênh
#pragma once
#include <stdint.h>

bool espnowTxBegin();                           // đọc kênh từ NVS, init ESP-NOW, add peer
// true nếu gói được đưa vào hàng đợi gửi. pumpOn/cmdSeq: trạng thái bơm thật + seq lệnh đã áp.
bool espnowSendSoil(uint8_t pct, uint16_t raw, bool pumpOn, uint32_t cmdSeq);
void espnowTxLoop();                            // gọi mỗi vòng loop(): máy trạng thái dò kênh
bool espnowIsBroadcast();                       // NODE_M_MAC chưa điền -> gửi broadcast, không dò
uint8_t espnowChannel();                        // kênh đang dùng
void espnowStatsLoop();                         // in thống kê ok/lỗi mỗi STATS_INTERVAL_MS
