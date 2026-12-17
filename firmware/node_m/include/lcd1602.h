// lcd1602.h — Driver tối giản cho LCD1602 I2C (mạch chuyển PCF8574) của kit AIoT
#pragma once
#include <stdint.h>

// Gọi SAU sensorBegin() (Wire.begin đã chạy). Quét addrPrimary rồi addrAlt.
bool lcdBegin(uint8_t addrPrimary, uint8_t addrAlt);
bool lcdReady();
uint8_t lcdAddress();   // 0 nếu không có LCD

// Ghi một dòng (row 0 hoặc 1), tự cắt / đệm khoảng trắng đủ 16 ký tự.
void lcdWriteLine(uint8_t row, const char* text);

// Khởi tạo lại controller và vẽ lại cả màn ở lần lcdWriteLine() kế tiếp.
void lcdRefresh();
