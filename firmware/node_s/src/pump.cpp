// pump.cpp — Bơm trên Node S
#include "pump.h"
#include <Arduino.h>
#include "config.h"
#include "pump_link.h"

static PumpRun  s_run = kPumpRunIdle;
static uint32_t s_lastDuty = UINT32_MAX;   // chưa ghi lần nào

static void attachChannel(int pin, uint8_t ch) {
  if (pin < 0) return;
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttachChannel(pin, PUMP_PWM_FREQ_HZ, PUMP_PWM_RES_BITS, ch);
#else
  ledcSetup(ch, PUMP_PWM_FREQ_HZ, PUMP_PWM_RES_BITS);
  ledcAttachPin(pin, ch);
#endif
}

static void writeChannel(int pin, uint8_t ch, uint32_t duty) {
  if (pin < 0) return;
  const uint32_t full = (1u << PUMP_PWM_RES_BITS) - 1;
  const uint32_t v = PUMP_ACTIVE_LOW ? full - duty : duty;
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(pin, v);
  (void)ch;
#else
  ledcWrite(ch, v);
#endif
}

static void writeDuty(uint32_t duty) {
  if (duty == s_lastDuty) return;
  writeChannel(PIN_PUMP, PUMP_LEDC_CH, duty);
  writeChannel(PIN_PUMP_MIRROR, PUMP_LEDC_CH_MIRROR, duty);
  s_lastDuty = duty;
}

void pumpBegin() {
  attachChannel(PIN_PUMP, PUMP_LEDC_CH);
  attachChannel(PIN_PUMP_MIRROR, PUMP_LEDC_CH_MIRROR);
  writeDuty(0);
}

static void logChange(bool wasOn, uint32_t now) {
  if (wasOn == s_run.on) return;
  if (s_run.on) {
    Serial.printf("[PUMP] BAT (lenh seq=%lu, toi da %lu ms)\n", (unsigned long)s_run.seq,
                  (unsigned long)s_run.maxMs);
  } else {
    const bool timedOut = now - s_run.lastCmdMs >= PUMP_CMD_TIMEOUT_MS;
    Serial.printf("[PUMP] TAT (%s)\n", timedOut ? "mat lenh Node M" : "lenh / het thoi gian xung");
  }
}

void pumpOnCommand(const PumpCmdPacket& cmd, uint32_t now) {
  const bool wasOn = s_run.on;
  s_run = pumpApplyCmd(s_run, cmd.on != 0, cmd.seq, cmd.max_ms, now);
  logChange(wasOn, now);
}

void pumpLoop(uint32_t now) {
  const bool wasOn = s_run.on;
  s_run = pumpTick(s_run, now);
  logChange(wasOn, now);
  writeDuty(s_run.on ? pumpRampDuty(now - s_run.startMs, PUMP_SOFTSTART_MS, PUMP_PWM_MAX) : 0);
}

bool pumpIsOn() { return s_run.on; }
uint32_t pumpCmdSeq() { return s_run.seq; }
