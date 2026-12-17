// 03_transform_rpc_fan.js — Node "Script" (Transformation): biến telemetry thành lệnh RPC setFan.
var fanOn = (msg.fan_state == true || msg.fan_state == "true");
var newMsg = {
  "method": "setFan",
  "params": !fanOn
};
return { msg: newMsg, metadata: metadata, msgType: msgType };
