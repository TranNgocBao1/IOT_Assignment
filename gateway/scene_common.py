"""scene_common.py — Phần dùng chung để vẽ cảnh nhà kính (gh_scene.py) trong giao diện gateway."""
from __future__ import annotations

import base64
from html import escape

_XMLNS = 'xmlns="http://www.w3.org/2000/svg"'
_BLADE = "M50 50 C43 35 48 9 61 10 C74 12 67 36 50 50 Z"
BLADE_ON, BLADE_OFF = "#2A9D8F", "#A9B7BC"

COMMON_CSS = """
.gw-badge{position:absolute;padding:9px 15px;border-radius:18px;background:#fff;box-shadow:0 4px 0 rgba(38,70,83,.15);display:flex;flex-direction:column}
.gw-badge b{font-size:34px;font-weight:900;line-height:1.05}
.gw-alarm{position:absolute;inset:0;border-radius:26px;pointer-events:none;border:6px solid #DC2626;background:rgba(220,38,38,.12);animation:gwalarm 1s ease-in-out infinite}
.gw-alarm span{position:absolute;left:50%;bottom:4%;transform:translateX(-50%);padding:7px 16px;border-radius:999px;background:#DC2626;color:#fff;font-size:15px;font-weight:900;letter-spacing:.5px;white-space:nowrap;box-shadow:0 3px 0 #991B1B}
@keyframes gwalarm{0%,100%{background:rgba(220,38,38,.08);border-color:rgba(220,38,38,.35)}50%{background:rgba(220,38,38,.42);border-color:#DC2626}}
@keyframes gwspin{to{transform:rotate(360deg)}}
"""


def svg_img(svg: str, cls: str, alt: str = "") -> str:
    """SVG -> <img> data-URI."""
    data = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f'<img class="{escape(cls)}" src="data:image/svg+xml;base64,{data}" alt="{escape(alt)}">'


def fan_svg(on: bool) -> str:
    blades = "".join(f'<path d="{_BLADE}" transform="rotate({a} 50 50)"/>' for a in (0, 120, 240))
    return (f'<svg {_XMLNS} viewBox="0 0 100 100">'
            f'<g fill="{BLADE_ON if on else BLADE_OFF}">{blades}</g>'
            '<circle cx="50" cy="50" r="8" fill="#264653"/>'
            '<circle cx="50" cy="50" r="3" fill="#FFF4E3"/></svg>')
