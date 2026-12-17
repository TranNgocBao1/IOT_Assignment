// coreiot.cpp — Kết nối MQTT tới CoreIOT: telemetry, RPC, shared attributes, chunk OTA
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include "coreiot.h"
#include "config.h"
#include "secrets.h"
#include "app_state.h"
#include "fan.h"
#include "ota.h"
#include "espnow_rx.h"
#include "greenhouse_ctl.h"
#include "zone_trigger.h"

static WiFiClient   s_net;
static PubSubClient s_mqtt(s_net);
static uint32_t     s_lastTelemetryMs = 0;
static uint32_t     s_nextConnectMs   = 0;
static uint32_t     s_backoffMs       = MQTT_BACKOFF_MIN_MS;
static uint32_t     s_connectedAtMs   = 0;   // lúc kết nối thành công gần nhất (chẩn đoán rớt mạng)
static bool         s_wasConnected    = false;
static uint8_t      s_publishedZone   = kZoneNeverPublished;   // vùng khí hậu lúc gửi gần nhất

static String lastTopicSegment(const char* topic) {
  const char* p = strrchr(topic, '/');
  return p ? String(p + 1) : String();
}

bool coreiotPublish(const char* topic, const char* payload) {
  if (!s_mqtt.connected()) return false;
  return s_mqtt.publish(topic, payload);
}

bool coreiotPublishRaw(const char* topic, const uint8_t* data, size_t len) {
  if (!s_mqtt.connected()) return false;
  return s_mqtt.publish(topic, data, len);
}

bool coreiotSendTelemetryString(const char* key, const char* value) {
  JsonDocument doc;
  doc[key] = value;
  char buf[128];
  serializeJson(doc, buf, sizeof(buf));
  return coreiotPublish(TOPIC_TELEMETRY, buf);
}

bool coreiotConnected() { return s_mqtt.connected(); }

// Handler: RPC từ server (nút dashboard, RuleChain)
static void handleRpc(const char* topic, const uint8_t* payload, unsigned int len) {
  String reqId = lastTopicSegment(topic);
  JsonDocument req;
  if (deserializeJson(req, payload, len)) {
    Serial.println(F("[MQTT] RPC JSON loi"));
    return;
  }
  const char* method = req["method"] | "";
  JsonDocument resp;

  if (strcmp(method, "setFan") == 0) {
    JsonVariantConst p = req["params"];
    bool valid = true, on = false;
    if (p.is<bool>()) {
      on = p.as<bool>();
    } else if (p["on"].is<bool>()) {
      on = p["on"].as<bool>();
    } else if (p.is<const char*>()) {
      const char* s = p.as<const char*>();
      on = (strcmp(s, "true") == 0 || strcmp(s, "1") == 0);
      valid = on || strcmp(s, "false") == 0 || strcmp(s, "0") == 0;
    } else if (p.is<int>()) {
      on = p.as<int>() != 0;
    } else {
      valid = false;
    }
    if (valid) {
      bool ok = fanSet(on, FanSource::RPC_CLOUD);   // mọi lệnh quạt đi qua fanSet()
      resp["ok"]        = ok;
      resp["fan_state"] = g_state.fanOn;
    } else {
      resp["error"] = "params phai la true/false hoac {\"on\":bool}";
    }
  } else if (strcmp(method, "getFan") == 0) {
    resp.set(g_state.fanOn);
  } else if (strcmp(method, "setClimate") == 0) {
    // {"fan"?, "roof"?, "heater"?, "pump"?}: chỉ áp key có mặt (RuleChain glass-home, dashboard)
    ClimateCmd cmd;
    const char* error = nullptr;
    if (!ghParseClimateParams(req["params"], cmd, &error)) {
      resp["error"] = error;
    } else {
      const int status = ghCommand(cmd, FanSource::RPC_CLOUD, &error);
      resp["ok"] = status == 200;
      if (error) resp["error"] = error;
      ghFillStates(resp);
    }
  } else if (strcmp(method, "getClimate") == 0) {
    resp["fan"] = g_state.fanOn;
    resp["roof"] = g_state.roofOpen;
    resp["heater"] = g_state.heaterOn;
    resp["pump"] = g_state.pumpOn;
  } else if (strcmp(method, "resumeIrrigation") == 0) {
    const char* error = nullptr;
    resp["ok"] = ghResume(&error) == 200;
    if (error) resp["error"] = error;
    resp["irrigation_state"] = ghIrrigationState();
  } else {
    resp["error"] = "unknown method";
  }

  String out;
  serializeJson(resp, out);
  // Log mỗi RPC (method, params, kết quả) để biết lệnh RuleChain có tới và có bị từ chối không.
  String params;
  serializeJson(req["params"], params);
  Serial.printf("[RPC] %s %s -> %s\n", method, params.c_str(), out.c_str());
  String respTopic = String(TOPIC_RPC_RESP_PREFIX) + reqId;
  coreiotPublish(respTopic.c_str(), out.c_str());

  // Gửi luôn fan_state mới để dashboard và RuleChain cập nhật ngay.
  s_lastTelemetryMs = 0;
}

// Handler: shared attributes (ngưỡng + thông tin firmware OTA)

static void applySharedAttributes(JsonObjectConst shared) {
  ghApplyAttributes(shared);   // 14 ngưỡng nhà kính

  // Chuyển thông tin firmware cho module OTA (nếu có fw_title / fw_version)
  if (shared["fw_title"].is<const char*>() || shared["fw_version"].is<const char*>()) {
    otaOnFirmwareInfo(shared);
  }
}

static void handleAttributes(const char* topic, const uint8_t* payload, unsigned int len) {
  JsonDocument doc;
  if (deserializeJson(doc, payload, len)) return;
  if (doc["shared"].is<JsonObjectConst>()) {
    applySharedAttributes(doc["shared"].as<JsonObjectConst>());   // dạng response
  } else {
    applySharedAttributes(doc.as<JsonObjectConst>());             // dạng cập nhật phẳng
  }
}

// Callback chung — định tuyến theo topic
static void onMqttMessage(char* topic, byte* payload, unsigned int len) {
  if (strncmp(topic, "v1/devices/me/rpc/request/", 26) == 0) {
    handleRpc(topic, payload, len);
  } else if (strncmp(topic, "v1/devices/me/attributes", 24) == 0) {
    handleAttributes(topic, payload, len);
  } else if (strncmp(topic, "v2/fw/response/", 15) == 0) {
    // topic: v2/fw/response/{requestId}/chunk/{chunkIndex}
    int chunkIndex = lastTopicSegment(topic).toInt();
    otaOnChunk(chunkIndex, payload, len);
  } else {
    Serial.printf("[MQTT] topic la: %s\n", topic);
  }
}

// Kết nối
static void requestSharedAttributes() {
  // Xin toàn bộ shared attribute cần dùng ngay sau khi kết nối.
  const char* payload =
      "{\"sharedKeys\":\"" GH_SHARED_KEYS ","
      "fw_title,fw_version,fw_size,fw_checksum,fw_checksum_algorithm\"}";
  coreiotPublish(TOPIC_ATTR_REQ_PREFIX "1", payload);
}

static bool tryConnect() {
  String clientId = String("climate-node-m-") + String((uint32_t)ESP.getEfuseMac(), HEX);
  Serial.printf("[MQTT] ket noi %s:%d ...\n", COREIOT_HOST, COREIOT_PORT);
  // ThingsBoard: username = access token, password để trống.
  if (!s_mqtt.connect(clientId.c_str(), COREIOT_TOKEN, nullptr)) {
    Serial.printf("[MQTT] that bai, state=%d\n", s_mqtt.state());
    return false;
  }
  Serial.println(F("[MQTT] da ket noi"));
  s_connectedAtMs = millis();
  // Subscribe TRƯỚC khi xin attributes, nếu không có thể lỡ mất câu trả lời.
  const bool subRpc  = s_mqtt.subscribe(TOPIC_RPC_REQ_SUB, 1);
  const bool subAttr = s_mqtt.subscribe(TOPIC_ATTR, 1);
  const bool subResp = s_mqtt.subscribe(TOPIC_ATTR_RESP_SUB, 1);
  const bool subFw   = s_mqtt.subscribe(TOPIC_FW_RESP_SUB, 1);
  Serial.printf("[MQTT] subscribe rpc=%d attr=%d attr_resp=%d fw=%d\n", subRpc, subAttr, subResp, subFw);
  requestSharedAttributes();
  otaOnConnected();   // báo current_fw_title / current_fw_version
  Serial.printf("[MQTT] sau khoi tao: connected=%d\n", s_mqtt.connected());
  return true;
}

void coreiotBegin() {
  s_mqtt.setServer(COREIOT_HOST, COREIOT_PORT);
  s_mqtt.setCallback(onMqttMessage);
  s_mqtt.setBufferSize(MQTT_BUFFER_SIZE);   // đủ lớn cho 1 chunk OTA
  s_mqtt.setKeepAlive(30);
  // Kết nối lại MQTT chặn loop(); giữ ngắn để bước tưới 200 ms và an toàn sưởi không treo lâu.
  s_mqtt.setSocketTimeout(3);
}

static void maintainConnection() {
  if (s_mqtt.connected() || WiFi.status() != WL_CONNECTED) return;
  uint32_t now = millis();
  if (now < s_nextConnectMs) return;

  if (tryConnect()) {
    s_backoffMs = MQTT_BACKOFF_MIN_MS;
  } else {
    // Chờ rồi mới thử lại; mỗi lần thất bại nhân đôi thời gian chờ (1, 2, 4 ... 30 s).
    s_nextConnectMs = now + s_backoffMs;
    Serial.printf("[MQTT] thu lai sau %lu ms\n", (unsigned long)s_backoffMs);
    s_backoffMs = min(s_backoffMs * 2, (uint32_t)MQTT_BACKOFF_MAX_MS);
  }
}

// Telemetry
static void publishTelemetry() {
  JsonDocument doc;
  // Cảm biến lỗi thì BỎ key (không gửi số cũ) — RuleChain kiểm tra temperature có hay không.
  if (g_state.sensorValid) {
    doc["temperature"] = roundf(g_state.temperature * 10.0f) / 10.0f;
    doc["humidity"]    = roundf(g_state.humidity * 10.0f) / 10.0f;
  }
  // Chain glass-home cần fan/roof/heater/pump_state, irrigation_fault, soil_link (docs/interfaces.md)
  ghFillTelemetry(doc);
  doc["fw_version"] = FW_VERSION;
  doc["espnow_loss_pct"] = roundf(espnowLossPercent() * 10.0f) / 10.0f;
  doc["rssi"]            = WiFi.RSSI();
  char buf[512];
  size_t n = serializeJson(doc, buf, sizeof(buf));
  if (n == 0) return;
  if (!coreiotPublish(TOPIC_TELEMETRY, buf)) {
    Serial.printf("[MQTT] gui telemetry loi (%u byte)\n", (unsigned)n);
    return;   // giữ vùng cũ: lần sau thử gửi lại
  }
  s_publishedZone = ghClimateZone();
}

static void logConnectionLoss() {
  const bool connected = s_mqtt.connected();
  if (s_wasConnected && !connected) {
    Serial.printf("[MQTT] ROT sau %lu ms, state=%d, wifi=%d, rssi=%d\n",
                  (unsigned long)(millis() - s_connectedAtMs), s_mqtt.state(),
                  (int)WiFi.status(), (int)WiFi.RSSI());
  }
  s_wasConnected = connected;
}

void coreiotLoop() {
  logConnectionLoss();
  maintainConnection();
  g_state.mqttConnected = s_mqtt.connected();
  s_wasConnected = g_state.mqttConnected;   // kết nối vừa lập trong maintainConnection()
  if (!s_mqtt.connected()) return;
  if (!s_mqtt.loop()) {          // loop() trả false khi vừa mất kết nối
    logConnectionLoss();
    return;
  }

  uint32_t now = millis();
  // Gửi theo chu kỳ, ngay sau RPC (s_lastTelemetryMs = 0), hoặc ngay khi vùng khí hậu đổi.
  const bool zoneDue = zonePublishDue(ghClimateZone(), s_publishedZone, now, s_lastTelemetryMs,
                                     TELEMETRY_ZONE_MIN_GAP_MS);
  if (s_lastTelemetryMs == 0 || now - s_lastTelemetryMs >= TELEMETRY_INTERVAL_MS || zoneDue) {
    s_lastTelemetryMs = now;
    publishTelemetry();
  }
}
