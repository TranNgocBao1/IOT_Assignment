// power_seq.h — Hoãn và giãn việc BẬT tải để không chồng dòng khởi động (chống BROWNOUT)
#pragma once
#include <stdint.h>
#include "power_seq_pick.h"   // psPick(): hàm thuần, test trên PC

enum class PsLoad : uint8_t { Fan = 0, Roof = 1, Heater = 2, Count = 3 };
static_assert(static_cast<uint8_t>(PsLoad::Count) == kPsLoadCount, "kPsLoadCount phai khop PsLoad::Count");
using PsApplyFn = void (*)();   // hàm ghi chân / servo thật cho lệnh BẬT

void psRequestOn(PsLoad load, PsApplyFn apply);   // bật ngay nếu được, không thì xếp hàng
void psCancel(PsLoad load);                       // bỏ lệnh BẬT đang chờ (gọi khi TẮT)
void psNoteLoadOn();                              // tải khác (servo đóng mái) vừa ăn dòng
bool psPending(PsLoad load);
void psLoop();                                    // gọi mỗi vòng loop(): bật tải đang chờ
