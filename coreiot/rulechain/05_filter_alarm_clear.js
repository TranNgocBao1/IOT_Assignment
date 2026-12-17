// 05_filter_alarm_clear.js — Điều kiện XÓA cảnh báo nhiệt độ cao
var rawAlarm = metadata.shared_temp_alarm;
var tempAlarm = (rawAlarm != null && rawAlarm != "") ? parseFloat("" + rawAlarm) : 35;
return msg.temperature != null && parseFloat("" + msg.temperature) < tempAlarm - 1;
