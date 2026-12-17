"""gh_scene.py — Cảnh "nhà kính" cho giao diện gateway (ui_app.py, chế độ nhà kính)."""
from __future__ import annotations

from html import escape

from greenhouse import soil_alarms
from scene_common import COMMON_CSS, _XMLNS, fan_svg, svg_img

# Đất dưới mức này là alarm Dry soil (cùng nguồn với chain glass-home)
DRY_SOIL_ALARM = next(b.raise_at for b in soil_alarms._BANDS if b.name == soil_alarms.DRY_SOIL)

# climate_zone -> (màu trời, chữ); khớp greenhouse.rules.climate_zone()
ZONES = {
    "cold": ("#CFE3F7", "Lạnh"),
    "hot": ("#FFCFB0", "Nóng"),
    "warm": ("#FFE7BF", "Ấm"),
    "dry": ("#F3E9C6", "Khô"),
    "humid": ("#D5E4EA", "Ẩm cao"),
    "normal": ("#CDEBFA", "Dễ chịu"),
    "no_temp": ("#DDE5E8", "Chưa có số đo"),
}
# mức đất -> màu đất trong chậu
SOIL_COLORS = {"dry": "#D9B98C", "low": "#B88A5A", "ok": "#7A5230", "wet": "#4E3320", "unknown": "#B8BEC2"}
HEATER_ON, HEATER_OFF = "#E4572E", "#A9B7BC"

GH_SCENE_CSS = COMMON_CSS + """
.gh-scene{position:relative;width:100%;max-width:600px;margin:0 auto;aspect-ratio:520/400}
.gh-scene>img{position:absolute}
.gh-scene>img.gh-base{inset:0;width:100%;height:100%}
.gh-scene>img.gh-fan{left:66%;top:46%;width:12%;height:15%}
.gh-fan.run{animation:gwspin .7s linear infinite}
.gh-scene>img.gh-heater{left:20.4%;top:75%;width:9.2%;height:auto}
.gh-scene>img.gh-drops{left:30.77%;top:58%;width:38.46%;height:auto}
.gh-scene .gw-badge{left:3%;top:4%}
@media (prefers-reduced-motion:reduce){.gh-scene *{animation:none!important}.gh-scene .gw-alarm{background:rgba(220,38,38,.3)}}
"""

_POTS_X = (190, 260, 330)   # khớp vị trí .gh-drops (giọt rơi trúng chậu)
_HEATER_STYLE = ("<style>.coil{animation:g 1.2s ease-in-out infinite alternate}"
                 "@keyframes g{from{opacity:.55}to{opacity:1}}"
                 "@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>")
_DROP_STYLE = ("<style>.d{animation:f 1s linear infinite}"
               "@keyframes f{0%{transform:translateY(0);opacity:0}20%{opacity:1}"
               "100%{transform:translateY(34px);opacity:0}}"
               "@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>")


def soil_level(soil, link, soil_dry: float = 35.0, soil_target: float = 60.0) -> str:
    """Độ ẩm đất -> dry (< DRY_SOIL_ALARM) / low (< soil_dry) / ok / wet (>= soil_target)"""
    if link is False or soil is None:
        return "unknown"
    try:
        value = float(soil)
    except (TypeError, ValueError):
        return "unknown"
    if value < DRY_SOIL_ALARM:
        return "dry"
    if value < soil_dry:
        return "low"
    if value >= soil_target:
        return "wet"
    return "ok"


def _roof(open_: bool) -> str:
    left = '<path d="M90 190 L260 96 L260 106 L100 194 Z" fill="#BFE3EC" stroke="#264653" stroke-width="5" stroke-linejoin="round"/>'
    if open_:   # tấm phải nâng lên quanh bản lề ở đỉnh, để lộ khe gió
        right = ('<path class="roof-open" d="M260 96 L410 40 L416 52 L260 106 Z" fill="#BFE3EC" '
                 'stroke="#264653" stroke-width="5" stroke-linejoin="round"/>'
                 '<path d="M300 120 q20 -14 40 0 M330 104 q20 -14 40 0" fill="none" stroke="#5BB5D8" '
                 'stroke-width="4" stroke-linecap="round"/>')
    else:
        right = ('<path class="roof-closed" d="M260 96 L430 190 L420 194 L260 106 Z" fill="#BFE3EC" '
                 'stroke="#264653" stroke-width="5" stroke-linejoin="round"/>')
    return left + right


def _pot(x: int, soil_color: str) -> str:
    return (f'<path d="M{x - 28} 300 h56 l-8 48 h-40 Z" fill="#E07A5F" stroke="#264653" stroke-width="4" stroke-linejoin="round"/>'
            f'<rect x="{x - 26}" y="298" width="52" height="10" rx="3" fill="{soil_color}"/>'
            f'<path d="M{x} 298 V266 M{x} 280 q-18 -4 -22 -20 q18 0 22 20 M{x} 272 q18 -6 22 -22 q-18 2 -22 22" '
            'fill="#6BBF59" stroke="#2F6B3A" stroke-width="3"/>')


def base_svg(zone: str, roof_open: bool, soil_lv: str) -> str:
    sky, _ = ZONES.get(zone, ZONES["no_temp"])
    soil_color = SOIL_COLORS.get(soil_lv, SOIL_COLORS["unknown"])
    pots = "".join(_pot(x, soil_color) for x in _POTS_X)
    return (
        f'<svg {_XMLNS} viewBox="0 0 520 400">'
        f'<rect width="520" height="400" rx="26" fill="{sky}"/>'
        '<rect y="350" width="520" height="50" fill="#9ED39A"/>'
        '<rect x="100" y="190" width="320" height="160" fill="#E8F6F8" fill-opacity=".75" '
        'stroke="#264653" stroke-width="5"/>'
        '<path d="M180 190 V350 M260 190 V350 M340 190 V350" stroke="#264653" stroke-width="3" opacity=".35"/>'
        f'{_roof(roof_open)}'
        '<path d="M140 228 H380" stroke="#5BB5D8" stroke-width="6" stroke-linecap="round"/>'
        f'{pots}</svg>'
    )


def heater_svg(on: bool) -> str:
    color = HEATER_ON if on else HEATER_OFF
    coil = "".join(f'<rect x="{8 + i * 14}" y="6" width="8" height="34" rx="4"/>' for i in range(5))
    return (f'<svg {_XMLNS} viewBox="0 0 84 48">{_HEATER_STYLE if on else ""}'
            '<rect x="2" y="2" width="80" height="42" rx="8" fill="#FFF4E3" stroke="#264653" stroke-width="4"/>'
            f'<g class="{"coil" if on else ""}" fill="{color}">{coil}</g></svg>')


def drops_svg() -> str:
    drops = "".join(
        f'<path class="d" style="animation-delay:{d}s" d="M{x} 4 q5 8 0 12 q-5 -4 0 -12 Z" fill="#5BB5D8"/>'
        for x, d in ((22, 0), (44, .3), (99, .6), (121, .15), (176, .45), (198, .75)))
    return f'<svg {_XMLNS} viewBox="0 0 220 60">{_DROP_STYLE}{drops}</svg>'


def greenhouse_scene_html(*, zone: str, temp_text: str, soil_text: str, soil_lv: str,
                          roof: bool, fan: bool, heater: bool, pump: bool, critical: bool = False) -> str:
    """Cảnh hoàn chỉnh."""
    _, zone_txt = ZONES.get(zone, ZONES["no_temp"])
    base = svg_img(base_svg(zone, roof, soil_lv), "gh-base",
                   f"Nhà kính, mái {'mở' if roof else 'đóng'}")
    fan_img = svg_img(fan_svg(fan), "gh-fan run" if fan else "gh-fan", "quạt")
    heater_img = svg_img(heater_svg(heater), "gh-heater", "sưởi")
    drops = svg_img(drops_svg(), "gh-drops", "đang tưới") if pump else ""
    badge = (f'<div class="gw-badge"><span class="gw-muted" style="font-size:12px">Trong nhà kính</span>'
             f'<b>{escape(temp_text)}</b>'
             f'<span style="font-size:14px;font-weight:800">{escape(zone_txt)} · đất {escape(soil_text)}</span></div>')
    flash = ('<div class="gw-alarm" role="alert"><span>CẢNH BÁO NHÀ KÍNH</span></div>' if critical else "")
    return f'<div class="gh-scene">{base}{heater_img}{fan_img}{drops}{badge}{flash}</div>'
