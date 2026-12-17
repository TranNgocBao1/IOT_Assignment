// espnow_rx_cmd.h — Node S nhận lệnh bơm (PumpCmdPacket) từ Node M qua ESP-NOW
#pragma once
#include "espnow_packet.h"

bool espnowRxCmdBegin();                  // gọi SAU espnowTxBegin() (esp_now_init đã chạy)
bool espnowTakeCmd(PumpCmdPacket* out);   // lấy lệnh mới nhất (nếu có) trong loop()
