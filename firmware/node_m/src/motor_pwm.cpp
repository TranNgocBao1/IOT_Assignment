// motor_pwm.cpp — Khởi động mềm (soft start) cho quạt mini USB (bơm ở Node S)
#include "motor_pwm.h"
#include "config.h"

#include <Arduino.h>

struct Motor {
  uint8_t  pin;
  uint8_t  channel;
  bool     activeLow;
  bool     ready;
  uint32_t maxDuty;
  volatile bool     ramping;   // đang tăng duty
  volatile bool     on;        // đang bật (ramp hoặc đã đủ duty)
  volatile uint32_t startMs;
};

static const uint8_t kCount   = static_cast<uint8_t>(MotorId::Count);
static const uint32_t kFullScale = (1u << MOTOR_PWM_RES_BITS) - 1;
static Motor        s_motor[kCount] = {};
static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;

uint32_t motorRampDuty(uint32_t elapsedMs, uint32_t rampMs, uint32_t maxDuty) {
  if (rampMs == 0 || elapsedMs >= rampMs) return maxDuty;
  return static_cast<uint32_t>((static_cast<uint64_t>(maxDuty) * elapsedMs) / rampMs);
}

// Gọi trong s_mux. Đảo mức nếu module kích mức thấp.
static void writeDuty(const Motor& m, uint32_t duty) {
  const uint32_t v = m.activeLow ? kFullScale - duty : duty;
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(m.pin, v);
#else
  ledcWrite(m.channel, v);
#endif
}

void motorBegin(MotorId id, uint8_t pin, uint8_t channel, bool activeLow, uint32_t maxDuty) {
  const uint8_t i = static_cast<uint8_t>(id);
  if (i >= kCount) return;
  Motor& m = s_motor[i];
  m.pin       = pin;
  m.channel   = channel;
  m.activeLow = activeLow;
  m.maxDuty   = maxDuty > kFullScale ? kFullScale : maxDuty;
  m.ramping   = false;
  m.on        = false;
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttachChannel(pin, MOTOR_PWM_FREQ_HZ, MOTOR_PWM_RES_BITS, channel);
#else
  ledcSetup(channel, MOTOR_PWM_FREQ_HZ, MOTOR_PWM_RES_BITS);
  ledcAttachPin(pin, channel);
#endif
  portENTER_CRITICAL(&s_mux);
  writeDuty(m, 0);
  portEXIT_CRITICAL(&s_mux);
  m.ready = true;
}

void motorOn(MotorId id) {
  const uint8_t i = static_cast<uint8_t>(id);
  if (i >= kCount || !s_motor[i].ready) return;
  Motor& m = s_motor[i];
  portENTER_CRITICAL(&s_mux);
  if (!m.on) {
    m.on      = true;
    m.ramping = true;
    m.startMs = millis();
  }
  portEXIT_CRITICAL(&s_mux);
}

void motorOff(MotorId id) {
  const uint8_t i = static_cast<uint8_t>(id);
  if (i >= kCount || !s_motor[i].ready) return;
  Motor& m = s_motor[i];
  portENTER_CRITICAL(&s_mux);
  m.on      = false;
  m.ramping = false;
  writeDuty(m, 0);
  portEXIT_CRITICAL(&s_mux);
}

void motorLoop() {
  for (uint8_t i = 0; i < kCount; i++) {
    Motor& m = s_motor[i];
    if (!m.ready || !m.ramping) continue;
    portENTER_CRITICAL(&s_mux);
    if (m.ramping) {   // kiểm tra lại trong khóa: watchdog có thể vừa tắt
      // Đọc millis() trong khóa: startMs không thể mới hơn now (tránh elapsed âm -> tràn -> 100 %).
      const uint32_t elapsed = millis() - m.startMs;
      writeDuty(m, motorRampDuty(elapsed, MOTOR_SOFTSTART_MS, m.maxDuty));
      if (elapsed >= MOTOR_SOFTSTART_MS) m.ramping = false;
    }
    portEXIT_CRITICAL(&s_mux);
#ifdef MOTOR_DEBUG_LOG
    static uint32_t s_lastLog[kCount] = {};
    if (millis() - s_lastLog[i] >= 100) {
      s_lastLog[i] = millis();
      Serial.printf("[MOTOR] %u duty=%lu\n", i,
                    (unsigned long)motorRampDuty(millis() - m.startMs, MOTOR_SOFTSTART_MS, m.maxDuty));
      Serial.flush();
    }
#endif
  }
}

