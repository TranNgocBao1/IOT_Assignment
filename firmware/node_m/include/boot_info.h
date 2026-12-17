#pragma once
// boot_info.h — Lý do khởi động lại lần gần nhất và chế độ an toàn sau sụt nguồn

const char* bootResetReasonLabel();   // nhãn dài cho log Serial, vd "BROWNOUT (sut nguon)"
const char* bootResetReason();        // token ngắn cho /api/data, vd "BROWNOUT", "POWERON"
bool bootSafeMode();                  // true khi lần reset trước là BROWNOUT
