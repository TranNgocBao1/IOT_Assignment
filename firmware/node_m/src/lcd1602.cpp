// lcd1602.cpp — LCD1602 (HD44780) qua PCF8574, chế độ 4 bit
#include "lcd1602.h"
#include <Arduino.h>
#include <Wire.h>
#include <string.h>

static constexpr uint8_t LCD_COLS     = 16;
static constexpr uint8_t LCD_ROWS     = 2;
static constexpr uint8_t BIT_RS       = 0x01;
static constexpr uint8_t BIT_EN       = 0x04;
static constexpr uint8_t BIT_BACKLITE = 0x08;
static constexpr uint8_t ROW_OFFSET[LCD_ROWS] = {0x00, 0x40};

static constexpr uint32_t LCD_RETRY_MS = 5000;

static uint8_t  s_addr  = 0;
static bool     s_ready = false;          // đã tìm thấy LCD lúc khởi động
static bool     s_needInit = false;       // lỗi I2C: phải khởi tạo lại trước khi ghi
static uint32_t s_lastInitTryMs = 0;
static char     s_shown[LCD_ROWS][LCD_COLS];

static bool expanderWrite(uint8_t value) {
  Wire.beginTransmission(s_addr);
  Wire.write(value | BIT_BACKLITE);
  return Wire.endTransmission() == 0;
}

static bool writeNibble(uint8_t nibbleHigh, uint8_t mode) {
  const uint8_t v = (nibbleHigh & 0xF0) | mode;
  if (!expanderWrite(v | BIT_EN)) return false;
  delayMicroseconds(1);                   // EN cao >= 450 ns
  if (!expanderWrite(v & ~BIT_EN)) return false;
  delayMicroseconds(50);                  // lệnh thường cần ~37 us
  return true;
}

static bool sendByte(uint8_t value, uint8_t mode) {
  return writeNibble(value & 0xF0, mode) && writeNibble((uint8_t)(value << 4), mode);
}

static bool command(uint8_t cmd) { return sendByte(cmd, 0); }
static bool writeChar(char c)    { return sendByte((uint8_t)c, BIT_RS); }

static bool probe(uint8_t addr) {
  if (addr == 0) return false;
  Wire.beginTransmission(addr);
  return Wire.endTransmission() == 0;
}

static bool initController() {
  if (!expanderWrite(0)) return false;
  writeNibble(0x30, 0); delay(5);
  writeNibble(0x30, 0); delay(5);
  writeNibble(0x30, 0); delayMicroseconds(150);
  writeNibble(0x20, 0);                   // vào chế độ 4 bit
  bool ok = command(0x28) && command(0x0C) && command(0x01);
  delay(2);                               // lệnh xóa màn cần ~1.5 ms
  ok = ok && command(0x06);
  return ok;
}

// Thử addrPrimary, addrAlt, rồi quét dải PCF8574 (0x20–0x27) và PCF8574A (0x39–0x3F).
static uint8_t findLcd(uint8_t addrPrimary, uint8_t addrAlt) {
  if (probe(addrPrimary)) return addrPrimary;
  if (probe(addrAlt)) return addrAlt;
  for (uint8_t a = 0x20; a <= 0x27; ++a) if (probe(a)) return a;
  for (uint8_t a = 0x39; a <= 0x3F; ++a) if (probe(a)) return a;
  return 0;
}

bool lcdBegin(uint8_t addrPrimary, uint8_t addrAlt) {
  s_ready = false;
  s_addr  = findLcd(addrPrimary, addrAlt);
  if (s_addr == 0) {
    Serial.println(F("[LCD] khong thay LCD (0x20-0x27, 0x39-0x3F), chay tiep khong co man hinh"));
    return false;
  }
  delay(50);                              // > 40 ms sau khi cấp nguồn (chỉ lần đầu)
  s_lastInitTryMs = millis();
  if (!initController()) {
    Serial.printf("[LCD] khoi tao loi o 0x%02X\n", s_addr);
    s_addr = 0;
    return false;
  }
  memset(s_shown, ' ', sizeof(s_shown));  // sau lệnh xóa, màn toàn khoảng trắng
  s_ready = true;
  s_needInit = false;
  Serial.printf("[LCD] thay LCD1602 o dia chi 0x%02X\n", s_addr);
  return true;
}

bool lcdReady() { return s_ready; }
uint8_t lcdAddress() { return s_addr; }

// Khởi tạo lại controller; thành công thì đặt bộ đệm '\0' để lần ghi sau vẽ lại cả màn.
static bool reinit() {
  s_lastInitTryMs = millis();
  if (!initController()) {
    s_needInit = true;
    return false;
  }
  memset(s_shown, '\0', sizeof(s_shown));
  if (s_needInit) Serial.println(F("[LCD] da khoi tao lai sau loi I2C"));
  s_needInit = false;
  return true;
}

void lcdRefresh() {
  if (s_ready) reinit();
}

void lcdWriteLine(uint8_t row, const char* text) {
  if (!s_ready || row >= LCD_ROWS || text == nullptr) return;
  if (s_needInit) {
    if (millis() - s_lastInitTryMs < LCD_RETRY_MS || !reinit()) return;
  }
  char want[LCD_COLS];
  const size_t len = strnlen(text, LCD_COLS);
  memset(want, ' ', sizeof(want));
  memcpy(want, text, len);

  int8_t cursor = -1;                     // cột mà DDRAM đang trỏ tới (-1 = chưa biết)
  for (uint8_t col = 0; col < LCD_COLS; ++col) {
    if (want[col] == s_shown[row][col]) continue;
    if (cursor != (int8_t)col && !command(0x80 | (ROW_OFFSET[row] + col))) {
      s_needInit = true;                  // nibble có thể ghi dở: khung 4 bit lệch
      break;
    }
    if (!writeChar(want[col])) {
      s_needInit = true;
      break;
    }
    s_shown[row][col] = want[col];
    cursor = (int8_t)(col + 1);
  }
}
