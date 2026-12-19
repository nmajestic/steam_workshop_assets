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
    meta_line_svg,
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


_PREVIEW_UP_SEG: tuple[tuple[float, float], ...] = (
    (370.0, -30.0),
    (455.0, 96.0),
    (660.0, 214.0),
    (825.0, 295.0),
)
_PREVIEW_DN_SEG: tuple[tuple[float, float], ...] = (
    (825.0, 295.0),
    (990.0, 376.0),
    (1145.0, 444.0),
    (1310.0, 495.0),
)


def _cubic_pt_tan(
    seg: tuple[tuple[float, float], ...], t: float
) -> tuple[float, float, float, float]:
    p0, p1, p2, p3 = seg
    mt = 1.0 - t
    mt2 = mt * mt
    t2 = t * t
    x = mt2 * mt * p0[0] + 3.0 * mt2 * t * p1[0] + 3.0 * mt * t2 * p2[0] + t2 * t * p3[0]
    y = mt2 * mt * p0[1] + 3.0 * mt2 * t * p1[1] + 3.0 * mt * t2 * p2[1] + t2 * t * p3[1]
    dx = (
        3.0 * mt2 * (p1[0] - p0[0])
        + 6.0 * mt * t * (p2[0] - p1[0])
        + 3.0 * t2 * (p3[0] - p2[0])
    )
    dy = (
        3.0 * mt2 * (p1[1] - p0[1])
        + 6.0 * mt * t * (p2[1] - p1[1])
        + 3.0 * t2 * (p3[1] - p2[1])
    )
    return x, y, dx, dy


def _make_preview_plate_height():
    samples: list[tuple[float, float, float]] = []
    for i in range(13):
        t = i / 12.0
        rx, ry, _, _ = _cubic_pt_tan(_PREVIEW_UP_SEG, t)
        rw = 108.0 + 52.0 * (t**1.3)
        samples.append((rx, ry, rw))
    for i in range(1, 13):
        t = i / 12.0
        rx, ry, _, _ = _cubic_pt_tan(_PREVIEW_DN_SEG, t)
        rw = 96.0
        samples.append((rx, ry, rw))

    def height(u: float, v: float) -> float:
        px = u * PREVIEW_W
        py = v * PREVIEW_H
        min_d2 = 1e9
        for rx, ry, rw in samples:
            dx = (px - rx) / rw
            dy = (py - ry) / rw
            d2 = dx * dx + dy * dy
            if d2 < min_d2:
                min_d2 = d2
        m1 = 0.68 * math.exp(-(((u - 0.88) / 0.25) ** 2 + ((v - 0.10) / 0.28) ** 2))
        m2 = 0.56 * math.exp(-(((u - 0.16) / 0.26) ** 2 + ((v - 0.64) / 0.30) ** 2))
        m3 = 0.34 * math.exp(-(((u - 0.54) / 0.20) ** 2 + ((v - 0.02) / 0.18) ** 2))
        m4 = 0.32 * math.exp(-(((u - 0.94) / 0.22) ** 2 + ((v - 0.94) / 0.22) ** 2))
        ridge = 0.045 * math.sin(u * 13.0 + v * 6.5) + 0.030 * math.cos(
            u * 19.0 - v * 9.5
        )
        gorge = 0.44 * math.exp(-min_d2)
        return 0.34 + m1 + m2 + m3 + m4 + ridge - gorge

    return height


def _reservoir_paths() -> tuple[str, list[str]]:
    """Build impounded reservoir polygon and concentric bathymetry stroke paths."""
    steps = 28
    north_pts: list[tuple[float, float]] = []
    south_pts: list[tuple[float, float]] = []
    center_pts: list[tuple[float, float]] = []
    normals: list[tuple[float, float]] = []
    widths_n: list[float] = []
    widths_s: list[float] = []

    for i in range(steps + 1):
        t = i / steps
        x, y, dx, dy = _cubic_pt_tan(_PREVIEW_UP_SEG, t)
        ln = math.hypot(dx, dy)
        nx, ny = dy / ln, -dx / ln
        # Swell smoothly into impounded headwater basin behind the masonry dam
        basin = math.sin(min(1.0, t) * math.pi * 0.5) ** 1.25
        belly = math.sin(t * math.pi) ** 1.4
        wn = 46.0 + 38.0 * basin + 10.0 * belly
        ws = 46.0 + 40.0 * basin + 18.0 * belly
        center_pts.append((x, y))
        normals.append((nx, ny))
        widths_n.append(wn)
        widths_s.append(ws)
        north_pts.append((x + nx * wn, y + ny * wn))
        south_pts.append((x - nx * ws, y - ny * ws))

    outline = north_pts + list(reversed(south_pts))
    res_d = (
        f"M{outline[0][0]:.1f},{outline[0][1]:.1f} "
        + " ".join(f"L{px:.1f},{py:.1f}" for px, py in outline[1:])
        + " Z"
    )

    bathy_paths: list[str] = []
    for scale in (0.80, 0.58, 0.36):
        n_ring: list[tuple[float, float]] = []
        s_ring: list[tuple[float, float]] = []
        for i in range(steps):
            cx, cy = center_pts[i]
            nx, ny = normals[i]
            n_ring.append((cx + nx * widths_n[i] * scale, cy + ny * widths_n[i] * scale))
            s_ring.append((cx - nx * widths_s[i] * scale, cy - ny * widths_s[i] * scale))
        for ring in (n_ring, s_ring):
            bathy_paths.append(
                f"M{ring[0][0]:.1f},{ring[0][1]:.1f} "
                + " ".join(f"L{px:.1f},{py:.1f}" for px, py in ring[1:])
            )
    return res_d, bathy_paths


def _offset_curve_path(
    seg: tuple[tuple[float, float], ...],
    offset: float,
    t0: float = 0.0,
    t1: float = 1.0,
    steps: int = 24,
) -> str:
    pts: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = t0 + (t1 - t0) * (i / steps)
        x, y, dx, dy = _cubic_pt_tan(seg, t)
        ln = math.hypot(dx, dy)
        nx, ny = dy / ln, -dx / ln
        pts.append((x + nx * offset, y + ny * offset))
    return (
        f"M{pts[0][0]:.1f},{pts[0][1]:.1f} "
        + " ".join(f"L{px:.1f},{py:.1f}" for px, py in pts[1:])
    )


def _chevron_svg(
    x: float,
    y: float,
    deg: float,
    *,
    size: float = 5.5,
    stroke: str = "#E0F2FE",
    sw: float = 1.6,
    opacity: float = 0.84,
) -> str:
    return (
        f'<g transform="translate({x:.1f},{y:.1f}) rotate({deg:.1f})" opacity="{opacity:.2f}">'
        f'<path d="M{-size:.1f},{-size * 0.72:.1f} L{size * 0.6:.1f},0 L{-size:.1f},{size * 0.72:.1f}" '
        f'fill="none" stroke="{stroke}" stroke-width="{sw:.1f}" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
        f"</g>"
    )


def build_preview_svg() -> str:
    ground = "#09101B"
    grid = sample_grid(_make_preview_plate_height(), 150, 84)
    levels = [0.06 + i * 0.072 for i in range(13)]
    contours = topo_contour_layers(
        grid,
        0,
        0,
        PREVIEW_W,
        PREVIEW_H,
        levels,
        minor_color="#142135",
        index_color="#213654",
        minor_w=1.0,
        index_w=1.55,
        index_every=3,
        minor_op=0.82,
        index_op=0.92,
    )

    p0, c1, c2, p_dam = _PREVIEW_UP_SEG
    _, c3, c4, p3 = _PREVIEW_DN_SEG
    up_river_d = (
        f"M{p0[0]:.1f},{p0[1]:.1f} "
        f"C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p_dam[0]:.1f},{p_dam[1]:.1f}"
    )
    dn_river_d = (
        f"M{p_dam[0]:.1f},{p_dam[1]:.1f} "
        f"C{c3[0]:.1f},{c3[1]:.1f} {c4[0]:.1f},{c4[1]:.1f} {p3[0]:.1f},{p3[1]:.1f}"
    )
    full_river_d = (
        f"{up_river_d} "
        f"C{c3[0]:.1f},{c3[1]:.1f} {c4[0]:.1f},{c4[1]:.1f} {p3[0]:.1f},{p3[1]:.1f}"
    )

    res_d, bathy_paths = _reservoir_paths()
    bathy_svg = "\n    ".join(
        f'<path d="{d}" fill="none" stroke="{TIDE_CYAN}" stroke-width="1" opacity="{op:.2f}"/>'
        for d, op in zip(bathy_paths, (0.26, 0.26, 0.19, 0.19, 0.14, 0.14))
    )

    # Parallel flanking velocity streamlines (clean separation from center chevrons)
    streamlines = "\n  ".join(
        (
            f'<path d="{_offset_curve_path(_PREVIEW_UP_SEG, 14.0, 0.02, 0.94)}" fill="none" stroke="#E0F2FE" stroke-width="1.3" stroke-dasharray="20 34" opacity="0.48"/>',
            f'<path d="{_offset_curve_path(_PREVIEW_UP_SEG, -14.0, 0.04, 0.94)}" fill="none" stroke="#E0F2FE" stroke-width="1.3" stroke-dasharray="18 38" stroke-dashoffset="16" opacity="0.44"/>',
            f'<path d="{_offset_curve_path(_PREVIEW_DN_SEG, 11.5, 0.16, 0.99)}" fill="none" stroke="#E0F2FE" stroke-width="1.3" stroke-dasharray="22 30" opacity="0.52"/>',
            f'<path d="{_offset_curve_path(_PREVIEW_DN_SEG, -11.5, 0.16, 0.99)}" fill="none" stroke="#E0F2FE" stroke-width="1.3" stroke-dasharray="18 32" stroke-dashoffset="14" opacity="0.48"/>',
        )
    )

    _, _, dam_dx, dam_dy = _cubic_pt_tan(_PREVIEW_UP_SEG, 1.0)
    dam_deg = math.degrees(math.atan2(dam_dy, dam_dx))

    # Directional current chevrons along upstream & downstream river centerlines
    chevrons: list[str] = []
    for t in (0.14, 0.30, 0.46, 0.62, 0.78):
        cx, cy, dx, dy = _cubic_pt_tan(_PREVIEW_UP_SEG, t)
        chevrons.append(
            _chevron_svg(cx, cy, math.degrees(math.atan2(dy, dx)), size=6.2, sw=1.8, opacity=0.90)
        )
    for t in (0.26, 0.44, 0.62, 0.80, 0.95):
        cx, cy, dx, dy = _cubic_pt_tan(_PREVIEW_DN_SEG, t)
        chevrons.append(
            _chevron_svg(cx, cy, math.degrees(math.atan2(dy, dx)), size=5.8, sw=1.8, opacity=0.92)
        )
    # Canal flow chevrons (cleanly spaced with no dash collision)
    chevrons.append(_chevron_svg(715.0, 396.0, 90.0, size=4.6, sw=1.7, opacity=0.88))
    chevrons.append(_chevron_svg(715.0, 444.0, 90.0, size=4.6, sw=1.7, opacity=0.88))
    chevrons.append(_chevron_svg(776.0, 488.0, 0.0, size=4.6, sw=1.7, opacity=0.88))
    chevrons.append(_chevron_svg(916.0, 488.0, 0.0, size=4.6, sw=1.7, opacity=0.88))

    # Diversion canal: concrete walls & bed start at south reservoir shore (y=334),
    # while a feathered intake plume funnels water smoothly from (715, 295) into the headgate
    canal_wall_d = "M715,334 L715,488 L985,488 L985,524"
    canal_water_d = "M715,334 L715,488 L985,488 L985,526"

    # Hydro turbine 6-vane rotor geometry centered at (842, 488)
    tx, ty = 842.0, 488.0
    vane_paths: list[str] = []
    for i in range(6):
        ang = math.radians(i * 60.0 + 15.0)
        x1 = tx + math.cos(ang) * 5.8
        y1 = ty + math.sin(ang) * 5.8
        x2 = tx + math.cos(ang) * 16.8
        y2 = ty + math.sin(ang) * 16.8
        vane_paths.append(f"M{x1:.1f},{y1:.1f} L{x2:.1f},{y2:.1f}")
    turbine_vanes_d = " ".join(vane_paths)

    # 4x3 crisp emerald irrigated crop terraces spanning x=936..1068, y=532..612
    crops: list[str] = []
    for r in range(3):
        for c in range(4):
            cx = 936 + c * 35
            cy = 532 + r * 29
            crops.append(
                f'<rect x="{cx}" y="{cy}" width="27" height="22" rx="2" '
                f'fill="#0D3328" stroke="#22C55E" stroke-width="1.15" opacity="0.92"/>'
                f'<line x1="{cx + 4}" y1="{cy + 7}" x2="{cx + 23}" y2="{cy + 7}" '
                f'stroke="#4ADE80" stroke-width="0.9" opacity="0.34"/>'
                f'<line x1="{cx + 4}" y1="{cy + 15}" x2="{cx + 23}" y2="{cy + 15}" '
                f'stroke="#4ADE80" stroke-width="0.9" opacity="0.34"/>'
            )

    # Dam-head vertical gauge bar (x=948, y=155, w=6, h=38, 82% filled in #F59A0B)
    gauge_x, gauge_y, gauge_w, gauge_h = 948.0, 155.0, 6.0, 38.0
    fill_h = gauge_h * 0.82
    fill_y = gauge_y + (gauge_h - fill_h)

    meta_line = meta_line_svg(
        68,
        650,
        ("GPU fluid sim", "Dams & canals", "2.6 kW hydro"),
        text_color="#9BB2CC",
        sep_color="#304661",
        accent_index=-1,
        accent_color=TIDE_CYAN,
        font_size=13.5,
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{PREVIEW_W}" height="{PREVIEW_H}" viewBox="0 0 {PREVIEW_W} {PREVIEW_H}">
  <defs>
    <pattern id="ta-draft-grid" width="48" height="48" patternUnits="userSpaceOnUse">
      <path d="M 48 0 L 0 0 0 48" fill="none" stroke="#1E314A" stroke-width="1"/>
    </pattern>
    <radialGradient id="ta-water-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{TIDE_BLUE}" stop-opacity="0.28"/>
      <stop offset="60%" stop-color="#0D327A" stop-opacity="0.10"/>
      <stop offset="100%" stop-color="{ground}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="ta-cyan-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{TIDE_CYAN}" stop-opacity="0.38"/>
      <stop offset="55%" stop-color="{TIDE_CYAN}" stop-opacity="0.12"/>
      <stop offset="100%" stop-color="{TIDE_CYAN}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="ta-res-fill" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0D327A" stop-opacity="0.92"/>
      <stop offset="62%" stop-color="#1148B8" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="{TIDE_BLUE}" stop-opacity="0.97"/>
    </linearGradient>
    <linearGradient id="ta-spillway" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{TIDE_CYAN}" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="#E0F2FE" stop-opacity="0.95"/>
    </linearGradient>
    <linearGradient id="ta-intake-flow" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{TIDE_CYAN}" stop-opacity="0"/>
      <stop offset="55%" stop-color="{TIDE_CYAN}" stop-opacity="0.65"/>
      <stop offset="100%" stop-color="{TIDE_CYAN}" stop-opacity="0.92"/>
    </linearGradient>
    <radialGradient id="ta-clearing" cx="14%" cy="82%" r="58%">
      <stop offset="0%" stop-color="{ground}" stop-opacity="0.98"/>
      <stop offset="56%" stop-color="{ground}" stop-opacity="0.92"/>
      <stop offset="82%" stop-color="{ground}" stop-opacity="0.52"/>
      <stop offset="100%" stop-color="{ground}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="ta-clearing-bottom" x1="0" y1="1" x2="0.46" y2="0.34">
      <stop offset="0%" stop-color="{ground}" stop-opacity="0.96"/>
      <stop offset="58%" stop-color="{ground}" stop-opacity="0.76"/>
      <stop offset="100%" stop-color="{ground}" stop-opacity="0"/>
    </linearGradient>
  </defs>

  <!-- Deep pelagic marine-ink ground + full-bleed topography & drafting grid -->
  <rect width="{PREVIEW_W}" height="{PREVIEW_H}" fill="{ground}"/>
  <ellipse cx="780" cy="295" rx="520" ry="300" fill="url(#ta-water-glow)"/>
  {contours}
  <rect width="{PREVIEW_W}" height="{PREVIEW_H}" fill="url(#ta-draft-grid)" opacity="0.28"/>

  <!-- Impounded upstream reservoir + concentric bathymetry contours -->
  <path d="{res_d}" fill="url(#ta-res-fill)"/>
  {bathy_svg}
  <path d="{res_d}" fill="none" stroke="{TIDE_CYAN}" stroke-width="1.6" opacity="0.48"/>

  <!-- Sweeping full-bleed river channel -->
  <path d="{up_river_d}" fill="none" stroke="#0C2E73" stroke-width="70" stroke-linecap="round" opacity="0.78"/>
  <path d="{dn_river_d}" fill="none" stroke="#0C2E73" stroke-width="58" stroke-linecap="round" opacity="0.86"/>
  <path d="{up_river_d}" fill="none" stroke="{TIDE_BLUE}" stroke-width="44" stroke-linecap="round" opacity="0.92"/>
  <path d="{dn_river_d}" fill="none" stroke="{TIDE_BLUE}" stroke-width="38" stroke-linecap="round" opacity="0.95"/>
  <path d="{full_river_d}" fill="none" stroke="{TIDE_CYAN}" stroke-width="13" stroke-linecap="round" opacity="0.62"/>
  {streamlines}

  <!-- Concrete-lined diversion canal -->
  <path d="M703,295 C707,312 710,324 710.8,336 L719.2,336 C720,324 723,312 727,295 Z" fill="url(#ta-intake-flow)"/>
  <path d="{canal_wall_d}" fill="none" stroke="#28384F" stroke-width="30" stroke-linejoin="miter" stroke-linecap="butt"/>
  <path d="{canal_wall_d}" fill="none" stroke="#536884" stroke-width="26" stroke-linejoin="miter" stroke-linecap="butt"/>
  <path d="{canal_wall_d}" fill="none" stroke="#0B192E" stroke-width="22" stroke-linejoin="miter" stroke-linecap="butt"/>
  <path d="{canal_water_d}" fill="none" stroke="#0F3B91" stroke-width="18" stroke-linejoin="miter" stroke-linecap="butt"/>
  <path d="{canal_water_d}" fill="none" stroke="{TIDE_CYAN}" stroke-width="8.5" stroke-linejoin="miter" stroke-linecap="butt" opacity="0.92"/>
  <path d="{canal_wall_d}" fill="none" stroke="#E0F2FE" stroke-width="1.2" stroke-linejoin="miter" opacity="0.28"/>
  <!-- Concrete canal intake piers flanking south reservoir shore -->
  <rect x="698" y="328" width="7" height="22" fill="#475569" stroke="#94A3B8" stroke-width="1.2"/>
  <rect x="725" y="328" width="7" height="22" fill="#475569" stroke="#94A3B8" stroke-width="1.2"/>

  <!-- Directional current chevron streamlines -->
  {"".join(chevrons)}

  <!-- Detailed masonry hydro dam at (825, 295) perpendicular to flow -->
  <g transform="translate(825,295) rotate({dam_deg:.2f})">
    <!-- Downstream white-water foam streaks fanning from open central spillway -->
    <g opacity="0.90">
      <path d="M14,-11 C38,-13 62,-16 88,-18" fill="none" stroke="#7DD3FC" stroke-width="2.4" stroke-linecap="round" opacity="0.55"/>
      <path d="M14,-6 C42,-7 74,-8 108,-6" fill="none" stroke="#E0F2FE" stroke-width="2.8" stroke-linecap="round" opacity="0.86"/>
      <path d="M14,0 C48,0 84,1 124,0" fill="none" stroke="#F8FAFC" stroke-width="3.2" stroke-linecap="round" opacity="0.92"/>
      <path d="M14,6 C42,7 72,9 104,8" fill="none" stroke="#E0F2FE" stroke-width="2.6" stroke-linecap="round" opacity="0.84"/>
      <path d="M14,11 C36,13 60,16 84,19" fill="none" stroke="#7DD3FC" stroke-width="2.2" stroke-linecap="round" opacity="0.52"/>
      <path d="M22,-3 L54,-3 M34,3 L74,4 M52,-1 L92,-2" fill="none" stroke="#FFFFFF" stroke-width="1.4" stroke-dasharray="10 8" stroke-linecap="round" opacity="0.82"/>
    </g>
    <!-- Anchored masonry abutments & stepped downstream apron -->
    <rect x="-15" y="-94" width="30" height="20" fill="#2A374A" stroke="#7E93AE" stroke-width="1.4"/>
    <rect x="-15" y="74" width="30" height="20" fill="#2A374A" stroke="#7E93AE" stroke-width="1.4"/>
    <rect x="-14" y="-82" width="28" height="164" fill="#334155" stroke="#94A3B8" stroke-width="1.8"/>
    <!-- Crest walkway highlight & masonry joint lines -->
    <line x1="-10" y1="-81" x2="-10" y2="81" stroke="#64748B" stroke-width="1.2" opacity="0.7"/>
    <line x1="10" y1="-81" x2="10" y2="81" stroke="#1E293B" stroke-width="1.4" opacity="0.85"/>
    <!-- Concrete buttress piers flanking the 3 sluice bays -->
    <rect x="-16" y="-74" width="32" height="12" fill="#475569" stroke="#94A3B8" stroke-width="1.2"/>
    <rect x="-16" y="-28" width="32" height="12" fill="#475569" stroke="#94A3B8" stroke-width="1.2"/>
    <rect x="-16" y="16" width="32" height="12" fill="#475569" stroke="#94A3B8" stroke-width="1.2"/>
    <rect x="-16" y="62" width="32" height="12" fill="#475569" stroke="#94A3B8" stroke-width="1.2"/>
    <!-- 3 recessed sluice bays (north closed, center open cyan spillway, south closed) -->
    <rect x="-8" y="-59" width="16" height="28" fill="#0F172A" stroke="#334155" stroke-width="1"/>
    <line x1="-7" y1="-50" x2="7" y2="-50" stroke="#334155" stroke-width="1"/>
    <line x1="-7" y1="-41" x2="7" y2="-41" stroke="#334155" stroke-width="1"/>
    <rect x="-10" y="-14" width="24" height="28" fill="url(#ta-spillway)"/>
    <line x1="-8" y1="-5" x2="14" y2="-5" stroke="#FFFFFF" stroke-width="1.4" opacity="0.75"/>
    <line x1="-8" y1="5" x2="14" y2="5" stroke="#FFFFFF" stroke-width="1.4" opacity="0.75"/>
    <rect x="-8" y="31" width="16" height="28" fill="#0F172A" stroke="#334155" stroke-width="1"/>
    <line x1="-7" y1="40" x2="7" y2="40" stroke="#334155" stroke-width="1"/>
    <line x1="-7" y1="49" x2="7" y2="49" stroke="#334155" stroke-width="1"/>
  </g>

  <!-- Unboxed Dam-Head Gauge Callout (hairline leader + vertical gauge bar, zero dot/pill) -->
  <path d="M862,218 L912,174 L938,174" fill="none" stroke="#F59A0B" stroke-width="1.2" opacity="0.88"/>
  <rect x="{gauge_x:.1f}" y="{gauge_y:.1f}" width="{gauge_w:.1f}" height="{gauge_h:.1f}" fill="#0D1829" stroke="#3B5373" stroke-width="1"/>
  <rect x="{gauge_x:.1f}" y="{fill_y:.2f}" width="{gauge_w:.1f}" height="{fill_h:.2f}" fill="#F59A0B"/>
  <line x1="{gauge_x - 3:.1f}" y1="{gauge_y:.1f}" x2="{gauge_x:.1f}" y2="{gauge_y:.1f}" stroke="#4E688A" stroke-width="1"/>
  <line x1="{gauge_x - 3:.1f}" y1="{gauge_y + gauge_h * 0.5:.1f}" x2="{gauge_x:.1f}" y2="{gauge_y + gauge_h * 0.5:.1f}" stroke="#4E688A" stroke-width="1"/>
  <line x1="{gauge_x - 3:.1f}" y1="{gauge_y + gauge_h:.1f}" x2="{gauge_x:.1f}" y2="{gauge_y + gauge_h:.1f}" stroke="#4E688A" stroke-width="1"/>
  <line x1="{gauge_x:.1f}" y1="{fill_y:.2f}" x2="{gauge_x + gauge_w + 3:.1f}" y2="{fill_y:.2f}" stroke="#FDE68A" stroke-width="1.2"/>
  <text x="965" y="170" font-family="{MONO}" font-size="13" font-weight="500" fill="#9BB2CC">Dam head</text>
  <text x="965" y="192" font-family="{MONO}" font-size="18" font-weight="700" fill="#F59A0B">82%</text>

  <!-- Irrigated crop terraces (4x3 emerald plots) + irrigation distribution weir + unboxed caption -->
  <rect x="944" y="523" width="116" height="5" fill="#182B44" stroke="#4D6686" stroke-width="1"/>
  <line x1="946" y1="525.5" x2="1058" y2="525.5" stroke="{TIDE_CYAN}" stroke-width="2" opacity="0.82"/>
  {"".join(crops)}
  <text x="1002" y="634" text-anchor="middle" font-family="{MONO}" font-size="13" font-weight="500"><tspan fill="#86EFAC">Wet soil</tspan><tspan dx="10" fill="#4ADE80" font-weight="700">+40%</tspan></text>

  <!-- Machined circular Hydro Turbine rotor at (842, 488) + unboxed leader -->
  <circle cx="{tx:.0f}" cy="{ty:.0f}" r="46" fill="url(#ta-cyan-glow)"/>
  <circle cx="{tx:.0f}" cy="{ty:.0f}" r="23.5" fill="#182538" stroke="#64748B" stroke-width="1.4"/>
  <circle cx="{tx:.0f}" cy="{ty:.0f}" r="20" fill="#091324" stroke="{TIDE_CYAN}" stroke-width="2.2"/>
  <path d="{turbine_vanes_d}" fill="none" stroke="#E0F2FE" stroke-width="2.2" stroke-linecap="round"/>
  <circle cx="{tx:.0f}" cy="{ty:.0f}" r="5.5" fill="#0D1B30" stroke="{TIDE_CYAN}" stroke-width="1.8"/>
  <line x1="{tx:.0f}" y1="463" x2="{tx:.0f}" y2="446" stroke="{TIDE_CYAN}" stroke-width="1.2" opacity="0.85"/>
  <line x1="836" y1="446" x2="848" y2="446" stroke="{TIDE_CYAN}" stroke-width="1.2" opacity="0.85"/>
  <text x="{tx:.0f}" y="438" text-anchor="middle" font-family="{MONO}" font-size="13.5" font-weight="500"><tspan fill="#AFC4DE">Hydro turbine</tspan><tspan dx="10" fill="{TIDE_CYAN}" font-weight="700">2.6 kW</tspan></text>

  <!-- Feathered pelagic-ink clearing gradient across bottom-left for editorial lockup -->
  <rect x="0" y="310" width="660" height="410" fill="url(#ta-clearing)"/>
  <rect x="0" y="330" width="600" height="390" fill="url(#ta-clearing-bottom)"/>

  <!-- Top-left mark & top-right unboxed flat-bar key -->
  {tide_logo_a(68, 64, 68)}
  <g>
    <rect x="966" y="60" width="14" height="4" fill="{TIDE_BLUE}"/>
    <text x="987" y="66" font-family="{MONO}" font-size="13" font-weight="500" fill="#9BB2CC">Deep</text>
    <rect x="1032" y="60" width="14" height="4" fill="{TIDE_CYAN}"/>
    <text x="1053" y="66" font-family="{MONO}" font-size="13" font-weight="500" fill="#9BB2CC">Current</text>
    <rect x="1119" y="60" width="14" height="4" fill="#7E93AE"/>
    <text x="1140" y="66" font-family="{MONO}" font-size="13" font-weight="500" fill="#9BB2CC">Masonry dam</text>
  </g>

  <!-- Monumental bottom-left editorial title lockup -->
  <text x="66" y="492" font-family="{SANS}" font-size="120" font-weight="700" fill="#F2F6FB" letter-spacing="-0.04em">Tide</text>
  <rect x="68" y="514" width="56" height="4" fill="{TIDE_CYAN}"/>
  <text x="68" y="556" font-family="{SANS}" font-size="25" font-weight="400" fill="#AFC4DE">Water that flows and floods.</text>
  <text x="68" y="592" font-family="{SANS}" font-size="16" font-weight="400" fill="#7E97B8">Dig canals, dam surging rivers, and run GPU-simulated hydro turbines.</text>
  {meta_line}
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
