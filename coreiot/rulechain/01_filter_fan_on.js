// 01_filter_fan_on.js — Node "Script" (Filter) trong RuleChain: trả true khi cần BẬT quạt.
var rawOn = metadata.shared_temp_on;
var tempOn = (rawOn != null && rawOn != "") ? parseFloat("" + rawOn) : 30;

// Gói không có nhiệt độ (cảm biến lỗi, Node M bỏ key) => không quyết định gì.
if (msg.temperature == null) {
  return false;
}
// So cả bool lẫn chuỗi vì tùy cách gửi, giá trị có thể tới dưới dạng "true".
var occupied = (msg.occupied == true || msg.occupied == "true");
var fanOff   = (msg.fan_state == false || msg.fan_state == "false");
return parseFloat("" + msg.temperature) > tempOn && occupied && fanOff;
