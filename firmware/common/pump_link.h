#pragma once
// pump_link.h — Logic thuần của liên kết bơm Node M -> Node S qua ESP-NOW (dùng chung)
#include <stdint.h>

constexpr uint32_t PUMP_CMD_REPEAT_MS     = 1000;  // Node M lặp lệnh BẬT mỗi 1 s
constexpr uint32_t PUMP_CMD_TIMEOUT_MS    = 3000;  // Node S: 3 s không có lệnh -> TẮT
constexpr uint32_t PUMP_PULSE_HARD_MAX_MS = 9000;  // > xung tối đa 8 s (irrParamsValid)
constexpr uint8_t  PUMP_OFF_REPEATS       = 3;     // gói TẮT gửi thêm 3 lần
constexpr uint32_t PUMP_CONFIRM_MS        = 3000;  // Node M chờ Node S xác nhận BẬT
constexpr uint32_t PUMP_SOFTSTART_MS      = 800;   // Node S tăng duty dần (chống sụt nguồn)
constexpr uint32_t PUMP_REPORT_RETRY_MS   = 200;   // Node S: gói báo bơm đổi chưa gửi được -> thử lại
constexpr uint8_t  PUMP_FAIL_STREAK_MAX   = 3;     // Node M: 3 xung liên tiếp Node S không xác nhận
constexpr uint32_t PUMP_FAIL_BACKOFF_MS   = 600000; // -> ngừng tự tưới 10 phút (không thử mãi mỗi 2 phút)

static_assert(2 * PUMP_CMD_REPEAT_MS < PUMP_CMD_TIMEOUT_MS, "phai chiu duoc mat 2 goi lap lien tiep");
static_assert(PUMP_CONFIRM_MS >= PUMP_CMD_REPEAT_MS, "cho xac nhan it nhat 1 chu ky lap");
static_assert(PUMP_SOFTSTART_MS < 2000, "lenh -> bom chay phai <= 2 s");

// --------------------------------------------------------------- Node S ----
struct PumpRun {
  bool     on;          // bơm đang chạy
  bool     haveSeq;     // đã nhận lệnh nào chưa
  uint32_t seq;         // seq lệnh cuối đã áp (báo lại trong SoilPacket.cmd_seq)
  uint32_t startMs;     // lúc bắt đầu xung hiện tại
  uint32_t lastCmdMs;   // lúc nhận lệnh cuối
  uint32_t maxMs;       // thời gian tối đa của xung (đã kẹp)
};

constexpr PumpRun kPumpRunIdle = {false, false, 0, 0, 0, 0};

inline uint32_t pumpClampMaxMs(uint32_t maxMs) {
  return (maxMs == 0 || maxMs > PUMP_PULSE_HARD_MAX_MS) ? PUMP_PULSE_HARD_MAX_MS : maxMs;
}

// Xung còn được chạy không (chưa hết hạn lệnh, chưa quá max_ms).
inline bool pumpRunAlive(const PumpRun& s, uint32_t now) {
  return s.on && now - s.lastCmdMs < PUMP_CMD_TIMEOUT_MS && now - s.startMs < s.maxMs;
}

// Nhận một lệnh. Trả trạng thái mới (không sửa trạng thái cũ).
inline PumpRun pumpApplyCmd(const PumpRun& s, bool on, uint32_t seq, uint32_t maxMs, uint32_t now) {
  if (!on) return PumpRun{false, true, seq, s.startMs, now, s.maxMs};
  const bool newPulse = !s.haveSeq || seq != s.seq;
  if (newPulse) return PumpRun{true, true, seq, now, now, pumpClampMaxMs(maxMs)};
  // Lặp cùng seq: gia hạn nếu xung còn chạy; xung đã hết giờ / hết hạn thì giữ TẮT.
  const PumpRun refreshed{s.on, true, seq, s.startMs, now, s.maxMs};
  return pumpRunAlive(PumpRun{s.on, true, seq, s.startMs, s.lastCmdMs, s.maxMs}, now)
             ? refreshed
             : PumpRun{false, true, seq, s.startMs, now, s.maxMs};
}

// Gọi mỗi vòng loop(): tự TẮT khi hết hạn lệnh hoặc quá max_ms.
inline PumpRun pumpTick(const PumpRun& s, uint32_t now) {
  if (!s.on || pumpRunAlive(s, now)) return s;
  return PumpRun{false, s.haveSeq, s.seq, s.startMs, s.lastCmdMs, s.maxMs};
}

// Khởi động mềm: duty tăng tuyến tính 0 -> maxDuty trong softMs.
inline uint32_t pumpRampDuty(uint32_t elapsedMs, uint32_t softMs, uint32_t maxDuty) {
  if (softMs == 0 || elapsedMs >= softMs) return maxDuty;
  return maxDuty * elapsedMs / softMs;
}

inline bool pumpCmdDue(bool desiredOn, uint8_t offSent, uint32_t now, uint32_t lastSentMs) {
  if (now - lastSentMs < PUMP_CMD_REPEAT_MS) return false;
  return desiredOn || offSent < PUMP_OFF_REPEATS;
}

// Lệnh BẬT chưa được xác nhận quá PUMP_CONFIRM_MS. ackOk = Node S báo pump_on với đúng seq lệnh.
inline bool pumpConfirmFailed(bool desiredOn, bool ackOk, uint32_t now, uint32_t onSinceMs) {
  return desiredOn && !ackOk && now - onSinceMs >= PUMP_CONFIRM_MS;
}

// Tự tưới tạm ngừng: đã PUMP_FAIL_STREAK_MAX xung liên tiếp lỗi, lần lỗi cuối chưa quá backoff.
inline bool pumpBlocked(uint8_t failStreak, uint32_t now, uint32_t lastFailMs) {
  return failStreak >= PUMP_FAIL_STREAK_MAX && now - lastFailMs < PUMP_FAIL_BACKOFF_MS;
}
