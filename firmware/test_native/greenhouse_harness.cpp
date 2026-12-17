// greenhouse_harness.cpp — Chương trình chạy trên PC để test chéo C++ với Python.
#include <cstdio>
#include <cstring>

#include "greenhouse_alarms.h"
#include "greenhouse_irrigation.h"
#include "greenhouse_rules.h"

static void runClimate() {
  int tv, hv, roof, fan, heater;
  float t, h;
  if (std::scanf("%d %f %d %f %d %d %d", &tv, &t, &hv, &h, &roof, &fan, &heater) != 7) return;
  const gh::Actuators cur{roof != 0, fan != 0, heater != 0};
  const gh::Actuators out = gh::decideClimate(tv != 0, t, hv != 0, h, cur, gh::ClimateParams{});
  std::printf("%d %d %d\n", out.roof ? 1 : 0, out.fan ? 1 : 0, out.heater ? 1 : 0);
}

static void runAlarms() {
  int tv, hv, sv, online, fault;
  unsigned active;
  float t, h, soil;
  if (std::scanf("%d %f %d %f %d %f %d %d %u", &tv, &t, &hv, &h, &sv, &soil, &online, &fault, &active) != 9) return;
  const uint8_t mask = gh::evaluateAlarms(tv != 0, t, hv != 0, h, sv != 0, soil, online != 0, fault != 0,
                                          static_cast<uint8_t>(active));
  std::printf("%u\n", static_cast<unsigned>(mask));
}

int main() {
  gh::IrrParams params;
  gh::IrrState state;
  char cmd[4];
  while (std::scanf("%3s", cmd) == 1) {
    if (std::strcmp(cmd, "C") == 0) {
      runClimate();
    } else if (std::strcmp(cmd, "A") == 0) {
      runAlarms();
    } else if (std::strcmp(cmd, "P") == 0) {
      unsigned pulse, soak, maxPulses, budget, watchdog, rest;
      if (std::scanf("%f %f %u %u %u %u %u %u %f", &params.soilDry, &params.soilTarget, &pulse, &soak,
                     &maxPulses, &budget, &watchdog, &rest, &params.minGain) != 9) return 1;
      params.pulseMs = pulse;
      params.soakMs = soak;
      params.maxPulses = static_cast<uint8_t>(maxPulses);
      params.budgetMs = budget;
      params.watchdogMs = watchdog;
      params.restMs = rest;
      state = gh::IrrState{};
      std::printf("ok\n");
    } else if (std::strcmp(cmd, "S") == 0) {
      unsigned long long now;
      int sv, online, ota, autoOn, manual, resume;
      float soil;
      if (std::scanf("%llu %d %f %d %d %d %d %d", &now, &sv, &soil, &online, &ota, &autoOn, &manual,
                     &resume) != 8) return 1;
      const gh::ManualCmd m = manual == 1 ? gh::ManualCmd::On
                              : manual == 2 ? gh::ManualCmd::Off : gh::ManualCmd::None;
      const gh::IrrInput in{static_cast<uint64_t>(now), sv != 0, soil, online != 0, ota != 0, autoOn != 0, m, resume != 0};
      const gh::IrrStepResult r = gh::irrigationStep(state, in, params);
      state = r.state;
      std::printf("%d %d %d %u %u %u\n", static_cast<int>(state.phase), state.pulses, r.pumpOn ? 1 : 0,
                  state.runMs, gh::irrPumpUsedMs(state, static_cast<uint64_t>(now)), static_cast<unsigned>(r.events));
    } else {
      return 1;
    }
    std::fflush(stdout);
  }
  return 0;
}
