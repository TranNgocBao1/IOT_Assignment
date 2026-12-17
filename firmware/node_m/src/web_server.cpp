// web_server.cpp — Web server trên Node M: trang web và REST API /api/*
#include <WiFi.h>        // core v3: WebServer.h không còn tự include WiFi.h
#include <WebServer.h>
#include <ArduinoJson.h>
#include "web_server.h"
#include "web_page.h"
#include "config.h"
#include "app_state.h"
#include "fan.h"
#include "espnow_rx.h"
#include "greenhouse_ctl.h"
#include "boot_info.h"

static WebServer s_server(WEB_PORT);

static void sendJson(int code, JsonDocument& doc) {
  String out;
  serializeJson(doc, out);
  s_server.sendHeader("Access-Control-Allow-Origin", "*");
  s_server.send(code, "application/json", out);
}

static void handleRoot() {
  s_server.sendHeader("Cache-Control", "no-store");   // nạp firmware mới là thấy trang mới ngay
  s_server.send_P(200, "text/html; charset=utf-8", INDEX_HTML);
}

// Làm tròn 1 chữ số thập phân cho JSON gọn, dễ đọc trên trang web / CSV.
static float round1(float x) { return roundf(x * 10.0f) / 10.0f; }

static void handleData() {
  JsonDocument doc;
  // Cảm biến lỗi thì trả null (không trả số cũ) để gateway/trang web biết là không có số.
  if (g_state.sensorValid) {
    doc["temperature"] = round1(g_state.temperature);
    doc["humidity"]    = round1(g_state.humidity);
  } else {
    doc["temperature"] = nullptr;
    doc["humidity"]    = nullptr;
  }
  // Các trường nhà kính: docs/interfaces.md, "API cục bộ Node M (nhà kính)"
  ghFillApiData(doc);
  doc["fw_version"] = FW_VERSION;
  doc["espnow_loss_pct"] = round1(espnowLossPercent());
  doc["mqtt"]            = g_state.mqttConnected;
  doc["fan_source"]      = fanSourceName(g_state.fanSource);
  doc["uptime_s"]        = millis() / 1000;
  doc["reset_reason"]    = bootResetReason();   // lý do reset lần trước, xem qua WiFi
  doc["safe_mode"]       = bootSafeMode();      // true: motor đang chạy công suất an toàn
  sendJson(200, doc);
}

// GET /api/climate?fan=&roof=&heater=&pump=[&src=gateway]: chỉ nhận 0/1, key lạ -> 400.
static void handleClimate() {
  JsonDocument doc;
  ClimateCmd cmd;
  int8_t* slots[] = {&cmd.fan, &cmd.roof, &cmd.heater, &cmd.pump};
  const char* keys[] = {"fan", "roof", "heater", "pump"};
  for (int i = 0; i < s_server.args(); ++i) {
    const String name = s_server.argName(i);
    bool known = name == "src";
    for (int k = 0; k < 4; ++k) known |= name == keys[k];
    if (!known) {
      doc["error"] = "tham so la: " + name;
      sendJson(400, doc);
      return;
    }
  }
  for (int k = 0; k < 4; ++k) {
    if (!s_server.hasArg(keys[k])) continue;
    const String v = s_server.arg(keys[k]);
    if (v != "0" && v != "1") {
      doc["error"] = String(keys[k]) + " phai la 0 hoac 1";
      sendJson(400, doc);
      return;
    }
    *slots[k] = v == "1" ? 1 : 0;
  }
  if (!cmd.any()) {
    doc["error"] = "can it nhat 1 trong fan, roof, heater, pump";
    sendJson(400, doc);
    return;
  }
  const FanSource src = (s_server.arg("src") == "gateway") ? FanSource::GATEWAY : FanSource::WEB_LOCAL;
  const char* error = nullptr;
  const int status = ghCommand(cmd, src, &error);
  doc["ok"] = status == 200;
  if (error) doc["error"] = error;
  ghFillStates(doc);
  sendJson(status, doc);
}

static void handleResume() {
  JsonDocument doc;
  const char* error = nullptr;
  const int status = ghResume(&error);
  doc["ok"] = status == 200;
  if (error) doc["error"] = error;
  doc["irrigation_state"] = ghIrrigationState();
  sendJson(status, doc);
}

static void handleFan() {
  JsonDocument doc;
  if (!s_server.hasArg("on")) {
    doc["error"] = "missing on";
    sendJson(400, doc);
    return;
  }
  // Chỉ nhận đúng "0"/"1": tránh "true", "abc"... bị hiểu nhầm thành bật/tắt.
  String v = s_server.arg("on");
  if (v != "1" && v != "0") {
    doc["error"] = "on phai la 0 hoac 1";
    sendJson(400, doc);
    return;
  }
  FanSource src = (s_server.arg("src") == "gateway") ? FanSource::GATEWAY : FanSource::WEB_LOCAL;
  bool ok = fanSet(v == "1", src);
  doc["ok"]        = ok;
  doc["fan_state"] = g_state.fanOn;
  sendJson(ok ? 200 : 409, doc);   // 409 = bị từ chối do đổi trạng thái quá nhanh
}

static void handleNotFound() {
  s_server.send(404, "text/plain", "Not found");
}

void webBegin() {
  s_server.on("/", HTTP_GET, handleRoot);
  s_server.on("/api/data", HTTP_GET, handleData);
  s_server.on("/api/fan", HTTP_GET, handleFan);
  s_server.on("/api/climate", HTTP_GET, handleClimate);
  s_server.on("/api/irrigation/resume", HTTP_GET, handleResume);
  s_server.onNotFound(handleNotFound);
  s_server.begin();
  Serial.printf("[WEB] http://%s/\n", WiFi.localIP().toString().c_str());
}

void webLoop() { s_server.handleClient(); }
