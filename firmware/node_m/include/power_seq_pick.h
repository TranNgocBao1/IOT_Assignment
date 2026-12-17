// power_seq_pick.h — Hàm thuần chọn tải được BẬT (tách khỏi power_seq.cpp để test trên PC)
#pragma once
#include <stdint.h>
#include "config.h"

constexpr uint8_t kPsLoadCount = 3;   // quạt, mái, sưởi (khớp PsLoad::Count trong power_seq.h)

// Tải nào được bật lúc now, hoặc -1 nếu chưa được.
inline int psPick(bool bootDone, uint32_t now, uint32_t lastOnMs, bool haveLastOn, uint8_t pendingMask) {
  if (!bootDone || pendingMask == 0) return -1;
  if (haveLastOn && now - lastOnMs < ACT_STAGGER_MS) return -1;
  for (uint8_t i = 0; i < kPsLoadCount; i++) {
    if (pendingMask & (1u << i)) return i;
  }
  return -1;
}
