// role_guard_harness.cpp — Chạy logic chống nạp nhầm firmware (firmware/common/role_guard.h)
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <sstream>
#include <string>

#include "role_guard.h"

static bool parseMac(const std::string& hex, uint8_t out[6]) {
  if (hex.size() != 12) return false;
  for (int i = 0; i < 6; ++i) {
    char* end = nullptr;
    const std::string byte = hex.substr(i * 2, 2);
    const long v = std::strtol(byte.c_str(), &end, 16);
    if (*end != '\0') return false;
    out[i] = static_cast<uint8_t>(v);
  }
  return true;
}

int main() {
  std::string line;
  while (std::getline(std::cin, line)) {
    std::istringstream in(line);
    std::string cmd, a, b;
    in >> cmd >> a >> b;
    uint8_t ma[6] = {0}, mb[6] = {0};
    if (!parseMac(a, ma) || (!b.empty() && !parseMac(b, mb))) {
      std::printf("bad\n");
      continue;
    }
    if (cmd == "W") {
      std::printf("%d\n", wrongBoard(ma, mb) ? 1 : 0);
    } else if (cmd == "Z") {
      std::printf("%d\n", macIsZero(ma) ? 1 : 0);
    } else if (cmd == "E") {
      std::printf("%d\n", macEqual(ma, mb) ? 1 : 0);
    } else if (cmd == "S") {
      char buf[MAC_STR_LEN];
      std::printf("%s\n", macToStr(ma, buf));
    } else {
      std::printf("bad\n");
    }
  }
  return 0;
}
