// 10_gh_climate_decision.js — Node "Script" (Transformation): tính mái/quạt/sưởi mong muốn, gắn msg.gh_*
var a = metadata.shared_temp_cold;
var cold = (a != null && ("" + a) != "") ? parseFloat("" + a) : 18;
a = metadata.shared_temp_warm;
var warm = (a != null && ("" + a) != "") ? parseFloat("" + a) : 28;
a = metadata.shared_temp_hot;
var hot = (a != null && ("" + a) != "") ? parseFloat("" + a) : 32;
a = metadata.shared_hum_high;
var humHigh = (a != null && ("" + a) != "") ? parseFloat("" + a) : 85;
a = metadata.shared_hum_low;
var humLow = (a != null && ("" + a) != "") ? parseFloat("" + a) : 50;
a = metadata.shared_hyst_temp;
var hT = (a != null && ("" + a) != "") ? parseFloat("" + a) : 1.5;
a = metadata.shared_hyst_hum;
var hH = (a != null && ("" + a) != "") ? parseFloat("" + a) : 5;
a = metadata.shared_auto_enabled;
var autoText = (a != null) ? ("" + a).toLowerCase() : "true";
var autoOn = !(autoText == "false" || autoText == "0");

// NaN != NaN, nên (x == x) là cách kiểm NaN của JS.
var paramsOk = (cold == cold && warm == warm && hot == hot && humHigh == humHigh &&
                humLow == humLow && hT == hT && hH == hH &&
                cold < warm && warm < hot && humLow < humHigh && hT > 0 && hH > 0);
var hasState = (msg.roof_state != null && msg.fan_state != null && msg.heater_state != null);

// Trạng thái thực tế do Node M gửi kèm (RuleChain không nhớ trạng thái).
var roof = ("" + msg.roof_state) == "true";
var fan = ("" + msg.fan_state) == "true";
var heater = ("" + msg.heater_state) == "true";

var wantRoof = roof;
var wantFan = fan;
var wantHeater = heater;

if (autoOn && paramsOk && hasState) {
  // Rỗng hoặc không phải số (NaN) cũng coi như thiếu số đo.
  var t = 0;
  var hasTemp = (msg.temperature != null && ("" + msg.temperature) != "");
  if (hasTemp) {
    t = parseFloat("" + msg.temperature);
    hasTemp = (t == t);
  }
  var h = 0;
  var hasHum = (msg.humidity != null && ("" + msg.humidity) != "");
  if (hasHum) {
    h = parseFloat("" + msg.humidity);
    hasHum = (h == h);
  }
  if (!hasTemp) {
    wantHeater = false;                 // DHT20 lỗi: tắt sưởi cho an toàn, giữ cửa/quạt
  } else {
    var dryLimit = roof ? humLow - hH : humLow;
    var zone = "normal";
    if (t < cold || (heater && t < cold + hT)) {
      zone = "cold";
    } else if (t > hot || (fan && t > hot - hT)) {
      zone = "hot";
    } else if (hasHum && h < dryLimit) {
      zone = "dry";
    } else if (hasHum && (h > humHigh || (fan && h > humHigh - hH))) {
      zone = "humid";
    } else if (t > warm || (roof && t > warm - hT)) {
      zone = "warm";
    }
    wantHeater = (zone == "cold");
    wantRoof = (zone == "hot" || zone == "humid" || zone == "warm");
    wantFan = (zone == "hot" || zone == "humid");
  }
}

msg.gh_roof = wantRoof;
msg.gh_fan = wantFan;
msg.gh_heater = wantHeater;
msg.gh_changed = (wantRoof != roof || wantFan != fan || wantHeater != heater);
return { msg: msg, metadata: metadata, msgType: msgType };
