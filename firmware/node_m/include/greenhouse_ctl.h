// greenhouse_ctl.h — Bộ điều phối nhà kính trên Node M
#pragma once
#include "config.h"

#include <ArduinoJson.h>
#include "app_state.h"

// Lệnh tay /api/climate hoặc RPC setClimate. -1 = không có key, 0 = tắt, 1 = bật.
struct ClimateCmd {
  int8_t fan = -1;
  int8_t roof = -1;
  int8_t heater = -1;
  int8_t pump = -1;
  bool any() const { return fan >= 0 || roof >= 0 || heater >= 0 || pump >= 0; }
};

// Danh sách 14 shared attribute nhà kính (ghép vào yêu cầu attributes/request).
#define GH_SHARED_KEYS "temp_cold,temp_warm,temp_hot,hum_high,hum_low,hyst_temp,hyst_hum," \
                       "soil_dry,soil_target,pump_pulse_s,pump_soak_s,pump_max_pulses,"   \
                       "pump_budget_s,auto_enabled"

void ghBegin();   // sau fanBegin()/actuatorsBegin(): nạp NVS
void ghLoop();    // gọi mỗi vòng loop(), không chặn

// RPC setClimate: params object {"fan"?, "roof"?, "heater"?, "pump"?} (bool, 0/1, "true"/"on"...).
bool ghParseClimateParams(JsonVariantConst params, ClimateCmd& cmd, const char** error);

// Áp lệnh tay nguyên tử: kiểm tra hết rồi mới đổi. Trả 200, hoặc 409 kèm *error.
int ghCommand(const ClimateCmd& cmd, FanSource source, const char** error);
// "Cho tưới lại": 200, hoặc 409 nếu không ở FAULT.
int ghResume(const char** error);

// Shared attributes (đẩy xuống hoặc trả lời request). Key lạ bỏ qua.
void ghApplyAttributes(JsonObjectConst shared);

void ghFillStates(JsonDocument& doc);       // fan_state, roof_state, heater_state, pump_state
void ghFillTelemetry(JsonDocument& doc);    // telemetry nhà kính (không gồm temperature/humidity)
void ghFillApiData(JsonDocument& doc);      // /api/data: thêm alarms, climate_zone, thresholds...
const char* ghIrrigationState();
// Vùng khí hậu hiện tại (gh::Zone ép về uint8_t) theo số đo + trạng thái thiết bị + ngưỡng.
uint8_t ghClimateZone();
void ghOnOtaStart();                        // dừng bơm ngay khi bắt đầu tải OTA

// Trạng thái rút gọn cho đèn báo (status_led) và LCD (gh_display). Chỉ đọc.
enum class GhIrrigation : uint8_t { Idle, Pumping, Soaking, Resting, Fault };
struct GhStatus {
  uint8_t      alarms = 0;              // bitmask gh::AlarmBit (0 = không cảnh báo)
  bool         irrigationFault = false; // tưới 6 xung mà đất không ẩm lên
  bool         fallback = false;        // mất CoreIOT > MQTT_FALLBACK_MS, Node M tự điều khiển
  bool         autoEnabled = true;      // shared attribute auto_enabled (false = chỉ điều khiển tay)
  GhIrrigation irrigation = GhIrrigation::Idle;
};
GhStatus ghGetStatus();
