// ota.h — Cập nhật firmware qua mạng từ CoreIOT
#pragma once
#include <Arduino.h>
#include <ArduinoJson.h>

// Trạng thái gửi lên CoreIOT qua telemetry "fw_state" (ThingsBoard dùng đúng các chuỗi này)
enum class OtaState : uint8_t { IDLE, DOWNLOADING, DOWNLOADED, VERIFIED, UPDATING, UPDATED, FAILED };

void otaBegin();
void otaLoop();                                  // kiểm tra timeout chunk, thử lại
void otaOnConnected();                           // gọi khi MQTT vừa kết nối
void otaOnFirmwareInfo(JsonObjectConst shared);  // nhận fw_title, fw_version, fw_size, fw_checksum...
void otaOnChunk(int chunkIndex, const uint8_t* data, size_t len);
OtaState otaState();
bool otaBusy();                                  // đang tải / kiểm tra / ghi firmware
uint8_t otaProgressPct();                        // 0..100 theo số byte đã nhận / fw_size
