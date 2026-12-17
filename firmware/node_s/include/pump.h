// pump.h — Bơm trên Node S: PWM khởi động mềm, chạy theo lệnh của Node M (pump_link.h)
#pragma once
#include <stdint.h>
#include "espnow_packet.h"

void pumpBegin();                                    // 2 chân bơm TẮT ngay khi khởi động
void pumpOnCommand(const PumpCmdPacket& cmd, uint32_t now);   // áp lệnh vừa nhận
void pumpLoop(uint32_t now);                         // tự tắt khi mất lệnh / quá max_ms; ramp duty
bool pumpIsOn();                                     // trạng thái thật (báo về Node M)
uint32_t pumpCmdSeq();                               // seq lệnh cuối đã áp
