// gh_store.cpp — NVS cho bản nhà kính.
#include "gh_store.h"

#include <Arduino.h>
#include <Preferences.h>

static const char* NS = "glasshome";
static const uint8_t STORE_VERSION = 1;

struct StoredParams {
  uint8_t version;
  gh::ClimateParams climate;
  gh::IrrParams irr;
};

void ghStoreLoad(gh::ClimateParams& climate, gh::IrrParams& irr, uint32_t& pumpUsedMs) {
  Preferences prefs;
  if (!prefs.begin(NS, true)) {   // chưa có namespace (lần đầu) -> giữ mặc định
    pumpUsedMs = 0;
    return;
  }
  StoredParams stored{};
  if (prefs.getBytesLength("params") == sizeof(stored) &&
      prefs.getBytes("params", &stored, sizeof(stored)) == sizeof(stored) &&
      stored.version == STORE_VERSION && gh::climateParamsValid(stored.climate) &&
      gh::irrParamsValid(stored.irr)) {
    climate = stored.climate;
    irr = stored.irr;
    Serial.println(F("[NVS] nap nguong nha kinh da luu"));
  }
  pumpUsedMs = prefs.getUInt("pump_ms", 0);
  prefs.end();
}

void ghStoreSaveParams(const gh::ClimateParams& climate, const gh::IrrParams& irr) {
  Preferences prefs;
  if (!prefs.begin(NS, false)) return;
  StoredParams stored{STORE_VERSION, climate, irr};
  prefs.putBytes("params", &stored, sizeof(stored));
  prefs.end();
}

void ghStoreSavePumpUsed(uint32_t pumpUsedMs) {
  Preferences prefs;
  if (!prefs.begin(NS, false)) return;
  prefs.putUInt("pump_ms", pumpUsedMs);
  prefs.end();
}
