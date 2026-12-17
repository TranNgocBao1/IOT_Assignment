// greenhouse_ctl.cpp — Bộ điều phối nhà kính
#include "greenhouse_ctl.h"

#include <Arduino.h>
#include <esp_timer.h>
#include <math.h>
#include "actuators.h"
#include "fan.h"
#include "gh_store.h"
#include "greenhouse_alarms.h"
#include "greenhouse_irrigation.h"
#include "greenhouse_rules.h"
#include "ota.h"
#include "pump_link.h"

static gh::ClimateParams s_climate;
static gh::IrrParams     s_irrParams;
static gh::IrrState      s_irr;
static uint8_t           s_alarms = 0;
static bool              s_fallback = false;
static uint32_t          s_lastMqttOkMs = 0;
static uint32_t          s_lastStepMs = 0, s_lastDecideMs = 0, s_lastAlarmMs = 0;
static gh::ManualCmd     s_pendingManual = gh::ManualCmd::None;
static bool              s_pendingResume = false;
static bool              s_pumpCommanded = false;   // bước tưới trước yêu cầu bơm
static uint8_t           s_pumpFailStreak = 0;      // số xung liên tiếp Node S không bơm được
static uint32_t          s_pumpLastFailMs = 0;

// In số giây khóa đổi vào thông báo 409 (lấy từ config.h, không viết cứng).
#define GH_STR(x)  #x
#define GH_XSTR(x) GH_STR(x)
#define GH_LOCK_MSG(dev) dev " doi qua nhanh (< " GH_XSTR(FAN_MIN_SWITCH_S) " s)"

static uint64_t nowMs64() { return static_cast<uint64_t>(esp_timer_get_time() / 1000); }

static bool soilValid() { return g_state.soilLink && !isnan(g_state.soilPct); }
static bool isPumpingPhase() {
  return s_irr.phase == gh::Phase::Pumping || s_irr.phase == gh::Phase::Manual;
}
static bool otaActive() { return otaBusy(); }

// --------------------------------------------------------------- tưới -------
static void runIrrigation(uint64_t now) {
  // Bơm ở Node S (nguồn riêng): không còn hoãn bước theo boot hold / giãn cách tải của Node M.
  const gh::IrrInput in{now, soilValid(), soilValid() ? g_state.soilPct : 0.0f, g_state.soilLink,
                        otaActive(), s_climate.autoEnabled, s_pendingManual, s_pendingResume};
  s_pendingManual = gh::ManualCmd::None;   // lệnh một lần: dùng xong xóa ngay
  s_pendingResume = false;
  const gh::IrrStepResult r = gh::irrigationStep(s_irr, in, s_irrParams);
  s_irr = r.state;
  // Tự tưới (không phải lệnh tay) tạm ngừng khi Node S liên tiếp không bơm được (pumpBlocked).
  const uint32_t ms = millis();
  const bool blocked = r.pumpOn && s_irr.phase == gh::Phase::Pumping &&
                       pumpBlocked(s_pumpFailStreak, ms, s_pumpLastFailMs);
  const bool pumpOk = !blocked && pumpWrite(r.pumpOn);
  if (r.pumpOn && !pumpOk) {
    if (blocked) {
      Serial.println(F("[IRR] tam ngung tu tuoi (Node S nhieu lan khong bom duoc)"));
    } else {
      s_pumpFailStreak = s_pumpFailStreak < 255 ? static_cast<uint8_t>(s_pumpFailStreak + 1) : s_pumpFailStreak;
      s_pumpLastFailMs = ms;
      Serial.printf("[IRR] Node S khong bom duoc -> dung xung (lan %u lien tiep%s)\n", s_pumpFailStreak,
                    s_pumpFailStreak >= PUMP_FAIL_STREAK_MAX ? ", tam ngung tu tuoi 10 phut" : "");
    }
    pumpWrite(false);
    const gh::IrrInput off{now, soilValid(), soilValid() ? g_state.soilPct : 0.0f, g_state.soilLink,
                           otaActive(), s_climate.autoEnabled, gh::ManualCmd::Off, false};
    s_irr = gh::irrigationStep(s_irr, off, s_irrParams).state;
    if (s_pumpCommanded) ghStoreSavePumpUsed(gh::irrPumpUsedMs(s_irr, now));   // xung bị dừng vẫn ghi
    s_pumpCommanded = false;
    return;
  }
  if (r.pumpOn && g_state.pumpOn) s_pumpFailStreak = 0;   // Node S đã bơm thật
  if (r.events & gh::EV_FAULT) Serial.println(F("[IRR] FAULT: bom du xung ma dat khong tang (be can?)"));
  if (s_pumpCommanded && !r.pumpOn) ghStoreSavePumpUsed(gh::irrPumpUsedMs(s_irr, now));
  s_pumpCommanded = r.pumpOn && pumpOk;
}

// ------------------------------------------------------------ khí hậu -------
static void runFallbackClimate() {
  const gh::Actuators cur{g_state.roofOpen, g_state.fanOn, g_state.heaterOn};
  const bool v = g_state.sensorValid;
  const gh::Actuators want = gh::decideClimate(v, g_state.temperature, v, g_state.humidity, cur, s_climate);
  // Khóa đổi (FAN_MIN_SWITCH_MS) mỗi thiết bị có thể từ chối; lần quyết định sau (5 s) sẽ thử lại.
  if (want.roof != cur.roof) roofSet(want.roof, FanSource::LOCAL_FALLBACK);
  if (want.fan != cur.fan) fanSet(want.fan, FanSource::LOCAL_FALLBACK);
  if (want.heater != cur.heater) heaterSet(want.heater, FanSource::LOCAL_FALLBACK);
}

static void updateControlSource(uint32_t ms) {
  if (g_state.mqttConnected) s_lastMqttOkMs = ms;
  const bool fallback = ms - s_lastMqttOkMs > MQTT_FALLBACK_MS;
  if (fallback != s_fallback) {
    s_fallback = fallback;
    Serial.println(fallback ? F("[GH] mat CoreIOT > 60 s: tu dieu khien tai cho")
                            : F("[GH] co CoreIOT lai: tra quyen cho RuleChain"));
  }
}

void ghBegin() {
  uint32_t pumpUsedMs = 0;
  ghStoreLoad(s_climate, s_irrParams, pumpUsedMs);
  if (pumpUsedMs > 0) {
    // Không có RTC: coi như vừa bơm trong giờ hiện tại (bảo thủ, không vượt ngân sách).
    s_irr = gh::irrRecord(s_irr, nowMs64(), min(pumpUsedMs, s_irrParams.budgetMs));
    Serial.printf("[NVS] da bom %lu ms trong 24 h truoc khi khoi dong lai\n", (unsigned long)pumpUsedMs);
  }
  s_lastMqttOkMs = millis();   // mốc fallback tính từ lúc khởi động
}

void ghLoop() {
  const uint32_t ms = millis();
  const uint64_t now = nowMs64();
  updateControlSource(ms);

  if (ms - s_lastStepMs >= GH_IRR_STEP_MS) {
    s_lastStepMs = ms;
    runIrrigation(now);
  }
  if (s_fallback && ms - s_lastDecideMs >= GH_DECIDE_INTERVAL_MS) {
    s_lastDecideMs = ms;
    runFallbackClimate();
  }
  if (ms - s_lastAlarmMs >= GH_ALARM_INTERVAL_MS) {
    s_lastAlarmMs = ms;
    if (!g_state.sensorValid) heaterForceOff("DHT20 loi");
    else if (g_state.temperature >= s_climate.tempHot) heaterForceOff("nhiet do >= temp_hot");
    const bool v = g_state.sensorValid;
    s_alarms = gh::evaluateAlarms(v, g_state.temperature, v, g_state.humidity, soilValid(), g_state.soilPct,
                                  g_state.soilLink, s_irr.phase == gh::Phase::Fault, s_alarms);
  }
}

// -------------------------------------------------------------- lệnh tay ----
static int8_t toFlag(JsonVariantConst v) {
  if (v.is<bool>()) return v.as<bool>() ? 1 : 0;
  if (v.is<int>()) {
    const int i = v.as<int>();
    return (i == 0 || i == 1) ? static_cast<int8_t>(i) : -2;
  }
  if (v.is<const char*>()) {
    const char* s = v.as<const char*>();
    if (!strcasecmp(s, "true") || !strcmp(s, "1") || !strcasecmp(s, "on")) return 1;
    if (!strcasecmp(s, "false") || !strcmp(s, "0") || !strcasecmp(s, "off")) return 0;
  }
  return -2;   // sai kiểu
}

bool ghParseClimateParams(JsonVariantConst params, ClimateCmd& cmd, const char** error) {
  if (!params.is<JsonObjectConst>()) {
    *error = "params phai la object, vd {\"fan\": true}";
    return false;
  }
  int8_t* slots[] = {&cmd.fan, &cmd.roof, &cmd.heater, &cmd.pump};
  const char* keys[] = {"fan", "roof", "heater", "pump"};
  for (int i = 0; i < 4; ++i) {
    JsonVariantConst v = params[keys[i]];
    if (v.isNull()) continue;
    const int8_t f = toFlag(v);
    if (f < 0) {
      *error = "fan/roof/heater/pump phai la true/false";
      return false;
    }
    *slots[i] = f;
  }
  if (!cmd.any()) {
    *error = "can it nhat 1 trong fan, roof, heater, pump";
    return false;
  }
  return true;
}

int ghCommand(const ClimateCmd& cmd, FanSource source, const char** error) {
  const uint64_t now = nowMs64();
  // 1) Kiểm tra hết (không đổi gì nếu một phần bị từ chối)
  if (cmd.heater == 1 && !g_state.sensorValid) { *error = "DHT20 loi: khong bat suoi"; return 409; }
  if (cmd.fan >= 0 && fanSwitchLocked(cmd.fan == 1)) { *error = GH_LOCK_MSG("fan"); return 409; }
  if (cmd.roof >= 0 && roofLocked(cmd.roof == 1)) { *error = GH_LOCK_MSG("roof"); return 409; }
  if (cmd.heater >= 0 && heaterLocked(cmd.heater == 1)) { *error = GH_LOCK_MSG("heater"); return 409; }
  const bool startPump = cmd.pump == 1 && !isPumpingPhase();
  if (startPump) {
    if (s_irr.phase == gh::Phase::Fault) { *error = "tuoi dang FAULT: bam Cho tuoi lai"; return 409; }
    if (otaActive()) { *error = "dang OTA: khong bom"; return 409; }
    if (!g_state.soilLink) { *error = "mat lien lac Node S: khong bom"; return 409; }
    if (gh::irrBudgetLeftMs(s_irr, now, s_irrParams) < s_irrParams.minPulseMs) {
      *error = "het ngan sach bom 24 h";
      return 409;
    }
  }
  // 2) Áp lệnh (chỉ chạy khi bước 1 đã qua)
  if (cmd.fan >= 0) fanSet(cmd.fan == 1, source);
  if (cmd.roof >= 0) roofSet(cmd.roof == 1, source);
  if (cmd.heater >= 0) heaterSet(cmd.heater == 1, source);
  if (startPump || cmd.pump == 0) {
    s_pendingManual = startPump ? gh::ManualCmd::On : gh::ManualCmd::Off;
    runIrrigation(now);   // gửi lệnh bơm sang Node S ngay; pump_state đổi khi Node S báo lại
  }
  return 200;
}

int ghResume(const char** error) {
  if (s_irr.phase != gh::Phase::Fault) { *error = "khong o FAULT"; return 409; }
  if (otaActive()) { *error = "dang OTA"; return 409; }
  s_pendingResume = true;
  runIrrigation(nowMs64());
  Serial.println(F("[IRR] cho tuoi lai"));
  return 200;
}

void ghOnOtaStart() { pumpWrite(false); }   // bước tưới sau cũng thấy otaActive() và chuyển pha

// -------------------------------------------------------------- ngưỡng ------
static bool readNumber(JsonObjectConst obj, const char* key, float& out, bool& bad) {
  JsonVariantConst v = obj[key];
  if (v.isNull()) return false;
  float f = NAN;
  if (v.is<bool>()) {
    bad = true;
    return false;
  }
  if (v.is<float>() || v.is<int>()) {
    f = v.as<float>();
  } else if (v.is<const char*>()) {
    char* end = nullptr;
    const char* s = v.as<const char*>();
    f = strtof(s, &end);
    if (!end || end == s || *end != '\0') f = NAN;
  }
  if (!isfinite(f)) {
    bad = true;
    return false;
  }
  out = f;
  return true;
}

static bool readBool(JsonObjectConst obj, const char* key, bool& out, bool& bad) {
  JsonVariantConst v = obj[key];
  if (v.isNull()) return false;
  const int8_t f = toFlag(v);
  if (f < 0) {
    bad = true;
    return false;
  }
  out = f == 1;
  return true;
}

// So từng trường (không memcmp: struct có byte đệm).
static bool sameClimate(const gh::ClimateParams& a, const gh::ClimateParams& b) {
  return a.tempCold == b.tempCold && a.tempWarm == b.tempWarm && a.tempHot == b.tempHot &&
         a.humHigh == b.humHigh && a.humLow == b.humLow && a.hystTemp == b.hystTemp &&
         a.hystHum == b.hystHum && a.autoEnabled == b.autoEnabled;
}

static bool sameIrr(const gh::IrrParams& a, const gh::IrrParams& b) {
  return a.soilDry == b.soilDry && a.soilTarget == b.soilTarget && a.pulseMs == b.pulseMs &&
         a.soakMs == b.soakMs && a.maxPulses == b.maxPulses && a.budgetMs == b.budgetMs;
}

static bool applyClimateAttrs(JsonObjectConst a) {
  gh::ClimateParams c = s_climate;
  bool bad = false, any = false;
  any |= readNumber(a, "temp_cold", c.tempCold, bad);
  any |= readNumber(a, "temp_warm", c.tempWarm, bad);
  any |= readNumber(a, "temp_hot", c.tempHot, bad);
  any |= readNumber(a, "hum_high", c.humHigh, bad);
  any |= readNumber(a, "hum_low", c.humLow, bad);
  any |= readNumber(a, "hyst_temp", c.hystTemp, bad);
  any |= readNumber(a, "hyst_hum", c.hystHum, bad);
  any |= readBool(a, "auto_enabled", c.autoEnabled, bad);
  if (!any && !bad) return false;
  if (bad || !gh::climateParamsValid(c)) {
    Serial.println(F("[GH] bo qua nguong khi hau sai, giu bo cu"));
    return false;
  }
  if (sameClimate(c, s_climate)) return false;
  s_climate = c;
  return true;
}

static bool applyIrrigationAttrs(JsonObjectConst a) {
  gh::IrrParams p = s_irrParams;
  bool bad = false, any = false;
  float pulseS = p.pulseMs / 1000.0f, soakS = p.soakMs / 1000.0f, budgetS = p.budgetMs / 1000.0f;
  float maxPulses = p.maxPulses;
  any |= readNumber(a, "soil_dry", p.soilDry, bad);
  any |= readNumber(a, "soil_target", p.soilTarget, bad);
  any |= readNumber(a, "pump_pulse_s", pulseS, bad);
  any |= readNumber(a, "pump_soak_s", soakS, bad);
  any |= readNumber(a, "pump_budget_s", budgetS, bad);
  any |= readNumber(a, "pump_max_pulses", maxPulses, bad);
  if (!any && !bad) return false;
  const bool intPulses = maxPulses == floorf(maxPulses) && maxPulses >= 0 && maxPulses <= 255;
  if (bad || !intPulses || pulseS <= 0 || soakS <= 0 || budgetS <= 0) {
    Serial.println(F("[GH] bo qua nguong tuoi sai, giu bo cu"));
    return false;
  }
  p.pulseMs = lroundf(pulseS * 1000.0f);
  p.soakMs = lroundf(soakS * 1000.0f);
  p.budgetMs = lroundf(budgetS * 1000.0f);
  p.maxPulses = static_cast<uint8_t>(maxPulses);
  if (!gh::irrParamsValid(p)) {
    Serial.println(F("[GH] bo qua nguong tuoi sai, giu bo cu"));
    return false;
  }
  if (sameIrr(p, s_irrParams)) return false;
  s_irrParams = p;
  return true;
}

void ghApplyAttributes(JsonObjectConst shared) {
  const bool climate = applyClimateAttrs(shared);
  const bool irr = applyIrrigationAttrs(shared);
  if (climate || irr) {
    ghStoreSaveParams(s_climate, s_irrParams);
    Serial.printf("[GH] nguong moi: lanh<%.1f am>%.1f nong>%.1f am khi %.0f..%.0f dat %.0f..%.0f auto=%d\n",
                  s_climate.tempCold, s_climate.tempWarm, s_climate.tempHot, s_climate.humLow,
                  s_climate.humHigh, s_irrParams.soilDry, s_irrParams.soilTarget, s_climate.autoEnabled);
  }
}

// ---------------------------------------------------------------- JSON ------
static float round1(float x) { return roundf(x * 10.0f) / 10.0f; }

const char* ghIrrigationState() { return gh::phaseName(s_irr.phase); }

// Bản sao trạng thái cho đèn báo và LCD (không cho module khác sửa biến static).
GhStatus ghGetStatus() {
  GhStatus st;
  st.alarms          = s_alarms;
  st.irrigationFault = s_irr.phase == gh::Phase::Fault;
  st.fallback        = s_fallback;
  st.autoEnabled     = s_climate.autoEnabled;
  switch (s_irr.phase) {
    case gh::Phase::Pumping:
    case gh::Phase::Manual:  st.irrigation = GhIrrigation::Pumping; break;
    case gh::Phase::Soaking: st.irrigation = GhIrrigation::Soaking; break;
    case gh::Phase::Resting: st.irrigation = GhIrrigation::Resting; break;
    case gh::Phase::Fault:   st.irrigation = GhIrrigation::Fault;   break;
    case gh::Phase::Idle:
    default:                 st.irrigation = GhIrrigation::Idle;    break;
  }
  return st;
}

void ghFillStates(JsonDocument& doc) {
  doc["fan_state"] = g_state.fanOn;
  doc["roof_state"] = g_state.roofOpen;
  doc["heater_state"] = g_state.heaterOn;
  doc["pump_state"] = g_state.pumpOn;
}

void ghFillTelemetry(JsonDocument& doc) {
  ghFillStates(doc);
  if (soilValid()) doc["soil_moisture"] = round1(g_state.soilPct);   // mất Node S: bỏ key
  doc["soil_link"] = g_state.soilLink;
  doc["irrigation_fault"] = s_irr.phase == gh::Phase::Fault;
  doc["irrigation_state"] = ghIrrigationState();
  doc["pump_used_24h_s"] = round1(gh::irrPumpUsedMs(s_irr, nowMs64()) / 1000.0f);
  doc["control_source"] = s_fallback ? "local_fallback" : "cloud";
}

static const char* zoneName(gh::Zone z) {
  switch (z) {
    case gh::Zone::Cold: return "cold";
    case gh::Zone::Hot: return "hot";
    case gh::Zone::Dry: return "dry";
    case gh::Zone::Humid: return "humid";
    case gh::Zone::Warm: return "warm";
    case gh::Zone::Normal: return "normal";
    case gh::Zone::NoTemp: default: return "no_temp";
  }
}

uint8_t ghClimateZone() {
  const gh::Actuators cur{g_state.roofOpen, g_state.fanOn, g_state.heaterOn};
  const bool v = g_state.sensorValid;
  return static_cast<uint8_t>(gh::climateZone(v, g_state.temperature, v, g_state.humidity, cur, s_climate));
}

void ghFillApiData(JsonDocument& doc) {
  ghFillTelemetry(doc);
  if (!soilValid()) doc["soil_moisture"] = nullptr;
  JsonArray alarms = doc["alarms"].to<JsonArray>();
  for (uint8_t i = 0; i < gh::ALARM_COUNT; ++i) {
    if (s_alarms & (1u << i)) alarms.add(gh::alarmName(i));
  }
  doc["climate_zone"] = zoneName(static_cast<gh::Zone>(ghClimateZone()));
  JsonObject th = doc["thresholds"].to<JsonObject>();
  th["temp_cold"] = s_climate.tempCold;
  th["temp_warm"] = s_climate.tempWarm;
  th["temp_hot"] = s_climate.tempHot;
  th["hum_high"] = s_climate.humHigh;
  th["hum_low"] = s_climate.humLow;
  th["hyst_temp"] = s_climate.hystTemp;
  th["hyst_hum"] = s_climate.hystHum;
  th["soil_dry"] = s_irrParams.soilDry;
  th["soil_target"] = s_irrParams.soilTarget;
  th["pump_pulse_s"] = s_irrParams.pulseMs / 1000.0f;
  th["pump_soak_s"] = s_irrParams.soakMs / 1000.0f;
  th["pump_max_pulses"] = s_irrParams.maxPulses;
  th["pump_budget_s"] = s_irrParams.budgetMs / 1000.0f;
  th["auto_enabled"] = s_climate.autoEnabled;
}
