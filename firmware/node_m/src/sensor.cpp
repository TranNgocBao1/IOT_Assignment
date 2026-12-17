// sensor.cpp — Đọc DHT20 (nhiệt độ, độ ẩm) qua I2C, lọc trung bình trượt
#include <Wire.h>
#include "sensor.h"
#include "config.h"
#include "app_state.h"
#include <DHT20.h>   // robtillaart/DHT20 (xem platformio.ini)

// Bộ lọc trung bình trượt dùng bộ đệm vòng
template <int N>
class MovingAverage {
 public:
  // Thêm mẫu mới và trả về giá trị trung bình hiện tại.
  float add(float x) {
    // Bộ đệm đã đầy thì buf_[idx_] là mẫu cũ nhất: trừ nó khỏi tổng trước khi ghi đè.
    if (count_ < N) {
      count_++;
    } else {
      sum_ -= buf_[idx_];
    }
    sum_ += x;
    buf_[idx_] = x;
    idx_ = (idx_ + 1) % N;   // quay vòng
    return sum_ / count_;
  }
  void reset() { idx_ = 0; count_ = 0; sum_ = 0; }

 private:
  float buf_[N] = {0};
  int   idx_   = 0;
  int   count_ = 0;
  float sum_   = 0;
};

static MovingAverage<SENSOR_AVG_WINDOW> s_tempAvg;
static MovingAverage<SENSOR_AVG_WINDOW> s_humAvg;
static uint32_t s_lastReadMs = 0;
static uint8_t  s_failCount  = 0;
static DHT20    s_dht(&Wire);

void sensorScanI2C() {
  Serial.println(F("[SENSOR] Quet I2C..."));
  // DHT20 ở 0x38. Không thấy 0x38 => kiểm tra dây / cổng / nguồn.
  uint8_t found = 0;
  for (uint8_t addr = 1; addr <= 126; addr++) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) {   // 0 = thiết bị trả ACK
      Serial.printf("[SENSOR]   thay thiet bi 0x%02X%s\n", addr,
                    addr == 0x38 ? " (DHT20)" : "");
      found++;
    }
  }
  if (found == 0) Serial.println(F("[SENSOR]   khong thay thiet bi I2C nao"));
}

bool sensorBegin() {
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  sensorScanI2C();
  // begin() của thư viện chỉ kiểm tra cảm biến trả ACK ở 0x38.
  return s_dht.begin();
}

// Đọc thô một lần. Trả true nếu có số mới hợp lệ.
static bool readRaw(float& temp, float& hum) {
  // read() chặn khoảng 80 ms (chờ cảm biến đo xong); chấp nhận được với chu kỳ 2 s.
  if (s_dht.read() != DHT20_OK) return false;
  temp = s_dht.getTemperature();
  hum  = s_dht.getHumidity();
  // Số ngoài dải đo của DHT20 chắc chắn là đọc lỗi (nhiễu I2C, mất nguồn...).
  if (isnan(temp) || temp < TEMP_MIN_VALID || temp > TEMP_MAX_VALID) return false;
  if (isnan(hum)  || hum  < HUM_MIN_VALID  || hum  > HUM_MAX_VALID)  return false;
  return true;
}

void sensorLoop() {
  uint32_t now = millis();
  if (now - s_lastReadMs < SENSOR_INTERVAL_MS) return;  // chưa đến chu kỳ
  s_lastReadMs = now;

  float temp, hum;
  if (!readRaw(temp, hum)) {
    // Lỗi lẻ tẻ thì giữ số cũ; chỉ báo hỏng khi lỗi liên tiếp > 3 lần.
    if (s_failCount < 255) s_failCount++;
    if (s_failCount > 3 && g_state.sensorValid) {
      g_state.sensorValid = false;          // chỉ in 1 lần lúc chuyển sang lỗi
      s_tempAvg.reset();                    // số cũ không còn đúng, lọc lại từ đầu
      s_humAvg.reset();
      Serial.println(F("[SENSOR] LOI: doc DHT20 that bai lien tiep, danh dau cam bien hong"));
    }
    return;
  }
  s_failCount = 0;

  g_state.temperature = s_tempAvg.add(temp);
  g_state.humidity    = s_humAvg.add(hum);
  g_state.sensorValid = true;

  Serial.printf("[SENSOR] t=%.1f C  rh=%.1f %%\n",
                g_state.temperature, g_state.humidity);
}
