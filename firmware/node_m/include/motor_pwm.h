// motor_pwm.h — Khởi động mềm quạt qua module đóng ngắt 2 kênh (PWM LEDC).
#pragma once
#include <stdint.h>

enum class MotorId : uint8_t { Fan = 0, Count = 1 };

// Hàm thuần (test được): duty tại thời điểm elapsed của ramp.
uint32_t motorRampDuty(uint32_t elapsedMs, uint32_t rampMs, uint32_t maxDuty);

void motorBegin(MotorId id, uint8_t pin, uint8_t channel, bool activeLow, uint32_t maxDuty);
void motorOn(MotorId id);    // bắt đầu ramp (đang chạy / đang ramp thì giữ nguyên)
void motorOff(MotorId id);   // duty 0 ngay; gọi được từ task khác
void motorLoop();            // gọi mỗi vòng loop(): bước ramp
