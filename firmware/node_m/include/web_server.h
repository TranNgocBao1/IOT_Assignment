// web_server.h — Web server chạy ngay trên Node M, dùng được khi mất internet, chỉ cần chung mạng LAN.
#pragma once

void webBegin();
void webLoop();   // gọi trong loop() — WebServer đồng bộ cần handleClient()
