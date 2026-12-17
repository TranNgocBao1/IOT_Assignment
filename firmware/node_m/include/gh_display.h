// gh_display.h — Nội dung màn hình LCD1602 nhà kính
#pragma once
#include "config.h"

#include <stddef.h>
#include <stdint.h>
#include "greenhouse_ctl.h"

void ghDisplayBegin();   // gọi SAU sensorBegin(): tìm LCD trên bus I2C có sẵn
void ghDisplayLoop();    // mỗi LCD_UPDATE_MS vẽ lại (chỉ ô đổi), không chặn

// Hàm thuần (dễ kiểm thử): ghép 2 dòng, mỗi buffer >= 17 byte.
const char* ghIrrigationShort(GhIrrigation irr, bool autoEnabled);
void ghFormatLine1(char* out, size_t size, bool valid, float tempC, float humPct, bool fallback);
void ghFormatLine2(char* out, size_t size, bool soilLink, float soilPct, const char* irrShort);
