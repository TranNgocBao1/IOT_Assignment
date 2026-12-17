// actuators.cpp — Cửa mái (servo), sưởi; bơm (lệnh sang Node S)
#include "actuators.h"

#include "config.h"
#include "pump_remote.h"
#include "power_seq.h"
#include "switch_lock.h"

static uint32_t s_roofSwitchMs = 0, s_heaterSwitchMs = 0;
static bool     s_roofEver = false, s_heaterEver = false;
static bool     s_servoPulsing = false;   // đang phát xung servo
static uint32_t s_servoIdleAtMs = 0;      // lúc ngắt xung (sau SERVO_SETTLE_MS)

static void writeLevel(uint8_t pin, bool activeLow, bool on) {
  digitalWrite(pin, (activeLow ? !on : on) ? HIGH : LOW);
}

// Sưởi: chân chính + chân phụ PIN_HEATER_MIRROR (nhóm chỉ có 1 đèn ở cổng D4-D3, xem config.h).
static void writeHeater(bool on) {
  writeLevel(PIN_HEATER_RELAY, HEATER_ACTIVE_LOW, on);
  if (PIN_HEATER_MIRROR >= 0) writeLevel(PIN_HEATER_MIRROR, HEATER_ACTIVE_LOW, on);
}

static void writeServoDuty(uint32_t duty) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(PIN_ROOF_SERVO, duty);
#else
  ledcWrite(SERVO_LEDC_CHANNEL, duty);
#endif
}

// Phát xung servo; actuatorsLoop() ngắt xung sau SERVO_SETTLE_MS.
static void writeServoUs(uint32_t us) {
  writeServoDuty(us * ((1u << SERVO_RES_BITS) - 1) / (1000000u / SERVO_FREQ_HZ));
  s_servoPulsing  = true;
  s_servoIdleAtMs = millis() + SERVO_SETTLE_MS;
}

// Bật thật (power_seq gọi, có thể sau khi hoãn): khóa ACT_MIN_SWITCH_MS tính từ lúc tải bật thật.
static void applyRoofOpen() {
  writeServoUs(ROOF_OPEN_US);
  s_roofSwitchMs = millis();
}
static void applyHeaterOn() {
  writeHeater(true);
  s_heaterSwitchMs = millis();
}

void actuatorsLoop() {
  if (s_servoPulsing && (int32_t)(millis() - s_servoIdleAtMs) >= 0) {
    writeServoDuty(0);   // không xung: servo thả lỏng, không ăn dòng giữ
    s_servoPulsing = false;
  }
}

void actuatorsBegin() {
  // Bơm đã chuyển sang Node S: kênh bơm cũ của module USB (GPIO 18) giữ mức TẮT.
  pinMode(PIN_PUMP_RELAY, OUTPUT);
  digitalWrite(PIN_PUMP_RELAY, PUMP_ACTIVE_LOW ? HIGH : LOW);
  pinMode(PIN_HEATER_RELAY, OUTPUT);
  if (PIN_HEATER_MIRROR >= 0) pinMode(PIN_HEATER_MIRROR, OUTPUT);
  writeHeater(false);
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttach(PIN_ROOF_SERVO, SERVO_FREQ_HZ, SERVO_RES_BITS);
#else
  ledcSetup(SERVO_LEDC_CHANNEL, SERVO_FREQ_HZ, SERVO_RES_BITS);
  ledcAttachPin(PIN_ROOF_SERVO, SERVO_LEDC_CHANNEL);
#endif
  writeServoUs(ROOF_CLOSED_US);
  g_state.roofOpen = g_state.heaterOn = g_state.pumpOn = false;
}

static bool locked(bool want, bool current, bool ever, uint32_t lastMs) {
  return want != current && switchLocked(ever, millis(), lastMs, ACT_MIN_SWITCH_MS);
}

bool roofLocked(bool open) { return locked(open, g_state.roofOpen, s_roofEver, s_roofSwitchMs); }
bool heaterLocked(bool on) { return locked(on, g_state.heaterOn, s_heaterEver, s_heaterSwitchMs); }

bool roofSet(bool open, FanSource source) {
  if (open == g_state.roofOpen) return true;
  if (roofLocked(open)) {
    Serial.printf("[ROOF] tu choi, doi qua nhanh (nguon: %s)\n", fanSourceName(source));
    return false;
  }
  if (open) {
    psRequestOn(PsLoad::Roof, applyRoofOpen);
  } else {
    if (psPending(PsLoad::Roof)) {
      psCancel(PsLoad::Roof);           // lệnh MỞ chưa áp: servo vẫn đang ở vị trí đóng, không quay
    } else {
      writeServoUs(ROOF_CLOSED_US);
      psNoteLoadOn();                   // servo quay cũng ăn dòng: tải kế tiếp chờ giãn cách
    }
  }
  g_state.roofOpen = open;
  s_roofSwitchMs = millis();
  s_roofEver = true;
  Serial.printf("[ROOF] %s (nguon: %s)\n", open ? "MO" : "DONG", fanSourceName(source));
  return true;
}

bool heaterSet(bool on, FanSource source) {
  if (on == g_state.heaterOn) return true;
  if (heaterLocked(on)) {
    Serial.printf("[HEAT] tu choi, doi qua nhanh (nguon: %s)\n", fanSourceName(source));
    return false;
  }
  if (on) {
    psRequestOn(PsLoad::Heater, applyHeaterOn);
  } else {
    psCancel(PsLoad::Heater);
    writeHeater(false);
  }
  g_state.heaterOn = on;
  s_heaterSwitchMs = millis();
  s_heaterEver = true;
  Serial.printf("[HEAT] %s (nguon: %s)\n", on ? "BAT" : "TAT", fanSourceName(source));
  return true;
}

void heaterForceOff(const char* reason) {
  if (!g_state.heaterOn) return;
  psCancel(PsLoad::Heater);
  writeHeater(false);
  g_state.heaterOn = false;
  s_heaterSwitchMs = millis();
  s_heaterEver = true;
  Serial.printf("[HEAT] TAT bat buoc: %s\n", reason);
}

bool pumpWrite(bool on) {
  // Bơm ở Node S: chỉ đặt trạng thái mong muốn (pump_remote gửi ngay + lặp lại).
  if (on && !g_state.soilLink) return false;   // Node S im lặng: lệnh không tới được
  pumpRemoteSet(on);
  return !(on && pumpRemoteConfirmFailed());
}

