// 02_filter_fan_off.js — Node "Script" (Filter): trả true khi cần TẮT quạt.
var rawOff = metadata.shared_temp_off;
var tempOff = (rawOff != null && rawOff != "") ? parseFloat("" + rawOff) : 28;

var fanOn  = (msg.fan_state == true || msg.fan_state == "true");
var empty  = (msg.occupied == false || msg.occupied == "false");
var cooled = (msg.temperature != null && parseFloat("" + msg.temperature) < tempOff);
// Phòng trống thì tắt quạt để tiết kiệm điện, kể cả khi còn nóng.
return fanOn && (cooled || empty);
