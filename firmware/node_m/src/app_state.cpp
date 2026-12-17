// app_state.cpp — Định nghĩa biến trạng thái toàn cục và hàm tiện ích nhỏ
#include "app_state.h"

AppState g_state;

const char* fanSourceName(FanSource s) {
  switch (s) {
    case FanSource::RPC_CLOUD: return "rpc_cloud";
    case FanSource::WEB_LOCAL: return "web_local";
    case FanSource::GATEWAY:   return "gateway";
    case FanSource::BOOT:      return "boot";
    case FanSource::LOCAL_FALLBACK: return "local_fallback";
    default:                   return "none";
  }
}
