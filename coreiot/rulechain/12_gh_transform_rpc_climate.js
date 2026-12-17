// 12_gh_transform_rpc_climate.js — Node "Script" (Transformation): đổi msg thành RPC setClimate
var newMsg = {
  "method": "setClimate",
  "params": {
    "fan": ("" + msg.gh_fan) == "true",
    "roof": ("" + msg.gh_roof) == "true",
    "heater": ("" + msg.gh_heater) == "true"
  }
};
return { msg: newMsg, metadata: metadata, msgType: msgType };
