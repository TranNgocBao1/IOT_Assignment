// 04_filter_alarm.js — Điều kiện TẠO cảnh báo nhiệt độ cao
var rawAlarm = metadata.shared_temp_alarm;
var tempAlarm = (rawAlarm != null && rawAlarm != "") ? parseFloat("" + rawAlarm) : 35;
return msg.temperature != null && parseFloat("" + msg.temperature) > tempAlarm;
