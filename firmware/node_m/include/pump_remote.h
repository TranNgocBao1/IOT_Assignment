// pump_remote.h — Node M điều khiển bơm đặt ở Node S qua ESP-NOW (lệnh PumpCmdPacket)
#pragma once
#include <stdint.h>

bool pumpRemoteBegin();          // thêm Node S làm peer; gọi SAU espnowBegin()
void pumpRemoteSet(bool on);     // đổi trạng thái mong muốn: seq mới, gửi ngay
bool pumpRemoteDesired();
bool pumpRemoteConfirmFailed();  // BẬT quá PUMP_CONFIRM_MS mà Node S chưa xác nhận đúng seq
void pumpRemoteLoop();           // gọi mỗi vòng loop(): lặp lệnh theo pumpCmdDue()

// espnow_rx gọi khi có SoilPacket v4 / khi mất liên lạc Node S.
void pumpRemoteOnStatus(bool pumpOn, uint32_t cmdSeq);
void pumpRemoteLinkLost();
