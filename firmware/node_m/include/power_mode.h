#pragma once
// power_mode.h — Chọn công suất tối đa của motor quạt theo lý do khởi động (bơm ở Node S)
#include <stdint.h>
#include "config.h"

constexpr uint8_t motorDutyMax(bool brownoutBoot, uint8_t normal, uint8_t safe) {
  return brownoutBoot ? safe : normal;
}

static_assert(0 < FAN_SAFE_PWM_MAX && FAN_SAFE_PWM_MAX < FAN_PWM_MAX && FAN_PWM_MAX <= 255,
              "can 0 < FAN_SAFE_PWM_MAX < FAN_PWM_MAX <= 255");
