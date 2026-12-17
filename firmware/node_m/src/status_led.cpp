// status_led.cpp — Đèn vàng / xanh của module đèn giao thông
#include "status_led.h"

#include <Arduino.h>
#include "app_state.h"
#include "greenhouse_ctl.h"

static bool s_warnOn = false;
static bool s_okOn   = false;

static void writeLed(uint8_t pin, bool on) {
  const bool level = LED_ACTIVE_LOW ? !on : on;
  digitalWrite(pin, level ? HIGH : LOW);
}

LedLevels statusLedCompute(uint8_t alarms, bool irrigationFault, bool mqttConnected, uint32_t nowMs) {
  const bool anyAlarm   = alarms != 0 || irrigationFault;
  const bool blinkPhase = ((nowMs / LED_BLINK_MS) % 2u) == 0u;
  LedLevels out;
  out.warn = irrigationFault ? blinkPhase : anyAlarm;
  out.ok   = !anyAlarm && mqttConnected;
  return out;
}

void statusLedBegin() {
#if STATUS_LED_WARN_ENABLED
  pinMode(PIN_LED_WARN, OUTPUT);
  writeLed(PIN_LED_WARN, false);
#endif
  pinMode(PIN_LED_OK, OUTPUT);
  writeLed(PIN_LED_OK, false);
  s_warnOn = false;
  s_okOn   = false;
}

void statusLedLoop() {
  const GhStatus st = ghGetStatus();
  const LedLevels want = statusLedCompute(st.alarms, st.irrigationFault, g_state.mqttConnected, millis());
#if STATUS_LED_WARN_ENABLED   // tắt khi GPIO 7 đã nhường cho đèn sưởi (config.h)
  if (want.warn != s_warnOn) {
    writeLed(PIN_LED_WARN, want.warn);
    s_warnOn = want.warn;
  }
#endif
  if (want.ok != s_okOn) {
    writeLed(PIN_LED_OK, want.ok);
    s_okOn = want.ok;
  }
}
