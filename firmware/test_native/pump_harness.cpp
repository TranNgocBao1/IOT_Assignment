// pump_harness.cpp — Chạy logic liên kết bơm (firmware/common/pump_link.h) trên PC (gateway/tests/test_pump_link.py).
#include <cstdint>
#include <cstdio>
#include <iostream>
#include <sstream>
#include <string>

#include "espnow_packet.h"
#include "pump_link.h"

static void printConstants() {
  std::printf("%lu %lu %lu %u %lu %lu %u %u %u %u %u %lu %lu\n", static_cast<unsigned long>(PUMP_CMD_REPEAT_MS),
              static_cast<unsigned long>(PUMP_CMD_TIMEOUT_MS), static_cast<unsigned long>(PUMP_PULSE_HARD_MAX_MS),
              static_cast<unsigned>(PUMP_OFF_REPEATS), static_cast<unsigned long>(PUMP_CONFIRM_MS),
              static_cast<unsigned long>(PUMP_SOFTSTART_MS), static_cast<unsigned>(sizeof(SoilPacket)),
              static_cast<unsigned>(sizeof(PumpCmdPacket)), static_cast<unsigned>(ESPNOW_SOIL_PKT_VERSION),
              static_cast<unsigned>(ESPNOW_PUMP_CMD_VERSION), static_cast<unsigned>(PUMP_FAIL_STREAK_MAX),
              static_cast<unsigned long>(PUMP_FAIL_BACKOFF_MS), static_cast<unsigned long>(PUMP_REPORT_RETRY_MS));
}

static void printRun(const PumpRun& s) {
  std::printf("%d %lu\n", s.on ? 1 : 0, static_cast<unsigned long>(s.seq));
}

int main() {
  PumpRun run = kPumpRunIdle;
  std::string line;
  while (std::getline(std::cin, line)) {
    std::istringstream in(line);
    char op = 0;
    in >> op;
    unsigned long a = 0, b = 0, c = 0, d = 0;
    switch (op) {
      case 'K': printConstants(); break;
      case 'R': run = kPumpRunIdle; std::printf("ok\n"); break;
      case 'A':
        in >> a >> b >> c >> d;
        run = pumpApplyCmd(run, a != 0, static_cast<uint32_t>(b), static_cast<uint32_t>(c), static_cast<uint32_t>(d));
        printRun(run);
        break;
      case 'T':
        in >> a;
        run = pumpTick(run, static_cast<uint32_t>(a));
        printRun(run);
        break;
      case 'U':
        in >> a >> b >> c;
        std::printf("%lu\n", static_cast<unsigned long>(pumpRampDuty(static_cast<uint32_t>(a),
                                                                     static_cast<uint32_t>(b),
                                                                     static_cast<uint32_t>(c))));
        break;
      case 'D':
        in >> a >> b >> c >> d;
        std::printf("%d\n", pumpCmdDue(a != 0, static_cast<uint8_t>(b), static_cast<uint32_t>(c),
                                       static_cast<uint32_t>(d)) ? 1 : 0);
        break;
      case 'F':
        in >> a >> b >> c >> d;
        std::printf("%d\n", pumpConfirmFailed(a != 0, b != 0, static_cast<uint32_t>(c),
                                              static_cast<uint32_t>(d)) ? 1 : 0);
        break;
      case 'B':
        in >> a >> b >> c;
        std::printf("%d\n", pumpBlocked(static_cast<uint8_t>(a), static_cast<uint32_t>(b),
                                        static_cast<uint32_t>(c)) ? 1 : 0);
        break;
      default: std::printf("?\n"); break;
    }
  }
  return 0;
}
