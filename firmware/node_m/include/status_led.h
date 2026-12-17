// status_led.h — Đèn báo trạng thái nhà kính
#pragma once
#include "config.h"

#include <stdint.h>

void statusLedBegin();   // pinMode + tắt cả hai đèn
void statusLedLoop();    // gọi mỗi vòng loop(), không chặn

// Hàm thuần (dễ kiểm thử): trạng thái mong muốn của 2 đèn tại thời điểm nowMs.
struct LedLevels {
  bool warn;
  bool ok;
};
LedLevels statusLedCompute(uint8_t alarms, bool irrigationFault, bool mqttConnected, uint32_t nowMs);
