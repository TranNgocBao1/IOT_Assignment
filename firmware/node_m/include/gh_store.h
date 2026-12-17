// gh_store.h — Lưu ngưỡng nhà kính và thời gian bơm vào NVS (Preferences)
#pragma once
#include "config.h"

#include "greenhouse_irrigation.h"
#include "greenhouse_rules.h"

void ghStoreLoad(gh::ClimateParams& climate, gh::IrrParams& irr, uint32_t& pumpUsedMs);
void ghStoreSaveParams(const gh::ClimateParams& climate, const gh::IrrParams& irr);
void ghStoreSavePumpUsed(uint32_t pumpUsedMs);
