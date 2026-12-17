// fan.h — Điều khiển relay quạt
#pragma once
#include "app_state.h"

void fanBegin();

// Yêu cầu bật/tắt quạt. Trả false nếu bị từ chối (đổi trạng thái quá nhanh).
bool fanSet(bool on, FanSource source);

bool fanIsOn();

// true nếu fanSet(on, ...) lúc này sẽ bị từ chối vì đổi quá nhanh (kiểm tra trước, không đổi gì).
bool fanSwitchLocked(bool on);
