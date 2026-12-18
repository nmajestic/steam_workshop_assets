#!/usr/bin/env python3
"""Generate and verify Direction A + Logo A Steam Workshop assets for Tide.

Uses Python 3 stdlib and /usr/bin/rsvg-convert (no Pillow). Intermediate SVGs live
inside a TemporaryDirectory so no stray .svg files are left in the repository.

Usage:
  python3 scripts/generate_tide.py          # render all 12 Tide assets and verify
  python3 scripts/generate_tide.py --check  # verify existing assets without rendering
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import math
from pathlib import Path
import tempfile

from workshop_common import (
    AssetSpec,
    BANNER_BORDER,
    BANNER_H,
    BANNER_W,
    DARK_BG,
    DARK_INK,
    DARK_MUTED,
    DARK_PANEL,
    DARK_SUB,
    ICON_SIZE,
    MONO,
    PREVIEW_H,
    PREVIEW_MAX_BYTES,
    PREVIEW_W,
    REPO_ROOT,
    SANS,
    SHARED_DIR,
    THUMB_SIZE,
    banner_border_rect,
    banner_clip_def,
    build_mod_icon_svg,
    check_assets,
    esc,
    pill_row_svg,
    render_svg,
    sample_grid,
    topo_contour_layers,
)

TIDE_DIR = REPO_ROOT / "tide"
TIDE_BLUE = "#1769FF"
TIDE_CYAN = "#38BDF8"
TIDE_BRIGHT = "#60A5FA"


@dataclass(frozen=True)
class TideSectionSpec:
    key: str
    title: str
    u_offset: float
    dam_x: float
    crest_y: float

    def __post_init__(self) -> None:
        if not (0.0 <= self.u_offset <= 1.0):
            raise ValueError(f"{self.key}: u_offset {self.u_offset} outside 0..1")
        if not (1400.0 <= self.dam_x <= 2060.0):
            raise ValueError(f"{self.key}: dam_x {self.dam_x} outside 1400..2060")
        if not (80.0 <= self.crest_y <= 300.0):
            raise ValueError(f"{self.key}: crest_y {self.crest_y} outside 80..300")


SECTIONS: tuple[TideSectionSpec, ...] = (
    TideSectionSpec("Overview", "Overview", 0.00, 1730, 152),
    TideSectionSpec("Features", "Features", 0.16, 1620, 174),
    TideSectionSpec("Installation", "Installation", 0.31, 1810, 146),
    TideSectionSpec("Compatibility", "Compatibility", 0.45, 1680, 168),
    TideSectionSpec("FAQ", "FAQ", 0.60, 1790, 188),
    TideSectionSpec("OtherMods", "Other Mods", 0.74, 1640, 156),
    TideSectionSpec("Development", "Development", 0.88, 1750, 166),
    TideSectionSpec("Credits", "Credits", 0.96, 1840, 176),
)

ASSET_SPECS: tuple[AssetSpec, ...] = (
    AssetSpec(TIDE_DIR / "Preview.png", PREVIEW_W, PREVIEW_H, max_bytes=PREVIEW_MAX_BYTES),
    AssetSpec(TIDE_DIR / "Thumbnail.png", THUMB_SIZE, THUMB_SIZE),
    AssetSpec(
        TIDE_DIR / "ModIcon.png",
        ICON_SIZE,
        ICON_SIZE,
        require_rgba=True,
        rounded_corners=True,
    ),
    *(
        AssetSpec(
            TIDE_DIR / f"SectionHeader{spec.key}.png",
            BANNER_W,
            BANNER_H,
            require_rgba=True,
            rounded_corners=True,
        )
        for spec in SECTIONS
    ),
    AssetSpec(
        SHARED_DIR / "CardTide.png",
        BANNER_W,
        BANNER_H,
        require_rgba=True,
        rounded_corners=True,
    ),
)


def tide_logo_a(x: float, y: float, size: float) -> str:
    """Grid Flow Channel mark: 3x3 tile grammar with cobalt-cyan S-river."""
    colors = (
        (TIDE_BLUE, TIDE_BLUE, "#202733"),
        ("#2C3546", TIDE_CYAN, "#202733"),
        ("#202733", TIDE_BLUE, TIDE_BLUE),
    )
    tile, gap, start, rx = 58, 11, 30, 10
    rects: list[str] = []
    for r in range(3):
        for c in range(3):
            tx = start + c * (tile + gap)
            ty = start + r * (tile + gap)
            rects.append(
                f'<rect x="{tx}" y="{ty}" width="{tile}" height="{tile}" '
                f'rx="{rx}" fill="{colors[r][c]}"/>'
            )
    flow = (
        '<path d="M44,59 H108 Q128,59 128,79 V177 Q128,197 148,197 H202" '
        'fill="none" stroke="#E0F2FE" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>'
        '<polygon points="196,179 218,197 196,215" fill="#E0F2FE"/>'
    )
    scale = size / 256.0
    return (
        f'<g transform="translate({x:.2f},{y:.2f}) scale({scale:.5f})">'
        + "".join(rects)
        + flow
        + "</g>"
    )


def _preview_valley_height(u: float, v: float) -> float:
    m1 = 0.72 * math.exp(-(((u - 0.82) / 0.30) ** 2 + ((v - 0.16) / 0.28) ** 2))
    m2 = 0.56 * math.exp(-(((u - 0.20) / 0.28) ** 2 + ((v - 0.84) / 0.26) ** 2))
    m3 = 0.34 * math.exp(-(((u - 0.52) / 0.22) ** 2 + ((v - 0.08) / 0.20) ** 2))
    ridge = 0.06 * math.sin(u * 12.0 + v * 6.0) + 0.04 * math.cos(u * 18.0 - v * 10.0)
    rv = 0.22 + 0.62 * u + 0.08 * math.sin(u * 6.2 - 0.4)
    gorge = 0.36 * math.exp(-(((v - rv) / 0.11) ** 2))
    return 0.30 + m1 + m2 + m3 + ridge - gorge


def _periodic_massif(u: float, center_u: float, sigma_u: float, v_term: float) -> float:
    du = ((u % 1.0) - center_u + 0.5) % 1.0 - 0.5
    return sum(math.exp(-(((du + k) / sigma_u) ** 2 + v_term)) for k in (-1, 0, 1))


def _banner_valley_height(u: float, v: float) -> float:
    m1 = 0.65 * _periodic_massif(u, 0.60, 0.22, ((v - 0.16) / 0.60) ** 2)
    m2 = 0.52 * _periodic_massif(u, 0.22, 0.24, ((v - 0.88) / 0.58) ** 2)
    ridge = 0.08 * math.sin(u * 14.0 + v * 3.8) + 0.05 * math.cos(u * 23.0 - v * 5.2)
    rv = 0.50 + 0.22 * math.sin(u * 7.8 + 0.4)
    gorge = 0.26 * math.exp(-(((v - rv) / 0.20) ** 2))
    return 0.28 + m1 + m2 + ridge - gorge


def _card_valley_height(u: float, v: float) -> float:
    m1 = 0.65 * math.exp(-(((u - 0.60) / 0.22) ** 2 + ((v - 0.16) / 0.60) ** 2))
    m2 = 0.52 * math.exp(-(((u - 0.22) / 0.24) ** 2 + ((v - 0.88) / 0.58) ** 2))
    ridge = 0.08 * math.sin(u * 14.0 + v * 3.8) + 0.05 * math.cos(u * 23.0 - v * 5.2)
    rv = 0.50 + 0.22 * math.sin(u * 7.8 + 0.4)
    gorge = 0.26 * math.exp(-(((v - rv) / 0.20) ** 2))
    return 0.28 + m1 + m2 + ridge - gorge


def build_preview_svg() -> str:
    mark_group = tide_logo_a(57, 144, 98)
    pills = pill_row_svg(
        70,
        506,
        (
            ("GPU FLUID SIM", "#161B23", "#2A3342", "#D4DCE8"),
            ("DAMS & CANALS", "#161B23", "#2A3342", "#D4DCE8"),
            ("2.6 KW HYDRO", "#0F1E3A", TIDE_BLUE, TIDE_BRIGHT),
        ),
        gap=10,
    )

    px, py, pw, ph = 508, 60, 712, 600
    grid = sample_grid(_preview_valley_height, 96, 80)
    levels = [0.16 + i * 0.085 for i in range(10)]
    contours = topo_contour_layers(
        grid,
        px,
        py,
        pw,
        ph,
        levels,
        minor_color="#1E2736",
        index_color="#2D3A4F",
        minor_w=1.0,
        index_w=1.5,
        index_every=3,
        minor_op=0.80,
        index_op=0.92,
    )

    river_d = (
        f"M{px - 20},{py + 128} "
        f"C{px + 120},{py + 150} {px + 190},{py + 260} {px + 338},{py + 296} "
        f"C{px + 470},{py + 328} {px + 560},{py + 448} {px + 735},{py + 480}"
    )
    res_d = (
        f"M{px - 20},{py + 72} C{px + 115},{py + 88} {px + 225},{py + 168} {px + 338},{py + 234} "
        f"L{px + 294},{py + 318} C{px + 178},{py + 286} {px + 86},{py + 238} {px - 20},{py + 192} Z"
    )
    canal_d = (
        f"M{px + 254},{py + 286} L{px + 254},{py + 448} "
        f"L{px + 424},{py + 448} L{px + 424},{py + 470}"
    )

    crops: list[str] = []
    for r in range(3):
        for c in range(4):
            cx = px + 392 + c * 28
            cy = py + 470 + r * 24
            crops.append(
                f'<rect x="{cx}" y="{cy}" width="22" height="18" rx="3" '
                f'fill="#143A30" stroke="#22C55E" stroke-width="1" opacity="0.88"/>'
            )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{PREVIEW_W}" height="{PREVIEW_H}" viewBox="0 0 {PREVIEW_W} {PREVIEW_H}">
  <defs>
    <clipPath id="ta-panel-clip">
      <rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="14" ry="14"/>
    </clipPath>
    <radialGradient id="ta-ambient" cx="50%" cy="50%" r="55%">
      <stop offset="0%" stop-color="{TIDE_BLUE}" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="{TIDE_BLUE}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="ta-cyan-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{TIDE_CYAN}" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="{TIDE_CYAN}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="ta-res-fill" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0E347E" stop-opacity="0.92"/>
      <stop offset="100%" stop-color="#1769FF" stop-opacity="0.96"/>
    </linearGradient>
    <pattern id="ta-grid" width="44.5" height="44.5" patternUnits="userSpaceOnUse">
      <path d="M 44.5 0 L 0 0 0 44.5" fill="none" stroke="#18202D" stroke-width="1"/>
    </pattern>
  </defs>

  <rect width="{PREVIEW_W}" height="{PREVIEW_H}" fill="{DARK_BG}"/>
  <ellipse cx="850" cy="360" rx="380" ry="260" fill="url(#ta-ambient)"/>

  <g clip-path="url(#ta-panel-clip)">
    <rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="{DARK_PANEL}"/>
    {contours}
    <rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="url(#ta-grid)" opacity="0.65"/>

    <path d="{res_d}" fill="url(#ta-res-fill)"/>
    <path d="{res_d}" fill="none" stroke="{TIDE_CYAN}" stroke-width="2" opacity="0.55"/>

    <path d="{river_d}" fill="none" stroke="#0F3B91" stroke-width="62" stroke-linecap="round" opacity="0.86"/>
    <path d="{river_d}" fill="none" stroke="{TIDE_BLUE}" stroke-width="38" stroke-linecap="round" opacity="0.94"/>
    <path d="{river_d}" fill="none" stroke="{TIDE_CYAN}" stroke-width="12" stroke-linecap="round" opacity="0.65"/>
    <path d="{river_d}" fill="none" stroke="#E0F2FE" stroke-width="2" stroke-dasharray="14 26" opacity="0.82"/>

    <path d="{canal_d}" fill="none" stroke="#0F3B91" stroke-width="24" stroke-linejoin="round"/>
    <path d="{canal_d}" fill="none" stroke="{TIDE_CYAN}" stroke-width="10" stroke-linejoin="round" opacity="0.90"/>
    <path d="{canal_d}" fill="none" stroke="#E0F2FE" stroke-width="1.6" stroke-dasharray="8 14" stroke-linejoin="round" opacity="0.85"/>

    {"".join(crops)}
    <text x="{px + 444}" y="{py + 560}" text-anchor="middle" font-family="{MONO}" font-size="9" font-weight="600" fill="#4ADE80" letter-spacing="0.05em">WET SOIL +40%</text>

    <circle cx="{px + 332}" cy="{py + 448}" r="42" fill="url(#ta-cyan-glow)"/>
    <circle cx="{px + 332}" cy="{py + 448}" r="18" fill="#0D192E" stroke="{TIDE_CYAN}" stroke-width="2.2"/>
    <path d="M{px + 332},{py + 436} L{px + 332},{py + 460} M{px + 320},{py + 448} L{px + 344},{py + 448}" stroke="#E0F2FE" stroke-width="2.4" stroke-linecap="round"/>
    <rect x="{px + 278}" y="{py + 394}" width="108" height="22" rx="5" fill="#0B1322" stroke="{TIDE_CYAN}" stroke-width="1"/>
    <text x="{px + 332}" y="{py + 409}" text-anchor="middle" font-family="{MONO}" font-size="9.5" font-weight="600" fill="#E0F2FE">TURBINE 2.6 kW</text>

    <g transform="translate({px + 320},{py + 292}) rotate(-68)">
      <rect x="-78" y="-12" width="156" height="24" rx="4" fill="#334155" stroke="#94A3B8" stroke-width="1.8"/>
      <rect x="-56" y="-8" width="24" height="16" rx="2" fill="#1E293B"/>
      <rect x="-12" y="-8" width="24" height="16" rx="2" fill="{TIDE_CYAN}" opacity="0.6"/>
      <rect x="32" y="-8" width="24" height="16" rx="2" fill="#1E293B"/>
    </g>

    <rect x="{px + 356}" y="{py + 196}" width="136" height="26" rx="6" fill="#26180B" stroke="#F59A0B" stroke-width="1.2"/>
    <circle cx="{px + 372}" cy="{py + 209}" r="4" fill="#F59A0B"/>
    <text x="{px + 384}" y="{py + 213}" font-family="{MONO}" font-size="9.5" font-weight="600" fill="#FDE68A">DAM HEAD 82%</text>
    <line x1="{px + 356}" y1="{py + 220}" x2="{px + 332}" y2="{py + 266}" stroke="#F59A0B" stroke-width="1.2" stroke-dasharray="3 2"/>

    <rect x="{px + 18}" y="{py + 18}" width="258" height="28" rx="6" fill="#0B0E12" fill-opacity="0.90" stroke="#283548" stroke-width="1"/>
    <circle cx="{px + 34}" cy="{py + 32}" r="4.5" fill="{TIDE_CYAN}"/>
    <text x="{px + 46}" y="{py + 36}" font-family="{MONO}" font-size="10.5" font-weight="600" fill="{DARK_INK}" letter-spacing="0.06em">HYDROLOGY · VIRTUAL PIPE</text>

    <rect x="{px + 18}" y="{py + ph - 46}" width="320" height="28" rx="6" fill="#0B0E12" fill-opacity="0.90" stroke="#283548" stroke-width="1"/>
    <rect x="{px + 32}" y="{py + ph - 38}" width="12" height="12" rx="2" fill="{TIDE_BLUE}"/>
    <text x="{px + 50}" y="{py + ph - 28}" font-family="{MONO}" font-size="9.5" fill="#D5DCE6">DEEP</text>
    <rect x="{px + 102}" y="{py + ph - 38}" width="12" height="12" rx="2" fill="{TIDE_CYAN}"/>
    <text x="{px + 120}" y="{py + ph - 28}" font-family="{MONO}" font-size="9.5" fill="#D5DCE6">FLOW</text>
    <rect x="{px + 174}" y="{py + ph - 38}" width="12" height="12" rx="2" fill="#334155" stroke="#94A3B8" stroke-width="1"/>
    <text x="{px + 192}" y="{py + ph - 28}" font-family="{MONO}" font-size="9.5" fill="#9DA6B8">DAM / CANAL</text>
  </g>
  <rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="14" ry="14" fill="none" stroke="{BANNER_BORDER}" stroke-width="1.2"/>

  {mark_group}
  <text x="66" y="346" font-family="{SANS}" font-size="94" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">Tide</text>
  <text x="70" y="396" font-family="{SANS}" font-size="25" font-weight="400" fill="{DARK_SUB}">Water that flows and floods.</text>
  <text x="70" y="438" font-family="{SANS}" font-size="16" font-weight="400" fill="{DARK_MUTED}">Dig canals, dam surging rivers, and run</text>
  <text x="70" y="462" font-family="{SANS}" font-size="16" font-weight="400" fill="{DARK_MUTED}">hydro turbines on GPU-simulated water.</text>
  {pills}
</svg>"""


def build_thumbnail_svg() -> str:
    w = h = THUMB_SIZE
    grid = sample_grid(_preview_valley_height, 70, 70, u0=0.18, u1=1.0, v0=0.08, v1=0.96)
    levels = [0.18 + i * 0.09 for i in range(9)]
    contours = topo_contour_layers(
        grid,
        0,
        0,
        w,
        h,
        levels,
        minor_color="#1E2736",
        index_color="#2C3A4E",
        minor_w=1.2,
        index_w=1.8,
        index_every=3,
        minor_op=0.80,
        index_op=0.90,
    )

    river_d = "M138,530 C215,436 275,372 356,314 C418,270 468,246 532,224"
    canal_d = "M304,354 L304,412 L462,412 L462,528"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <radialGradient id="t-th-tl" cx="20%" cy="18%" r="68%">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="0.96"/>
      <stop offset="56%" stop-color="{DARK_BG}" stop-opacity="0.84"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="t-th-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{TIDE_BLUE}" stop-opacity="0.34"/>
      <stop offset="55%" stop-color="{TIDE_CYAN}" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="{TIDE_BLUE}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="t-th-turb-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{TIDE_CYAN}" stop-opacity="0.46"/>
      <stop offset="100%" stop-color="{TIDE_CYAN}" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <rect width="{w}" height="{h}" fill="{DARK_BG}"/>
  {contours}
  <ellipse cx="356" cy="364" rx="224" ry="196" fill="url(#t-th-glow)"/>

  <path d="{river_d}" fill="none" stroke="#0F3B91" stroke-width="64" stroke-linecap="round" opacity="0.86"/>
  <path d="{canal_d}" fill="none" stroke="#0F3B91" stroke-width="24" stroke-linejoin="round" stroke-linecap="round"/>
  <path d="{river_d}" fill="none" stroke="{TIDE_BLUE}" stroke-width="38" stroke-linecap="round" opacity="0.95"/>
  <path d="{river_d}" fill="none" stroke="{TIDE_CYAN}" stroke-width="12" stroke-linecap="round" opacity="0.72"/>
  <path d="{canal_d}" fill="none" stroke="{TIDE_CYAN}" stroke-width="10" stroke-linejoin="round" stroke-linecap="round" opacity="0.92"/>
  <path d="{river_d}" fill="none" stroke="#E0F2FE" stroke-width="2.4" stroke-dasharray="14 22" stroke-linecap="round" opacity="0.86"/>
  <path d="M304,370 L304,412 L462,412 L462,528" fill="none" stroke="#E0F2FE" stroke-width="1.8" stroke-dasharray="8 14" stroke-linejoin="round" opacity="0.88"/>

  <g transform="translate(356,314) rotate(-35.5)">
    <rect x="-11" y="-48" width="22" height="96" rx="4" fill="#334155" stroke="#94A3B8" stroke-width="2"/>
    <rect x="-7" y="-36" width="14" height="18" rx="2" fill="#1E293B"/>
    <rect x="-7" y="-9" width="14" height="18" rx="2" fill="{TIDE_CYAN}" opacity="0.65"/>
    <rect x="-7" y="18" width="14" height="18" rx="2" fill="#1E293B"/>
  </g>

  <circle cx="398" cy="412" r="46" fill="url(#t-th-turb-glow)"/>
  <circle cx="398" cy="412" r="20" fill="#0D192E" stroke="{TIDE_CYAN}" stroke-width="2.6"/>
  <path d="M398,399 L398,425 M385,412 L411,412" stroke="#E0F2FE" stroke-width="2.6" stroke-linecap="round"/>
  <circle cx="398" cy="412" r="4" fill="{TIDE_CYAN}"/>

  <rect width="{w}" height="{h}" fill="url(#t-th-tl)"/>
  {tide_logo_a(28, 28, 104)}
  <text x="38" y="206" font-family="{SANS}" font-size="76" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">Tide</text>
  <rect x="42" y="228" width="48" height="5" rx="2.5" fill="{TIDE_CYAN}"/>
  <text x="42" y="262" font-family="{MONO}" font-size="16" font-weight="600" fill="{DARK_SUB}" letter-spacing="0.06em">GPU FLUID SIM</text>
  <rect x="1" y="1" width="510" height="510" fill="none" stroke="#26303E" stroke-width="2"/>
</svg>"""


def build_section_header_svg(spec: TideSectionSpec) -> str:
    grid = sample_grid(
        _banner_valley_height,
        120,
        26,
        u0=spec.u_offset,
        u1=1.0 + spec.u_offset,
        v0=0.0,
        v1=1.0,
    )
    contours = topo_contour_layers(
        grid,
        980,
        0,
        BANNER_W - 980,
        BANNER_H,
        [0.24 + i * 0.088 for i in range(8)],
        minor_color="#1D2634",
        index_color="#2C3A4E",
        minor_w=1.5,
        index_w=2.3,
        index_every=3,
    )

    phase = spec.u_offset * math.tau
    y_start = 254.0 + 24.0 * math.sin(phase)
    y_end = 210.0 + 28.0 * math.sin(phase + 0.9)
    slope = 0.17 + 0.07 * math.sin(phase + 0.4)
    dam_deg = math.degrees(math.atan(slope))

    h_in = 220.0
    h_out = 230.0
    c1x, c1y = 1300.0, y_start + 16.0
    c2x, c2y = spec.dam_x - h_in, spec.crest_y - h_in * slope
    c3x, c3y = spec.dam_x + h_out, spec.crest_y + h_out * slope
    c4x, c4y = 2200.0, y_end + 52.0
    river_d = (
        f"M1060,{y_start:.1f} "
        f"C{c1x:.1f},{c1y:.1f} {c2x:.1f},{c2y:.1f} {spec.dam_x:.1f},{spec.crest_y:.1f} "
        f"C{c3x:.1f},{c3y:.1f} {c4x:.1f},{c4y:.1f} 2560,{y_end:.1f}"
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{BANNER_W}" height="{BANNER_H}" viewBox="0 0 {BANNER_W} {BANNER_H}">
  <defs>
    {banner_clip_def()}
    <linearGradient id="t-hdr-fade" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="74%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="t-hdr-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{TIDE_BLUE}" stop-opacity="0.30"/>
      <stop offset="100%" stop-color="{TIDE_BLUE}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="t-hdr-halo" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="0.96"/>
      <stop offset="70%" stop-color="{DARK_BG}" stop-opacity="0.88"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <g clip-path="url(#banner-clip)">
    <rect width="{BANNER_W}" height="{BANNER_H}" fill="{DARK_BG}"/>
    <ellipse cx="{spec.dam_x:.1f}" cy="192" rx="460" ry="200" fill="url(#t-hdr-glow)"/>
    {contours}
    <path d="{river_d}" fill="none" stroke="#0F3B91" stroke-width="92" stroke-linecap="round" opacity="0.82"/>
    <path d="{river_d}" fill="none" stroke="{TIDE_BLUE}" stroke-width="54" stroke-linecap="round" opacity="0.92"/>
    <path d="{river_d}" fill="none" stroke="{TIDE_CYAN}" stroke-width="16" stroke-linecap="round" opacity="0.68"/>
    <path d="{river_d}" fill="none" stroke="#E0F2FE" stroke-width="3" stroke-dasharray="20 34" opacity="0.84"/>
    <g transform="translate({spec.dam_x:.1f},{spec.crest_y:.1f}) rotate({dam_deg:.1f})">
      <rect x="-16" y="-68" width="32" height="136" rx="5" fill="#334155" stroke="#94A3B8" stroke-width="2.5"/>
      <rect x="-10" y="-50" width="20" height="24" rx="2.5" fill="#1E293B"/>
      <rect x="-10" y="-12" width="20" height="24" rx="2.5" fill="{TIDE_CYAN}" opacity="0.65"/>
      <rect x="-10" y="26" width="20" height="24" rx="2.5" fill="#1E293B"/>
    </g>
    <rect x="0" y="0" width="1380" height="{BANNER_H}" fill="url(#t-hdr-fade)"/>
    <rect x="108" y="136" width="8" height="106" rx="4" fill="{TIDE_CYAN}"/>
    <text x="148" y="232" font-family="{SANS}" font-size="119" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">{esc(spec.title)}</text>
    <circle cx="2294" cy="192" r="130" fill="url(#t-hdr-halo)"/>
    {tide_logo_a(2196, 94, 196)}
  </g>
  {banner_border_rect()}
</svg>"""


def build_card_svg() -> str:
    grid = sample_grid(_card_valley_height, 100, 26)
    contours = topo_contour_layers(
        grid,
        1408,
        0,
        BANNER_W - 1408,
        BANNER_H,
        [0.24 + i * 0.088 for i in range(8)],
        minor_color="#1D2634",
        index_color="#2C3A4E",
        minor_w=1.4,
        index_w=2.1,
        index_every=3,
    )
    river_d = "M1480,264 C1680,276 1840,126 2080,152 C2260,172 2400,262 2560,214"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{BANNER_W}" height="{BANNER_H}" viewBox="0 0 {BANNER_W} {BANNER_H}">
  <defs>
    {banner_clip_def()}
    <linearGradient id="cta-fade" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="48%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="cta-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{TIDE_BLUE}" stop-opacity="0.30"/>
      <stop offset="100%" stop-color="{TIDE_BLUE}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <g clip-path="url(#banner-clip)">
    <rect width="{BANNER_W}" height="{BANNER_H}" fill="{DARK_BG}"/>
    <ellipse cx="2040" cy="192" rx="400" ry="220" fill="url(#cta-glow)"/>
    {contours}
    <path d="{river_d}" fill="none" stroke="#0F3B91" stroke-width="88" stroke-linecap="round" opacity="0.82"/>
    <path d="{river_d}" fill="none" stroke="{TIDE_BLUE}" stroke-width="52" stroke-linecap="round" opacity="0.92"/>
    <path d="{river_d}" fill="none" stroke="{TIDE_CYAN}" stroke-width="15" stroke-linecap="round" opacity="0.72"/>
    <path d="{river_d}" fill="none" stroke="#E0F2FE" stroke-width="3" stroke-dasharray="18 30" opacity="0.85"/>
    <g transform="translate(2068,150) rotate(12)">
      <rect x="-15" y="-64" width="30" height="128" rx="4" fill="#334155" stroke="#94A3B8" stroke-width="2.5"/>
    </g>
    <rect x="1408" y="0" width="540" height="{BANNER_H}" fill="url(#cta-fade)"/>
    {tide_logo_a(163, 56, 272)}
    <text x="580" y="188" font-family="{SANS}" font-size="105" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">Tide</text>
    <text x="584" y="276" font-family="{SANS}" font-size="59" font-weight="400" fill="{DARK_SUB}" letter-spacing="0.01em">Water that flows and floods</text>
  </g>
  {banner_border_rect(BANNER_BORDER)}
</svg>"""


def generate_all() -> None:
    with tempfile.TemporaryDirectory(prefix="tide_svg_") as tmp:
        tmp_dir = Path(tmp)
        render_svg(
            build_mod_icon_svg("", tide_logo_a(0, 0, ICON_SIZE)),
            TIDE_DIR / "ModIcon.png",
            ICON_SIZE,
            ICON_SIZE,
            tmp_dir,
        )
        render_svg(
            build_preview_svg(),
            TIDE_DIR / "Preview.png",
            PREVIEW_W,
            PREVIEW_H,
            tmp_dir,
        )
        render_svg(
            build_thumbnail_svg(),
            TIDE_DIR / "Thumbnail.png",
            THUMB_SIZE,
            THUMB_SIZE,
            tmp_dir,
        )
        for spec in SECTIONS:
            render_svg(
                build_section_header_svg(spec),
                TIDE_DIR / f"SectionHeader{spec.key}.png",
                BANNER_W,
                BANNER_H,
                tmp_dir,
            )
        render_svg(
            build_card_svg(),
            SHARED_DIR / "CardTide.png",
            BANNER_W,
            BANNER_H,
            tmp_dir,
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate and verify Direction A Steam Workshop assets for Tide."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify all 12 generated Tide assets without re-rendering.",
    )
    args = parser.parse_args()

    if not args.check:
        generate_all()
    return 0 if check_assets(ASSET_SPECS, "Tide") else 1


if __name__ == "__main__":
    raise SystemExit(main())
