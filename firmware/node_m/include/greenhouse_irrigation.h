// greenhouse_irrigation.h — Máy trạng thái tưới theo xung (C++ thuần)
#pragma once
#include <stdint.h>

namespace gh {

enum class Phase : uint8_t { Idle, Pumping, Soaking, Resting, Fault, Manual };

// Bit sự kiện (khớp tên sự kiện trong irrigation.py)
enum IrrEvent : uint16_t {
  EV_NONE = 0,
  EV_CYCLE_START = 1 << 0,
  EV_CYCLE_DONE = 1 << 1,
  EV_RESTING = 1 << 2,
  EV_FAULT = 1 << 3,
  EV_RESUME = 1 << 4,
  EV_BUDGET_EXHAUSTED = 1 << 5,
  EV_OTA_STOP = 1 << 6,
  EV_MANUAL_START = 1 << 7,
  EV_MANUAL_DONE = 1 << 8,
  EV_MANUAL_STOP = 1 << 9,
  EV_AUTO_STOP = 1 << 10,
};

constexpr uint64_t IRR_HOUR_MS = 3600000ULL;
constexpr uint8_t IRR_BUDGET_HOURS = 24;

struct IrrParams {
  float soilDry = 35.0f;
  float soilTarget = 60.0f;
  uint32_t pulseMs = 5000;
  uint32_t soakMs = 30000;
  uint8_t maxPulses = 6;
  uint32_t budgetMs = 120000;
  uint32_t watchdogMs = 8000;
  uint32_t restMs = 120000;
  float minGain = 3.0f;
  uint32_t minPulseMs = 1000;  // ngân sách còn ít hơn thế thì không bắt đầu xung
};

struct IrrBucket {
  uint32_t hour;
  uint32_t usedMs;
};

struct IrrState {
  Phase phase = Phase::Idle;
  uint8_t pulses = 0;
  float startSoil = 0.0f;
  uint64_t tPhaseMs = 0;
  uint32_t runMs = 0;
  IrrBucket buckets[IRR_BUDGET_HOURS] = {};
  uint8_t bucketCount = 0;
};

enum class ManualCmd : uint8_t { None, On, Off };

struct IrrInput {
  uint64_t nowMs;
  bool soilValid;
  float soil;
  bool soilOnline;
  bool otaActive;
  bool autoEnabled;
  ManualCmd manual;
  bool resume;
};

struct IrrStepResult {
  IrrState state;
  bool pumpOn;
  uint16_t events;
};

inline bool irrParamsValid(const IrrParams& p) {
  return p.soilDry > 0.0f && p.soilDry < p.soilTarget && p.soilTarget <= 100.0f &&
         p.pulseMs > 0 && p.pulseMs <= 8000 && p.soakMs > 0 &&
         p.maxPulses >= 1 && p.maxPulses <= 10 && p.budgetMs > 0;
}

// Tên pha như PHASES trong irrigation.py (dùng cho telemetry irrigation_state).
inline const char* phaseName(Phase ph) {
  switch (ph) {
    case Phase::Pumping: return "PUMPING";
    case Phase::Soaking: return "SOAKING";
    case Phase::Resting: return "RESTING";
    case Phase::Fault:   return "FAULT";
    case Phase::Manual:  return "MANUAL";
    case Phase::Idle: default: return "IDLE";
  }
}

inline bool irrBucketLive(uint32_t bucketHour, uint32_t hour) {
  return bucketHour <= hour && bucketHour + IRR_BUDGET_HOURS > hour;
}

inline uint32_t irrPumpUsedMs(const IrrState& s, uint64_t nowMs) {
  const uint32_t hour = static_cast<uint32_t>(nowMs / IRR_HOUR_MS);
  uint32_t total = 0;
  for (uint8_t i = 0; i < s.bucketCount; ++i) {
    if (irrBucketLive(s.buckets[i].hour, hour)) total += s.buckets[i].usedMs;
  }
  return total;
}

inline uint32_t irrBudgetLeftMs(const IrrState& s, uint64_t nowMs, const IrrParams& p) {
  const uint32_t used = irrPumpUsedMs(s, nowMs);
  return used >= p.budgetMs ? 0 : p.budgetMs - used;
}

inline IrrState irrRecord(IrrState s, uint64_t nowMs, uint32_t usedMs) {
  const uint32_t hour = static_cast<uint32_t>(nowMs / IRR_HOUR_MS);
  uint8_t kept = 0;
  for (uint8_t i = 0; i < s.bucketCount; ++i) {
    if (irrBucketLive(s.buckets[i].hour, hour)) s.buckets[kept++] = s.buckets[i];
  }
  s.bucketCount = kept;
  if (kept > 0 && s.buckets[kept - 1].hour == hour) {
    s.buckets[kept - 1].usedMs += usedMs;
  } else {
    if (s.bucketCount == IRR_BUDGET_HOURS) {  // đầy: bỏ ô cũ nhất
      for (uint8_t i = 1; i < IRR_BUDGET_HOURS; ++i) s.buckets[i - 1] = s.buckets[i];
      s.bucketCount--;
    }
    s.buckets[s.bucketCount++] = IrrBucket{hour, usedMs};
  }
  return s;
}

// --- chuyển pha --------------------------------------------------------------
inline IrrState irrStopPump(IrrState s, uint64_t nowMs, Phase next) {
  s = irrRecord(s, nowMs, static_cast<uint32_t>(nowMs - s.tPhaseMs));
  s.phase = next;
  s.tPhaseMs = nowMs;
  s.runMs = 0;
  return s;
}

inline IrrState irrStartPump(IrrState s, uint64_t nowMs, Phase phase, const IrrParams& p) {
  uint32_t run = p.pulseMs < p.watchdogMs ? p.pulseMs : p.watchdogMs;
  const uint32_t left = irrBudgetLeftMs(s, nowMs, p);
  if (left < run) run = left;
  s.phase = phase;
  s.tPhaseMs = nowMs;
  s.runMs = run;
  return s;
}

inline IrrState irrEnter(IrrState s, uint64_t nowMs, Phase phase, bool resetPulses) {
  s.phase = phase;
  s.tPhaseMs = nowMs;
  if (resetPulses) s.pulses = 0;
  return s;
}

inline IrrStepResult irrResult(const IrrState& s, uint16_t events) {
  const bool pump = s.phase == Phase::Pumping || s.phase == Phase::Manual;
  return IrrStepResult{s, pump, events};
}

inline IrrStepResult irrAutoStep(IrrState s, uint64_t now, float soil, const IrrParams& p, uint16_t ev) {
  const uint64_t elapsed = now - s.tPhaseMs;
  const bool canPump = irrBudgetLeftMs(s, now, p) >= p.minPulseMs;
  switch (s.phase) {
    case Phase::Idle:
      if (soil < p.soilDry && canPump) {
        s.pulses = 0;
        s.startSoil = soil;
        return irrResult(irrStartPump(s, now, Phase::Pumping, p), ev | EV_CYCLE_START);
      }
      return irrResult(s, ev);
    case Phase::Pumping:
      if (elapsed >= s.runMs) {
        const uint8_t pulses = s.pulses + 1;
        s = irrStopPump(s, now, Phase::Soaking);
        s.pulses = pulses;
      }
      return irrResult(s, ev);
    case Phase::Soaking:
      if (elapsed < p.soakMs) return irrResult(s, ev);
      if (soil >= p.soilTarget) return irrResult(irrEnter(s, now, Phase::Idle, true), ev | EV_CYCLE_DONE);
      if (s.pulses < p.maxPulses) {
        if (canPump) return irrResult(irrStartPump(s, now, Phase::Pumping, p), ev);
        return irrResult(irrEnter(s, now, Phase::Resting, false), ev | EV_BUDGET_EXHAUSTED);
      }
      if (soil - s.startSoil < p.minGain) return irrResult(irrEnter(s, now, Phase::Fault, false), ev | EV_FAULT);
      return irrResult(irrEnter(s, now, Phase::Resting, false), ev | EV_RESTING);
    case Phase::Resting:
      if (elapsed >= p.restMs) return irrResult(irrEnter(s, now, Phase::Idle, true), ev);
      return irrResult(s, ev);
    default:
      return irrResult(s, ev);
  }
}

// Một bước của máy trạng thái; thứ tự kiểm tra giống irrigation.step().
inline IrrStepResult irrigationStep(IrrState s, const IrrInput& in, const IrrParams& p) {
  const uint64_t now = in.nowMs;
  const bool pumping = s.phase == Phase::Pumping || s.phase == Phase::Manual;

  if (in.otaActive) {
    if (pumping) return irrResult(irrStopPump(s, now, Phase::Idle), EV_OTA_STOP);
    if (s.phase == Phase::Soaking) return irrResult(irrEnter(s, now, Phase::Idle, true), EV_NONE);
    return irrResult(s, EV_NONE);
  }
  if (in.manual == ManualCmd::Off && pumping) {
    s.pulses = 0;  // sang Resting để tick sau không tự bơm lại ngay
    return irrResult(irrStopPump(s, now, Phase::Resting), EV_MANUAL_STOP);
  }
  uint16_t ev = EV_NONE;
  if (in.resume && s.phase == Phase::Fault) {
    s = irrEnter(s, now, Phase::Idle, true);
    ev |= EV_RESUME;
  }
  if (s.phase == Phase::Fault) return irrResult(s, ev);

  if (s.phase == Phase::Manual) {
    if (now - s.tPhaseMs >= s.runMs) return irrResult(irrStopPump(s, now, Phase::Idle), ev | EV_MANUAL_DONE);
    return irrResult(s, ev);
  }
  if (in.manual == ManualCmd::On && s.phase != Phase::Pumping) {
    if (irrBudgetLeftMs(s, now, p) < p.minPulseMs) return irrResult(s, ev | EV_BUDGET_EXHAUSTED);
    s.pulses = 0;
    return irrResult(irrStartPump(s, now, Phase::Manual, p), ev | EV_MANUAL_START);
  }
  if (!in.soilOnline || !in.soilValid || !in.autoEnabled) {
    if (s.phase == Phase::Pumping) {
      s.pulses = 0;
      return irrResult(irrStopPump(s, now, Phase::Idle), ev | EV_AUTO_STOP);
    }
    if (s.phase == Phase::Soaking) return irrResult(irrEnter(s, now, Phase::Idle, true), ev);
    return irrResult(s, ev);
  }
  return irrAutoStep(s, now, in.soil, p, ev);
}

}  // namespace gh
