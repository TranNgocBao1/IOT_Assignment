// power_seq.cpp — Bộ điều phối bật tải tuần tự (không chồng dòng khởi động, chống BROWNOUT)
#include "power_seq.h"
#include <Arduino.h>
#include "config.h"
#include "ota.h"

static const char* const kLoadName[] = {"quat", "mai", "suoi"};
static const uint8_t     kLoadCount  = kPsLoadCount;

static PsApplyFn s_apply[kLoadCount] = {nullptr, nullptr, nullptr};
static uint8_t   s_pendingMask = 0;
static uint32_t  s_lastOnMs    = 0;
static bool      s_haveLastOn  = false;
static bool      s_bootDone    = false;   // chốt: millis() tràn sau 49 ngày không bị hoãn lại

static uint8_t bitOf(PsLoad load) { return static_cast<uint8_t>(1u << static_cast<uint8_t>(load)); }

static bool psBootHoldDone() {
  if (!s_bootDone && millis() >= ACT_BOOT_HOLD_MS) s_bootDone = true;
  return s_bootDone;
}

static bool psRecentLoadOn() { return s_haveLastOn && millis() - s_lastOnMs < ACT_STAGGER_MS; }

void psNoteLoadOn() {
  s_lastOnMs   = millis();
  s_haveLastOn = true;
}

bool psPending(PsLoad load) { return (s_pendingMask & bitOf(load)) != 0; }

void psCancel(PsLoad load) { s_pendingMask = static_cast<uint8_t>(s_pendingMask & ~bitOf(load)); }

// Bật một tải đang chờ nếu đến lượt. Trả true nếu đã bật.
static bool applyOne() {
  const int idx = psPick(psBootHoldDone(), millis(), s_lastOnMs, s_haveLastOn, s_pendingMask);
  if (idx < 0) return false;
  s_pendingMask = static_cast<uint8_t>(s_pendingMask & ~(1u << idx));
  PsApplyFn fn = s_apply[idx];
  if (fn) fn();
  psNoteLoadOn();
  return true;
}

void psRequestOn(PsLoad load, PsApplyFn apply) {
  const uint8_t idx = static_cast<uint8_t>(load);
  if (idx >= kLoadCount || !apply) return;
  s_apply[idx]  = apply;
  s_pendingMask = static_cast<uint8_t>(s_pendingMask | bitOf(load));
  applyOne();                                   // có thể bật ngay tải này (hoặc tải ưu tiên hơn)
  if (!psPending(load)) return;
  const uint32_t now = millis();
  uint32_t waitMs = 0;
  if (!psBootHoldDone()) waitMs = ACT_BOOT_HOLD_MS - now;
  else if (psRecentLoadOn()) waitMs = ACT_STAGGER_MS - (now - s_lastOnMs);
  Serial.printf("[PWR] hoan bat %s ~%lu ms (chong sut nguon)\n", kLoadName[idx], (unsigned long)waitMs);
}

void psLoop() {
  if (otaBusy()) return;
  applyOne();
}
