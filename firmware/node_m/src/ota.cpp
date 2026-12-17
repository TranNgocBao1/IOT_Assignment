// ota.cpp — Client OTA ThingsBoard qua MQTT: tải chunk, kiểm SHA-256, đổi slot A/B
#include <Update.h>
#include <mbedtls/sha256.h>
#include "ota.h"
#include "config.h"
#include "coreiot.h"
#include "greenhouse_ctl.h"   // ghOnOtaStart(): dừng bơm trước khi ghi flash

#define OTA_RESTART_DELAY_MS 1000   // chờ cho MQTT kịp gửi fw_state=UPDATING rồi mới reboot

static OtaState s_state = OtaState::IDLE;

// Thông tin gói đang tải
static String   s_targetTitle, s_targetVersion, s_checksum, s_algo;
static uint32_t s_fwSize       = 0;
static uint32_t s_received     = 0;
static int      s_nextChunk    = 0;
static uint32_t s_requestId    = 1;
static uint32_t s_lastChunkMs  = 0;
static int      s_retry        = 0;
static mbedtls_sha256_context s_sha;
static bool     s_shaActive    = false;   // đã init s_sha chưa (để free đúng 1 lần)
static bool     s_reportedUpdated = false;
static bool     s_startPending = false;   // callback báo "có bản mới", otaLoop() bắt đầu tải
static String   s_badChecksum;            // gói đã sai checksum: không tải lại mỗi lần kết nối lại
static uint32_t s_restartAtMs  = 0;       // 0 = chưa hẹn khởi động lại

// Chunk do callback chép vào, otaLoop() xử lý (producer/consumer 1 phần tử).
static uint8_t  s_chunkBuf[OTA_CHUNK_SIZE];
static size_t   s_chunkLen   = 0;
static bool     s_chunkReady = false;

static void verifyAndApply();   // khai báo trước, định nghĩa ở dưới

static const char* stateName(OtaState s) {
  switch (s) {
    case OtaState::DOWNLOADING: return "DOWNLOADING";
    case OtaState::DOWNLOADED:  return "DOWNLOADED";
    case OtaState::VERIFIED:    return "VERIFIED";
    case OtaState::UPDATING:    return "UPDATING";
    case OtaState::UPDATED:     return "UPDATED";
    case OtaState::FAILED:      return "FAILED";
    default:                    return "IDLE";
  }
}

// Đổi trạng thái và báo lên CoreIOT (telemetry fw_state)
static void setState(OtaState s, const char* error = nullptr) {
  s_state = s;
  Serial.printf("[OTA] fw_state = %s\n", stateName(s));
  if (s == OtaState::IDLE) return;
  coreiotSendTelemetryString("fw_state", stateName(s));
  if (error) coreiotSendTelemetryString("fw_error", error);
}

static void requestChunk(int index) {
  char topic[64];
  snprintf(topic, sizeof(topic), "v2/fw/request/%lu/chunk/%d", (unsigned long)s_requestId, index);
  char size[8];
  snprintf(size, sizeof(size), "%d", OTA_CHUNK_SIZE);   // server trả tối đa chừng này byte
  coreiotPublish(topic, size);
  s_lastChunkMs = millis();
}

static void fail(const char* why) {
  Serial.printf("[OTA] LOI: %s\n", why);
  Update.abort();               // bỏ slot đang ghi dở; otadata không đổi => bản cũ vẫn boot
  if (s_shaActive) { mbedtls_sha256_free(&s_sha); s_shaActive = false; }
  s_chunkReady = false;
  setState(OtaState::FAILED, why);
}

// Chuyển 32 byte hash thành chuỗi hex 64 ký tự thường để so với fw_checksum
static String toHex(const uint8_t* b, size_t n) {
  static const char* hx = "0123456789abcdef";
  String s; s.reserve(n * 2);
  for (size_t i = 0; i < n; i++) { s += hx[b[i] >> 4]; s += hx[b[i] & 0xF]; }
  return s;
}

static bool busy() {
  return s_state == OtaState::DOWNLOADING || s_state == OtaState::DOWNLOADED ||
         s_state == OtaState::VERIFIED    || s_state == OtaState::UPDATING;
}

void otaBegin() {
  Serial.printf("[OTA] dang chay %s %s\n", FW_TITLE, FW_VERSION);
}

void otaOnConnected() {
  // Báo phiên bản đang chạy để CoreIOT hiển thị đúng (gửi chung 1 gói).
  char buf[128];
  snprintf(buf, sizeof(buf), "{\"current_fw_title\":\"%s\",\"current_fw_version\":\"%s\"}",
           FW_TITLE, FW_VERSION);
  coreiotPublish(TOPIC_TELEMETRY, buf);
}

// Gọi từ callback MQTT: chỉ kiểm tra nhanh và ghi nhận, việc nặng để otaLoop().
void otaOnFirmwareInfo(JsonObjectConst shared) {
  const char* title   = shared["fw_title"]   | "";
  const char* version = shared["fw_version"] | "";
  if (strlen(title) == 0 || strlen(version) == 0) return;

  // Trường hợp 1: vừa boot xong bản mới => bản đích chính là bản đang chạy
  if (strcmp(title, FW_TITLE) == 0 && strcmp(version, FW_VERSION) == 0) {
    // Attributes được gửi lại mỗi lần kết nối lại MQTT: chỉ báo UPDATED 1 lần.
    if (!s_reportedUpdated) {
      s_reportedUpdated = true;
      setState(OtaState::UPDATED);
    }
    return;
  }
  // Trường hợp 2: sai tên firmware (gói của thiết bị khác) => bỏ qua
  if (strcmp(title, FW_TITLE) != 0) {
    Serial.printf("[OTA] bo qua goi '%s' (khong phai %s)\n", title, FW_TITLE);
    return;
  }
  // Đang tải / đang áp dụng thì không bắt đầu lại
  if (busy() || s_startPending) return;

  const char* checksum = shared["fw_checksum"] | "";
  // Gói này đã tải xong mà sai checksum: tải lại cũng sai, chờ người dùng gán gói khác.
  if (s_badChecksum.length() > 0 && s_badChecksum.equalsIgnoreCase(checksum)) return;

  // Trường hợp 3: có phiên bản mới => ghi nhận, otaLoop() sẽ bắt đầu tải
  s_targetTitle   = title;
  s_targetVersion = version;
  s_fwSize        = shared["fw_size"] | 0;
  s_checksum      = checksum;
  s_algo          = shared["fw_checksum_algorithm"] | "SHA256";
  s_startPending  = true;
}

static void startDownload() {
  s_startPending = false;
  Serial.printf("[OTA] co ban moi %s, %lu byte, %s\n",
                s_targetVersion.c_str(), (unsigned long)s_fwSize, s_algo.c_str());

  // Chỉ hỗ trợ SHA256 (mặc định của CoreIOT); chọn MD5/CRC32 trên server thì báo lỗi rõ ràng.
  if (s_fwSize == 0)                         { fail("fw_size khong hop le"); return; }
  if (!s_algo.equalsIgnoreCase("SHA256"))    { fail("chi ho tro fw_checksum_algorithm SHA256"); return; }
  if (s_checksum.length() != 64)             { fail("fw_checksum khong phai SHA256 hex"); return; }
  ghOnOtaStart();
  if (!Update.begin(s_fwSize))               { fail("khong du cho trong slot OTA"); return; }

  mbedtls_sha256_init(&s_sha);
  mbedtls_sha256_starts(&s_sha, 0);   // 0 = SHA-256 (1 = SHA-224)
  s_shaActive = true;

  s_received  = 0;
  s_nextChunk = 0;
  s_retry     = 0;
  s_chunkReady = false;
  s_requestId++;                      // mỗi lần tải dùng requestId mới trong topic xin chunk
  setState(OtaState::DOWNLOADING);
  requestChunk(0);
}

// Gọi từ callback MQTT: chỉ chép chunk vào buffer.
void otaOnChunk(int chunkIndex, const uint8_t* data, size_t len) {
  if (s_state != OtaState::DOWNLOADING) return;
  if (chunkIndex != s_nextChunk) return;   // chunk cũ / trùng -> bỏ
  if (s_chunkReady) return;                // chunk trước chưa xử lý xong (không xảy ra với stop-and-wait)
  if (len > OTA_CHUNK_SIZE) len = OTA_CHUNK_SIZE + 1;   // đánh dấu lỗi, otaLoop() báo FAILED
  else memcpy(s_chunkBuf, data, len);
  s_chunkLen   = len;
  s_chunkReady = true;
}

// Ghi chunk đang chờ vào flash, cập nhật hash, xin chunk tiếp (chạy trong otaLoop).
static void processChunk() {
  size_t len = s_chunkLen;
  s_chunkReady = false;
  if (len == 0)              { fail("chunk rong (server het du lieu som)"); return; }
  if (len > OTA_CHUNK_SIZE)  { fail("chunk lon hon OTA_CHUNK_SIZE"); return; }
  if (s_received + len > s_fwSize) { fail("du lieu nhieu hon fw_size"); return; }

  if (Update.write(s_chunkBuf, len) != len) { fail("ghi flash loi"); return; }
  mbedtls_sha256_update(&s_sha, s_chunkBuf, len);

  // In tiến độ mỗi ~10% (không in mỗi chunk cho đỡ chậm serial)
  uint32_t before = s_received * 10 / s_fwSize;
  s_received += len;
  s_nextChunk++;
  s_retry = 0;
  uint32_t after = s_received * 10 / s_fwSize;
  if (after != before) {
    Serial.printf("[OTA] %lu%% (%lu/%lu byte)\n", (unsigned long)(after * 10),
                  (unsigned long)s_received, (unsigned long)s_fwSize);
  }

  if (s_received < s_fwSize) {
    requestChunk(s_nextChunk);
  } else {
    setState(OtaState::DOWNLOADED);
    verifyAndApply();
  }
}

// Kiểm tra checksum và áp dụng firmware mới
static void verifyAndApply() {
  uint8_t hash[32];
  mbedtls_sha256_finish(&s_sha, hash);
  mbedtls_sha256_free(&s_sha);
  s_shaActive = false;

  String got = toHex(hash, 32);
  // So không phân biệt hoa thường vì server có thể gửi hex chữ hoa.
  if (!got.equalsIgnoreCase(s_checksum)) {
    Serial.printf("[OTA] checksum tinh duoc %s\n", got.c_str());
    s_badChecksum = s_checksum;   // không tự tải lại gói hỏng này
    fail("checksum sai");
    return;
  }
  setState(OtaState::VERIFIED);

  // Chỉ sau khi checksum đúng mới cho đổi slot boot.
  if (!Update.end(true)) { fail(Update.errorString()); return; }
  setState(OtaState::UPDATING);
  // Không delay() chặn loop: hẹn giờ, để coreiotLoop() vẫn chạy và gửi kịp fw_state.
  s_restartAtMs = millis() + OTA_RESTART_DELAY_MS;
  if (s_restartAtMs == 0) s_restartAtMs = 1;
}

void otaLoop() {
  if (s_restartAtMs != 0) {
    if ((int32_t)(millis() - s_restartAtMs) >= 0) {
      Serial.println(F("[OTA] khoi dong lai vao firmware moi"));
      Serial.flush();
      ESP.restart();
    }
    return;
  }
  if (s_startPending) {
    // Mất MQTT trước khi kịp bắt đầu: chờ, lần kết nối sau server sẽ gửi lại attributes.
    if (coreiotConnected()) startDownload();
    return;
  }
  if (s_state != OtaState::DOWNLOADING) return;

  // MQTT rớt giữa chừng: server không giữ phiên tải => fail để lần sau tải lại từ đầu.
  if (!coreiotConnected()) { fail("mat ket noi MQTT khi dang tai"); return; }

  if (s_chunkReady) { processChunk(); return; }

  if (millis() - s_lastChunkMs > OTA_CHUNK_TIMEOUT_MS) {
    s_retry++;
    if (s_retry > OTA_MAX_RETRY) { fail("timeout"); return; }
    Serial.printf("[OTA] chunk %d timeout, xin lai (lan %d)\n", s_nextChunk, s_retry);
    requestChunk(s_nextChunk);
  }
}

OtaState otaState() { return s_state; }

bool otaBusy() {
  return s_state == OtaState::DOWNLOADING || s_state == OtaState::DOWNLOADED ||
         s_state == OtaState::VERIFIED || s_state == OtaState::UPDATING;
}

uint8_t otaProgressPct() {
  if (s_fwSize == 0) return 0;
  const uint32_t pct = (uint32_t)((uint64_t)s_received * 100u / s_fwSize);
  return pct > 100 ? 100 : (uint8_t)pct;
}
