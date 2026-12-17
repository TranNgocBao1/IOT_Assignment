// actuators.h — Cửa mái (servo), sưởi (relay), bơm (lệnh ESP-NOW sang Node S); quạt dùng fanSet() (fan.h).
#pragma once
#include <Arduino.h>
#include "app_state.h"

// Mọi relay TẮT, mái ĐÓNG. Gọi đầu setup(), trước WiFi.
void actuatorsBegin();
// Gọi mỗi vòng loop(): ngắt xung servo sau khi quay xong (SERVO_SETTLE_MS).
void actuatorsLoop();

// Mái / sưởi có khóa đổi ACT_MIN_SWITCH_MS riêng mỗi thiết bị (như quạt).
bool roofSet(bool open, FanSource source);
bool heaterSet(bool on, FanSource source);
void heaterForceOff(const char* reason);   // an toàn: bỏ qua khóa ACT_MIN_SWITCH_MS
// Còn bị khóa không (để kiểm tra cả lệnh trước khi áp: lệnh nhà kính là nguyên tử).
bool roofLocked(bool open);
bool heaterLocked(bool on);   // quạt: fanSwitchLocked() trong fan.h

// Bơm: chỉ greenhouse_ctl gọi (theo máy trạng thái tưới).
bool pumpWrite(bool on);

