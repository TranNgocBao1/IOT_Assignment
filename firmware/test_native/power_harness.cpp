// power_harness.cpp — Chạy hàm thuần của Node M trên PC (gateway/tests/test_fw_pure.py)
#include <cstdio>
#include <cstdint>
#include <iostream>
#include <sstream>
#include <string>

#include "power_seq_pick.h"
#include "switch_lock.h"
#include "zone_trigger.h"
#include "power_mode.h"

static void printConstants() {
  std::printf("%lu %lu %lu %lu %lu %lu\n",
              static_cast<unsigned long>(ACT_BOOT_HOLD_MS), static_cast<unsigned long>(ACT_STAGGER_MS),
              static_cast<unsigned long>(MOTOR_SOFTSTART_MS), static_cast<unsigned long>(FAN_MIN_SWITCH_MS),
              static_cast<unsigned long>(ACT_MIN_SWITCH_MS),
              static_cast<unsigned long>(TELEMETRY_ZONE_MIN_GAP_MS));
}

static void printDutyConstants() {
  std::printf("%d %d\n", FAN_PWM_MAX, FAN_SAFE_PWM_MAX);
}

int main() {
  std::string line;
  while (std::getline(std::cin, line)) {
    std::istringstream in(line);
    char op = 0;
    in >> op;
    unsigned long a = 0, b = 0, c = 0, d = 0, e = 0;
    switch (op) {
      case 'K':
        printConstants();
        break;
      case 'P':
        in >> a >> b >> c >> d >> e;
        std::printf("%d\n", psPick(a != 0, static_cast<uint32_t>(b), static_cast<uint32_t>(c), d != 0,
                                   static_cast<uint8_t>(e)));
        break;
      case 'L':
        in >> a >> b >> c >> d;
        std::printf("%d\n", switchLocked(a != 0, static_cast<uint32_t>(b), static_cast<uint32_t>(c),
                                         static_cast<uint32_t>(d)) ? 1 : 0);
        break;
      case 'Z':
        in >> a >> b >> c >> d >> e;
        std::printf("%d\n", zonePublishDue(static_cast<uint8_t>(a), static_cast<uint8_t>(b),
                                           static_cast<uint32_t>(c), static_cast<uint32_t>(d),
                                           static_cast<uint32_t>(e)) ? 1 : 0);
        break;
      case 'C':
        printDutyConstants();
        break;
      case 'M':
        in >> a >> b >> c;
        std::printf("%d\n", motorDutyMax(a != 0, static_cast<uint8_t>(b), static_cast<uint8_t>(c)));
        break;
      default:
        std::printf("?\n");
        break;
    }
  }
  return 0;
}
