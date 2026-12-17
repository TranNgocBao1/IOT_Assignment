// web_page.h — Trang web nhà kính glass-home-iot nhúng trong firmware Node M
#pragma once
#include <Arduino.h>

static const char INDEX_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Nhà kính thông minh – Node M</title>
<style>
:root{--ink:#1F3B2D;--soft:#55705F;--leaf:#2E8B57;--line:#D5E8DA;--off:#A9B7AE;--bad:#C2410C}
*{box-sizing:border-box}
body{margin:0;background:#EEF6EF;color:var(--ink);font-family:"Segoe UI",system-ui,sans-serif}
.wrap{max-width:1120px;margin:0 auto;padding:24px 16px;display:flex;flex-direction:column;gap:18px}
.top{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px}
h1{margin:0;font-size:28px;font-weight:900}
.sub{font-size:14px;font-weight:700;color:var(--soft)}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chip{display:flex;align-items:center;gap:8px;padding:7px 14px;border-radius:999px;background:#fff;font-weight:800;font-size:14px;box-shadow:0 3px 0 var(--line)}
.dot{width:11px;height:11px;border-radius:50%;background:var(--off)}
.dot.ok{background:#22A35A}.dot.bad{background:#DC2626}
.banner{padding:12px 16px;border-radius:16px;font-weight:800;background:#FDE7D8;color:#7C2D12}
.main{display:flex;flex-wrap:wrap;gap:18px;align-items:flex-start}
.left{flex:999 1 520px;min-width:0;display:flex;flex-direction:column;gap:16px}
.side{flex:1 1 320px;display:flex;flex-direction:column;gap:16px}
.card{background:#fff;border-radius:22px;padding:16px 20px;box-shadow:0 5px 0 var(--line)}
.title{font-size:18px;font-weight:900;margin-bottom:10px}
.muted{font-size:13px;font-weight:700;color:var(--soft)}
.stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.stat .v{font-size:26px;font-weight:900}
.row{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 0;border-top:1px solid #EEF3EF}
.row:first-of-type{border-top:0}
.dev{font-weight:800}
.switch{width:70px;height:40px;flex:none;border-radius:999px;border:0;padding:4px;display:flex;background:#C9D3CC;cursor:pointer;transition:background .25s}
.switch i{width:32px;height:32px;border-radius:50%;background:#fff;box-shadow:0 2px 4px rgba(0,0,0,.2);transition:margin .25s}
.switch.on{background:var(--leaf)}.switch.on i{margin-left:auto}
button:disabled{opacity:.5;cursor:wait}
.btn{border:0;border-radius:12px;padding:9px 14px;font-weight:800;cursor:pointer;background:#E3F1E7;color:var(--ink)}
.btn.blue{background:#DBEAFE}.btn.red{background:#FDE2E2}
.note{font-size:14px;font-weight:700;min-height:20px;margin-top:6px}
.err{color:var(--bad)}.ok{color:var(--leaf)}
.bar{height:12px;border-radius:999px;background:#E5EDE7;overflow:hidden;margin-top:6px}
.bar i{display:block;height:100%;width:0;background:#3B82F6;transition:width .6s}
.alarms{display:flex;flex-direction:column;gap:6px}
.al{padding:8px 12px;border-radius:12px;background:#FEE2E2;color:#991B1B;font-weight:800;font-size:14px}
.none{color:var(--leaf);font-weight:800}
.th{display:grid;grid-template-columns:1fr auto;gap:4px 12px;font-size:14px;font-weight:700}
.th span:nth-child(even){text-align:right;font-weight:900}
.foot{font-size:12px;font-weight:700;color:var(--soft);display:flex;flex-wrap:wrap;gap:6px 16px}
.scene{width:100%;max-width:620px;margin:0 auto;display:block}
.bg{transition:fill .8s}
#roofL{transform-origin:150px 120px;transition:transform .8s}
#roofR{transform-origin:450px 120px;transition:transform .8s}
.open #roofL{transform:rotate(-28deg)}.open #roofR{transform:rotate(28deg)}
#blades{transform-origin:470px 250px}
.fanon #blades{animation:spin .6s linear infinite}
#heat{opacity:.15;transition:opacity .5s}.heaton #heat{opacity:1}
.heaton #heat path{animation:flick 1s ease-in-out infinite}
#drops{opacity:0}.pumpon #drops{opacity:1}
.pumpon #drops circle{animation:drop .8s linear infinite}
#drops circle:nth-child(2){animation-delay:.27s}#drops circle:nth-child(3){animation-delay:.54s}
.soil{transition:fill .8s}
.stale .left,.stale .side{filter:grayscale(1);opacity:.55}
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes flick{50%{transform:translateY(-4px)}}
@keyframes drop{from{transform:translateY(0);opacity:1}to{transform:translateY(46px);opacity:0}}
@media (max-width:560px){.stats{grid-template-columns:1fr 1fr}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style>
</head>
<body>
<div class="wrap" id="app">
  <div class="top">
    <div><div class="sub">Glass-home IoT · Node M</div><h1>Nhà kính thông minh</h1></div>
    <div class="chips">
      <div class="chip"><span class="dot" id="dCloud"></span><span id="tCloud">CoreIOT</span></div>
      <div class="chip"><span class="dot" id="dNodeS"></span><span id="tNodeS">Node S</span></div>
    </div>
  </div>
  <div class="banner" id="banner" hidden></div>

  <div class="main">
    <div class="left">
      <div class="card">
        <svg class="scene" id="scene" viewBox="0 0 600 360" role="img" aria-label="Cảnh nhà kính">
          <rect class="bg" id="sky" x="0" y="0" width="600" height="360" rx="18" fill="#CDEBFA"/>
          <rect x="0" y="310" width="600" height="50" fill="#9BC48A"/>
          <!-- Khung nhà kính -->
          <rect x="120" y="120" width="360" height="190" fill="#E6F4FB" fill-opacity=".55" stroke="#5B7B8C" stroke-width="5"/>
          <line x1="240" y1="120" x2="240" y2="310" stroke="#5B7B8C" stroke-width="3"/>
          <line x1="360" y1="120" x2="360" y2="310" stroke="#5B7B8C" stroke-width="3"/>
          <!-- Mái 2 cánh: mở = xoay ra ngoài -->
          <polygon id="roofL" points="112,124 300,40 300,52 124,128" fill="#B9DDF0" stroke="#5B7B8C" stroke-width="4"/>
          <polygon id="roofR" points="488,124 300,40 300,52 476,128" fill="#B9DDF0" stroke="#5B7B8C" stroke-width="4"/>
          <!-- Chậu đất + cây -->
          <rect x="170" y="262" width="200" height="40" rx="8" fill="#8B5E3C"/>
          <rect class="soil" id="soil" x="178" y="262" width="184" height="12" rx="4" fill="#A07850"/>
          <g fill="#2E8B57">
            <path d="M210 262 C205 230 220 215 214 200 C232 214 228 240 216 262Z"/>
            <path d="M270 262 C262 222 284 200 276 180 C300 202 292 238 278 262Z"/>
            <path d="M330 262 C324 232 340 214 334 198 C352 214 348 240 336 262Z"/>
          </g>
          <!-- Vòi tưới + giọt nước -->
          <path d="M150 150 H300 V172" fill="none" stroke="#3B82F6" stroke-width="6" stroke-linecap="round"/>
          <g id="drops" fill="#3B82F6"><circle cx="300" cy="186" r="5"/><circle cx="300" cy="186" r="5"/><circle cx="300" cy="186" r="5"/></g>
          <!-- Quạt -->
          <circle cx="470" cy="250" r="34" fill="#fff" stroke="#5B7B8C" stroke-width="4"/>
          <g id="blades" fill="#7FA9BC">
            <ellipse cx="470" cy="232" rx="8" ry="16"/><ellipse cx="470" cy="268" rx="8" ry="16"/>
            <ellipse cx="452" cy="250" rx="16" ry="8"/><ellipse cx="488" cy="250" rx="16" ry="8"/>
          </g>
          <circle cx="470" cy="250" r="6" fill="#5B7B8C"/>
          <!-- Sưởi -->
          <rect x="398" y="282" width="46" height="24" rx="6" fill="#6B7280"/>
          <g id="heat" fill="#F97316"><path d="M410 280 q-6 -12 2 -20 q2 10 6 12 q2 -6 6 -10 q4 10 -2 18Z"/></g>
        </svg>
        <div class="stats">
          <div class="stat"><div class="muted">Nhiệt độ</div><div class="v" id="temp">--</div></div>
          <div class="stat"><div class="muted">Độ ẩm không khí</div><div class="v" id="hum">--</div></div>
          <div class="stat"><div class="muted">Độ ẩm đất</div><div class="v" id="soilV">--</div></div>
        </div>
        <div class="note" id="zone"></div>
      </div>

      <div class="card">
        <div class="title">Cảnh báo</div>
        <div class="alarms" id="alarms"><span class="none">Không có cảnh báo</span></div>
      </div>
    </div>

    <div class="side">
      <div class="card">
        <div class="title">Thiết bị</div>
        <div class="row"><span class="dev">Quạt thông gió</span><button class="switch" data-k="fan" aria-label="Quạt"><i></i></button></div>
        <div class="row"><span class="dev">Cửa mái</span><button class="switch" data-k="roof" aria-label="Cửa mái"><i></i></button></div>
        <div class="row"><span class="dev">Sưởi</span><button class="switch" data-k="heater" aria-label="Sưởi"><i></i></button></div>
        <div class="row"><span class="dev">Bơm tưới</span>
          <span><button class="btn blue" id="pumpOn">Tưới 1 xung</button> <button class="btn" id="pumpOff">Dừng</button></span></div>
        <div class="note" id="cmdNote"></div>
        <div class="muted" id="src"></div>
      </div>

      <div class="card">
        <div class="title">Tưới tự động</div>
        <div class="row"><span class="dev">Trạng thái</span><span class="dev" id="irr">--</span></div>
        <div class="muted" id="budgetT">Đã bơm trong 24 h: --</div>
        <div class="bar"><i id="budget"></i></div>
        <div style="margin-top:10px" id="resumeBox" hidden><button class="btn red" id="resume">Cho tưới lại</button></div>
      </div>

      <div class="card">
        <div class="title">Ngưỡng (chỉnh trên CoreIOT)</div>
        <div class="th" id="th"></div>
      </div>
    </div>
  </div>
  <div class="foot" id="foot"></div>
</div>

<script>
// Timeout > POLL_MS: Node M có thể chặn loop ~3 s khi MQTT kết nối lại.
const POLL_MS = 3000, TIMEOUT_MS = 6000;
const $ = id => document.getElementById(id);
const IRR = {IDLE:'Chờ', PUMPING:'Đang bơm', SOAKING:'Chờ nước ngấm', RESTING:'Nghỉ', FAULT:'LỖI tưới', MANUAL:'Bơm tay'};
const ZONE = {
  cold:'Lạnh: bật sưởi, đóng mái, tắt quạt', hot:'Nóng: mở mái, bật quạt', dry:'Không khí khô: đóng mái, tắt quạt',
  humid:'Ẩm cao: mở mái, bật quạt', warm:'Ấm: mở mái', normal:'Dễ chịu: đóng mái, tắt quạt và sưởi', no_temp:'Chưa có số đo nhiệt độ'};
const ZONE_BG = {cold:'#CFE3F7', hot:'#FFCFB0', warm:'#FFE7BF', dry:'#F3E9C6', humid:'#D5E4EA', normal:'#CDEBFA'};
const ALARM = {
  'Dry soil':'Đất quá khô', 'High humidity':'Độ ẩm không khí quá cao', 'High temperature':'Nhiệt độ quá cao',
  'Irrigation fault':'Lỗi tưới: bơm đủ xung mà đất không ẩm lên (bể cạn?)', 'Low humidity':'Độ ẩm không khí quá thấp',
  'Low temperature':'Nhiệt độ quá thấp', 'Soil sensor offline':'Mất cảm biến đất (Node S)'};
const SRC = {rpc_cloud:'CoreIOT', web_local:'trang web', gateway:'gateway', boot:'khởi động', local_fallback:'luật tại chỗ', none:'--'};
const TH = [
  ['temp_cold','Lạnh dưới','°C'], ['temp_warm','Ấm từ','°C'], ['temp_hot','Nóng từ','°C'],
  ['hum_low','Ẩm thấp dưới','%'], ['hum_high','Ẩm cao từ','%'], ['soil_dry','Tưới khi đất dưới','%'],
  ['soil_target','Ngừng tưới khi đất đạt','%'], ['pump_pulse_s','Mỗi xung bơm','s'], ['pump_soak_s','Chờ ngấm','s'],
  ['pump_budget_s','Ngân sách bơm 24 h','s']];

let last = null, busy = false, cmdBusy = false;

function num(v, unit, digits) {
  return (typeof v === 'number' && isFinite(v)) ? v.toFixed(digits) + unit : '--';
}
function note(text, ok) { const n = $('cmdNote'); n.textContent = text; n.className = 'note ' + (ok ? 'ok' : 'err'); }

async function getJson(url) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), TIMEOUT_MS);
  try {
    const r = await fetch(url, {signal: ctl.signal, cache: 'no-store'});
    let body = {};
    try { body = await r.json(); } catch (e) {}
    return {status: r.status, body};
  } finally { clearTimeout(t); }
}

function soilColor(p) {
  if (typeof p !== 'number') return '#A8A29E';
  if (p < 20) return '#C9A26B';
  if (p < 40) return '#A07850';
  if (p < 70) return '#6B4A2E';
  return '#4A3220';
}

function render(d) {
  const app = $('app'), scene = $('scene');
  app.classList.remove('stale');
  scene.classList.toggle('open', !!d.roof_state);
  scene.classList.toggle('fanon', !!d.fan_state);
  scene.classList.toggle('heaton', !!d.heater_state);
  scene.classList.toggle('pumpon', !!d.pump_state);
  $('sky').setAttribute('fill', ZONE_BG[d.climate_zone] || '#E5E7EB');
  const soilP = d.soil_link ? d.soil_moisture : null;
  $('soil').setAttribute('fill', soilColor(soilP));

  $('temp').textContent = num(d.temperature, ' °C', 1);
  $('hum').textContent = num(d.humidity, ' %', 1);
  $('soilV').textContent = num(soilP, ' %', 0);
  $('zone').textContent = 'Vùng khí hậu: ' + (ZONE[d.climate_zone] || d.climate_zone || '--');

  $('dCloud').className = 'dot ' + (d.mqtt ? 'ok' : 'bad');
  $('tCloud').textContent = d.mqtt ? 'CoreIOT: đã kết nối' : 'CoreIOT: mất kết nối';
  $('dNodeS').className = 'dot ' + (d.soil_link ? 'ok' : 'bad');
  $('tNodeS').textContent = d.soil_link ? 'Node S: có tín hiệu' : 'Node S: mất tín hiệu';
  const fb = d.control_source === 'local_fallback';
  $('banner').hidden = !fb;
  if (fb) $('banner').textContent = 'Mất CoreIOT quá 60 s: Node M đang tự điều khiển mái, quạt, sưởi theo luật tại chỗ.';

  for (const b of document.querySelectorAll('.switch')) {
    const on = !!d[b.dataset.k + '_state'];
    b.classList.toggle('on', on);
    b.setAttribute('aria-pressed', on);
  }
  $('src').textContent = 'Lệnh quạt gần nhất từ: ' + (SRC[d.fan_source] || d.fan_source || '--')
    + ' · Điều khiển: ' + (fb ? 'tại chỗ' : 'CoreIOT');

  $('irr').textContent = IRR[d.irrigation_state] || d.irrigation_state || '--';
  const th = d.thresholds || {};
  const used = d.pump_used_24h_s || 0, budget = th.pump_budget_s || 0;
  $('budgetT').textContent = 'Đã bơm trong 24 h: ' + used.toFixed(1) + ' / ' + (budget || '--') + ' s'
    + (th.auto_enabled === false ? ' · tự tưới đang TẮT' : '');
  $('budget').style.width = budget ? Math.min(100, 100 * used / budget) + '%' : '0';
  $('resumeBox').hidden = !d.irrigation_fault;

  const al = $('alarms');
  al.replaceChildren();
  const list = Array.isArray(d.alarms) ? d.alarms : [];
  if (!list.length) {
    const s = document.createElement('span'); s.className = 'none'; s.textContent = 'Không có cảnh báo'; al.append(s);
  }
  for (const a of list) {
    const div = document.createElement('div'); div.className = 'al'; div.textContent = ALARM[a] || a; al.append(div);
  }

  const box = $('th');
  box.replaceChildren();
  for (const [k, label, unit] of TH) {
    if (th[k] === undefined) continue;
    const a = document.createElement('span'); a.textContent = label;
    const b = document.createElement('span'); b.textContent = th[k] + ' ' + unit;
    box.append(a, b);
  }

  const up = d.uptime_s || 0;
  $('foot').textContent = 'Firmware ' + (d.fw_version || '?') + ' · mất gói ESP-NOW ' + num(d.espnow_loss_pct, ' %', 1)
    + ' · chạy được ' + Math.floor(up / 60) + ' phút ' + (up % 60) + ' giây';
  setButtons();
}

function setButtons() {
  const dead = !last;
  for (const b of document.querySelectorAll('.switch')) b.disabled = dead || cmdBusy;
  const pumping = !!(last && last.pump_state);
  $('pumpOn').disabled = dead || cmdBusy || pumping;
  $('pumpOff').disabled = dead || cmdBusy || !pumping;
  $('resume').disabled = dead || cmdBusy;
}

async function refresh() {
  if (busy) return;
  busy = true;
  try {
    const r = await getJson('/api/data');
    if (r.status !== 200) throw new Error('HTTP ' + r.status);
    last = r.body;
    render(last);
  } catch (e) {
    last = null;
    $('app').classList.add('stale');
    $('dCloud').className = 'dot bad';
    $('tCloud').textContent = 'Không liên lạc được Node M, đang thử lại…';
    setButtons();
  } finally { busy = false; }
}

async function command(url, okText) {
  if (cmdBusy) return;
  cmdBusy = true; setButtons();
  try {
    const r = await getJson(url);
    if (r.status === 200) note(okText, true);
    else note('Không thực hiện được: ' + (r.body.error || ('HTTP ' + r.status)), false);
  } catch (e) {
    note('Không gửi được lệnh: mất kết nối Node M', false);
  } finally {
    cmdBusy = false;
    await refresh();
  }
}

for (const b of document.querySelectorAll('.switch')) {
  b.addEventListener('click', () => {
    if (!last) return;
    const k = b.dataset.k, on = !last[k + '_state'];
    const names = {fan:'quạt', roof:'cửa mái', heater:'sưởi'};
    command('/api/climate?' + k + '=' + (on ? 1 : 0), (on ? 'Đã bật ' : 'Đã tắt ') + names[k]
      + (on ? ' (thiết bị có thể chờ vài giây để chống sụt nguồn)' : ''));
  });
}
$('pumpOn').addEventListener('click', () => {
  if (!last) return;
  const th = last.thresholds || {};
  const wet = typeof last.soil_moisture === 'number' && th.soil_target && last.soil_moisture >= th.soil_target;
  if (wet && !confirm('Đất đã đủ ẩm (' + last.soil_moisture + ' %). Vẫn tưới thêm 1 xung?')) return;
  command('/api/climate?pump=1', 'Đã bắt đầu 1 xung tưới');
});
$('pumpOff').addEventListener('click', () => command('/api/climate?pump=0', 'Đã dừng bơm'));
$('resume').addEventListener('click', () => command('/api/irrigation/resume', 'Đã cho tưới tự động lại'));

refresh();
setInterval(refresh, POLL_MS);
</script>
</body>
</html>
)rawliteral";
