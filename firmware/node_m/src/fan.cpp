// fan.cpp — Điều khiển quạt: khóa đổi 2 s, khởi động mềm, chống sụt nguồn
#include <Arduino.h>
#include "fan.h"
#include "config.h"
#include "power_seq.h"
#include "motor_pwm.h"
#include "switch_lock.h"
#include "power_mode.h"
#include "boot_info.h"

static uint32_t s_lastSwitchMs = 0;
static bool     s_everSwitched = false;

static void writeRelay(bool on) {
#if FAN_SOFTSTART
  // Module đóng ngắt OhStem: bật = khởi động mềm (PWM tăng dần), tắt = duty 0 ngay.
  if (on) motorOn(MotorId::Fan);
  else motorOff(MotorId::Fan);
#else
  // Relay kích mức thấp thì "bật" = kéo chân xuống LOW, nên phải đảo logic.
  bool level = RELAY_ACTIVE_LOW ? !on : on;
  digitalWrite(PIN_FAN_RELAY, level ? HIGH : LOW);
#endif
}

static void applyFanOn() {
  writeRelay(true);
  s_lastSwitchMs = millis();
}

void fanBegin() {
#if FAN_SOFTSTART
  motorBegin(MotorId::Fan, PIN_FAN_RELAY, FAN_LEDC_CHANNEL, RELAY_ACTIVE_LOW,
             motorDutyMax(bootSafeMode(), FAN_PWM_MAX, FAN_SAFE_PWM_MAX));
#else
  pinMode(PIN_FAN_RELAY, OUTPUT);
#endif
  writeRelay(false);            // khởi động luôn ở trạng thái TẮT (an toàn)
  g_state.fanOn     = false;
  g_state.fanSource = FanSource::BOOT;
}

bool fanSet(bool on, FanSource source) {
  // 1) Lệnh trùng trạng thái -> không làm gì
  if (on == g_state.fanOn) return true;

  // 2) Chống bật tắt liên tục
  uint32_t now = millis();
  // Lần đổi đầu tiên sau khi boot luôn được phép (s_everSwitched = false).
  if (switchLocked(s_everSwitched, now, s_lastSwitchMs, FAN_MIN_SWITCH_MS)) {
    Serial.printf("[FAN] tu choi, doi qua nhanh (nguon: %s)\n", fanSourceName(source));
    return false;
  }

  // 3) Thực hiện: BẬT qua power_seq (có thể hoãn), TẮT ghi ngay
  if (on) {
    psRequestOn(PsLoad::Fan, applyFanOn);
  } else {
    psCancel(PsLoad::Fan);
    writeRelay(false);
  }
  g_state.fanOn     = on;
  g_state.fanSource = source;
  s_lastSwitchMs    = now;
  s_everSwitched    = true;
  Serial.printf("[FAN] %s (nguon: %s)\n", on ? "BAT" : "TAT", fanSourceName(source));
  return true;
}

bool fanIsOn() { return g_state.fanOn; }

bool fanSwitchLocked(bool on) {
  if (on == g_state.fanOn) return false;
  return switchLocked(s_everSwitched, millis(), s_lastSwitchMs, FAN_MIN_SWITCH_MS);
}
