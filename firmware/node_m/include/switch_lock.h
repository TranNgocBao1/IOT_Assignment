// switch_lock.h — Khóa đổi trạng thái tối thiểu (anti short-cycle), hàm thuần
#pragma once
#include <stdint.h>

// true = còn trong khoảng khóa (lệnh ĐỔI trạng thái phải bị từ chối).
inline bool switchLocked(bool everSwitched, uint32_t now, uint32_t lastSwitchMs, uint32_t minMs) {
  return everSwitched && now - lastSwitchMs < minMs;
}
