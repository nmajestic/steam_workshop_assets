#!/usr/bin/env python3
"""Generate and verify Direction B (Sleeping Grid) Steam Workshop assets for Vast.

Uses Python 3 stdlib and /usr/bin/rsvg-convert (no Pillow). Intermediate SVGs live
inside a TemporaryDirectory so no stray .svg files are left in the repository.

Usage:
  python3 scripts/generate_vast.py          # render all 12 Vast assets and verify
  python3 scripts/generate_vast.py --check  # verify existing assets without rendering
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

from workshop_common import meta_line_svg

REPO_ROOT = Path(__file__).resolve().parent.parent
VAST_DIR = REPO_ROOT / "vast"
SHARED_DIR = REPO_ROOT / "shared"
RSVG_CONVERT = "/usr/bin/rsvg-convert"

SANS = "Adwaita Sans"
MONO = "JetBrainsMono Nerd Font"

DARK_BG = "#111317"
DARK_PANEL = "#0D1014"
DARK_INK = "#F3F4F5"
DARK_SUB = "#9DA4B2"
DARK_MUTED = "#8893A6"
EMERALD = "#12A15F"
EMERALD_BRIGHT = "#2BE38A"

AWAKE_TILE_COLORS: dict[str, str] = {
    "dormant": "#202733",
    "waking": "#333F52",
    "active": "#64748B",
    "core": "#1CC878",
}
AWAKE_TILE_ROLES: tuple[tuple[str, str, str], ...] = (
    ("dormant", "dormant", "waking"),
    ("active", "core", "dormant"),
    ("dormant", "active", "dormant"),
)

BANNER_W = 2560
BANNER_H = 384
BANNER_RADIUS = 44
BANNER_BORDER = "#283140"

HEADER_GRID_X = 928
HEADER_COLS = 17
HEADER_ROWS = 4
HEADER_CELL = 96
HEADER_SAFE_COL_MIN = 5
HEADER_SAFE_COL_MAX = 11

PREVIEW_MAX_BYTES = 1_048_576


@dataclass(frozen=True)
class AwakeChunk:
    col: int
    row: int
    intensity: float


@dataclass(frozen=True)
class SectionSpec:
    key: str
    title: str
    u_offset: float
    awake: tuple[AwakeChunk, ...]
    colony: tuple[int, int]
    outpost: tuple[int, int] | None

    def __post_init__(self) -> None:
        for chunk in self.awake:
            if not (HEADER_SAFE_COL_MIN <= chunk.col <= HEADER_SAFE_COL_MAX):
                raise ValueError(f"{self.key}: awake col {chunk.col} outside 5..11")
            if not (0 <= chunk.row < HEADER_ROWS):
                raise ValueError(f"{self.key}: awake row {chunk.row} outside 0..3")
            if not (0.0 <= chunk.intensity <= 1.0):
                raise ValueError(f"{self.key}: intensity {chunk.intensity} outside 0..1")
        for label, coord in (("colony", self.colony), ("outpost", self.outpost)):
            if coord is None:
                continue
            col, row = coord
            if not (HEADER_SAFE_COL_MIN <= col <= HEADER_SAFE_COL_MAX):
                raise ValueError(f"{self.key}: {label} col {col} outside 5..11")
            if not (0 <= row < HEADER_ROWS):
                raise ValueError(f"{self.key}: {label} row {row} outside 0..3")


SECTIONS: tuple[SectionSpec, ...] = (
    SectionSpec(
        key="Overview",
        title="Overview",
        u_offset=0.00,
        awake=(
            AwakeChunk(6, 1, 0.55),
            AwakeChunk(7, 1, 0.92),
            AwakeChunk(8, 1, 0.72),
            AwakeChunk(7, 2, 1.00),
            AwakeChunk(8, 2, 0.65),
            AwakeChunk(10, 2, 0.78),
        ),
        colony=(7, 2),
        outpost=(10, 2),
    ),
    SectionSpec(
        key="Features",
        title="Features",
        u_offset=0.14,
        awake=(
            AwakeChunk(5, 2, 0.48),
            AwakeChunk(6, 2, 1.00),
            AwakeChunk(7, 2, 0.76),
            AwakeChunk(6, 1, 0.62),
            AwakeChunk(7, 1, 0.44),
            AwakeChunk(8, 1, 0.34),
            AwakeChunk(9, 1, 0.60),
            AwakeChunk(10, 1, 0.92),
            AwakeChunk(11, 1, 0.54),
        ),
        colony=(6, 2),
        outpost=(10, 1),
    ),
    SectionSpec(
        key="Installation",
        title="Installation",
        u_offset=0.28,
        awake=(
            AwakeChunk(6, 1, 0.96),
            AwakeChunk(7, 1, 0.78),
            AwakeChunk(6, 2, 0.56),
            AwakeChunk(8, 1, 0.36),
            AwakeChunk(9, 2, 0.52),
            AwakeChunk(10, 2, 0.90),
            AwakeChunk(10, 3, 0.46),
        ),
        colony=(6, 1),
        outpost=(10, 2),
    ),
    SectionSpec(
        key="Compatibility",
        title="Compatibility",
        u_offset=0.41,
        awake=(
            AwakeChunk(5, 1, 0.52),
            AwakeChunk(6, 1, 0.95),
            AwakeChunk(6, 2, 0.70),
            AwakeChunk(7, 1, 0.46),
            AwakeChunk(9, 2, 0.42),
            AwakeChunk(10, 2, 0.68),
            AwakeChunk(11, 2, 0.92),
            AwakeChunk(11, 1, 0.55),
        ),
        colony=(6, 1),
        outpost=(11, 2),
    ),
    SectionSpec(
        key="FAQ",
        title="FAQ",
        u_offset=0.55,
        awake=(
            AwakeChunk(7, 0, 0.45),
            AwakeChunk(8, 0, 0.64),
            AwakeChunk(7, 1, 0.78),
            AwakeChunk(8, 1, 1.00),
            AwakeChunk(9, 1, 0.72),
            AwakeChunk(8, 2, 0.48),
            AwakeChunk(6, 2, 0.88),
            AwakeChunk(5, 2, 0.46),
        ),
        colony=(8, 1),
        outpost=(6, 2),
    ),
    SectionSpec(
        key="OtherMods",
        title="Other Mods",
        u_offset=0.69,
        awake=(
            AwakeChunk(6, 2, 0.62),
            AwakeChunk(7, 2, 0.96),
            AwakeChunk(7, 3, 0.52),
            AwakeChunk(8, 2, 0.74),
            AwakeChunk(9, 1, 0.40),
            AwakeChunk(10, 1, 0.68),
            AwakeChunk(11, 1, 0.92),
            AwakeChunk(10, 2, 0.45),
        ),
        colony=(7, 2),
        outpost=(11, 1),
    ),
    SectionSpec(
        key="Development",
        title="Development",
        u_offset=0.82,
        awake=(
            AwakeChunk(6, 1, 0.54),
            AwakeChunk(7, 1, 1.00),
            AwakeChunk(7, 2, 0.68),
            AwakeChunk(8, 1, 0.78),
            AwakeChunk(9, 1, 0.44),
            AwakeChunk(10, 1, 0.62),
            AwakeChunk(11, 1, 0.90),
            AwakeChunk(11, 2, 0.50),
        ),
        colony=(7, 1),
        outpost=(11, 1),
    ),
    SectionSpec(
        key="Credits",
        title="Credits",
        u_offset=0.93,
        awake=(
            AwakeChunk(7, 1, 0.58),
            AwakeChunk(8, 1, 0.84),
            AwakeChunk(9, 1, 0.52),
            AwakeChunk(7, 2, 0.72),
            AwakeChunk(8, 2, 1.00),
            AwakeChunk(9, 2, 0.68),
        ),
        colony=(8, 2),
        outpost=None,
    ),
)

MS_CASES: dict[int, list[tuple[int, int]]] = {
    0: [],
    1: [(3, 2)],
    2: [(2, 1)],
    3: [(3, 1)],
    4: [(0, 1)],
    5: [(0, 3), (2, 1)],
    6: [(0, 2)],
    7: [(0, 3)],
    8: [(3, 0)],
    9: [(0, 2)],
    10: [(3, 2), (0, 1)],
    11: [(0, 1)],
    12: [(3, 1)],
    13: [(2, 1)],
    14: [(3, 2)],
    15: [],
}


def awake_tile_logo_group(x: float, y: float, size: float) -> str:
    tile, gap, start, rx = 58, 11, 30, 10
    rects: list[str] = []
    for row, row_roles in enumerate(AWAKE_TILE_ROLES):
        for col, role in enumerate(row_roles):
            tx = start + col * (tile + gap)
            ty = start + row * (tile + gap)
            rects.append(
                f'<rect x="{tx}" y="{ty}" width="{tile}" height="{tile}" '
                f'rx="{rx}" fill="{AWAKE_TILE_COLORS[role]}"/>'
            )
    scale = size / 256.0
    return (
        f'<g transform="translate({x:.2f},{y:.2f}) scale({scale:.5f})">'
        + "".join(rects)
        + "</g>"
    )


def build_mod_icon_svg() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">\n'
        f'  <rect x="0" y="0" width="256" height="256" rx="40" ry="40" fill="{DARK_BG}"/>\n'
        f"  {awake_tile_logo_group(0, 0, 256)}\n"
        f'  <rect x="1.5" y="1.5" width="253" height="253" rx="38.5" ry="38.5" fill="none" stroke="{BANNER_BORDER}" stroke-width="3"/>\n'
        "</svg>"
    )


def render_mod_icon(tmp_dir: Path) -> None:
    render_svg(build_mod_icon_svg(), VAST_DIR / "ModIcon.png", 256, 256, tmp_dir)


def banner_clip_def() -> str:
    return (
        f'<clipPath id="banner-clip">'
        f'<rect x="0" y="0" width="{BANNER_W}" height="{BANNER_H}" '
        f'rx="{BANNER_RADIUS}" ry="{BANNER_RADIUS}"/>'
        f"</clipPath>"
    )


def banner_border_rect() -> str:
    r = BANNER_RADIUS - 1
    return (
        f'<rect x="1" y="1" width="{BANNER_W - 2}" height="{BANNER_H - 2}" '
        f'rx="{r}" ry="{r}" fill="none" stroke="{BANNER_BORDER}" stroke-width="2"/>'
    )


def river_center_v(u: float) -> float:
    return (
        0.54
        + 0.14 * math.sin(u * 4.4 - 0.5)
        + 0.06 * math.cos(u * 9.1 + 0.9)
        - 0.18 * (u - 0.5)
    )


def terrain_height(u: float, v: float) -> float:
    d_ne = ((u - 0.80) / 0.30) ** 2 + ((v - 0.20) / 0.28) ** 2
    m_ne = 0.88 * math.exp(-d_ne)

    d_nw = ((u - 0.36) / 0.24) ** 2 + ((v - 0.14) / 0.22) ** 2
    m_nw = 0.54 * math.exp(-d_nw)

    d_se = ((u - 0.78) / 0.28) ** 2 + ((v - 0.84) / 0.24) ** 2
    m_se = 0.62 * math.exp(-d_se)

    d_sw = ((u - 0.26) / 0.22) ** 2 + ((v - 0.88) / 0.22) ** 2
    m_sw = 0.44 * math.exp(-d_sw)

    d_mid = ((u - 0.58) / 0.16) ** 2 + ((v - 0.38) / 0.14) ** 2
    m_mid = 0.24 * math.exp(-d_mid)

    warp_u = u + 0.035 * math.sin(v * 7.2 + 0.4) + 0.018 * math.cos(u * 11.3 - v * 6.4)
    warp_v = v + 0.035 * math.cos(u * 6.8 - 0.7) + 0.018 * math.sin(u * 8.1 + v * 10.5)
    ridge = (
        0.085 * math.sin(warp_u * 9.5 + warp_v * 5.2)
        + 0.055 * math.cos(warp_u * 13.7 - warp_v * 11.1 + 1.1)
        + 0.032 * math.sin(warp_u * 21.3 + warp_v * 17.8 - 0.6)
        + 0.016 * math.cos(warp_u * 31.0 - warp_v * 27.4)
    )

    h = 0.22 + m_ne + m_nw + m_se + m_sw + m_mid + ridge
    rv = river_center_v(u)
    h -= 0.24 * math.exp(-((abs(v - rv) / 0.075) ** 2))
    return h


def _periodic_massif(u: float, center_u: float, sigma_u: float, v_term: float) -> float:
    du = ((u % 1.0) - center_u + 0.5) % 1.0 - 0.5
    return sum(math.exp(-(((du + k) / sigma_u) ** 2 + v_term)) for k in (-1, 0, 1))


def banner_height(u: float, v: float) -> float:
    m1 = 0.72 * _periodic_massif(u, 0.62, 0.18, ((v - 0.18) / 0.65) ** 2)
    m2 = 0.65 * _periodic_massif(u, 0.88, 0.20, ((v - 0.82) / 0.65) ** 2)
    m3 = 0.42 * _periodic_massif(u, 0.45, 0.16, ((v - 0.90) / 0.55) ** 2)
    ridge = (
        0.09 * math.sin(u * 16.0 + v * 3.1)
        + 0.06 * math.cos(u * 25.0 - v * 5.4 + 0.8)
        + 0.03 * math.sin(u * 39.0 + v * 7.2)
    )
    h = 0.20 + m1 + m2 + m3 + ridge
    rv = 0.52 + 0.24 * math.sin(u * 9.5 + 0.2)
    h -= 0.18 * math.exp(-((abs(v - rv) / 0.20) ** 2))
    return h


def sample_grid(
    fn: Callable[[float, float], float],
    cols: int,
    rows: int,
    u0: float = 0.0,
    u1: float = 1.0,
    v0: float = 0.0,
    v1: float = 1.0,
) -> list[list[float]]:
    grid: list[list[float]] = []
    for r in range(rows + 1):
        v = v0 + (v1 - v0) * (r / rows)
        row: list[float] = []
        for c in range(cols + 1):
            u = u0 + (u1 - u0) * (c / cols)
            row.append(fn(u, v))
        grid.append(row)
    return grid


def _interp(
    p1: tuple[float, float],
    p2: tuple[float, float],
    v1: float,
    v2: float,
    level: float,
) -> tuple[float, float]:
    dv = v2 - v1
    t = 0.5 if abs(dv) < 1e-9 else (level - v1) / dv
    t = max(0.0, min(1.0, t))
    return (p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]))


def contour_polylines(
    grid: list[list[float]],
    level: float,
    x0: float,
    y0: float,
    w: float,
    h: float,
) -> list[list[tuple[float, float]]]:
    rows = len(grid) - 1
    cols = len(grid[0]) - 1
    dx = w / cols
    dy = h / rows
    segments: list[tuple[tuple[float, float], tuple[float, float]]] = []

    for r in range(rows):
        y_t = y0 + r * dy
        y_b = y_t + dy
        for c in range(cols):
            v_tl = grid[r][c]
            v_tr = grid[r][c + 1]
            v_br = grid[r + 1][c + 1]
            v_bl = grid[r + 1][c]
            idx = (
                (8 if v_tl >= level else 0)
                | (4 if v_tr >= level else 0)
                | (2 if v_br >= level else 0)
                | (1 if v_bl >= level else 0)
            )
            pairs = MS_CASES[idx]
            if not pairs:
                continue
            x_l = x0 + c * dx
            x_r = x_l + dx
            pts = {
                0: _interp((x_l, y_t), (x_r, y_t), v_tl, v_tr, level),
                1: _interp((x_r, y_t), (x_r, y_b), v_tr, v_br, level),
                2: _interp((x_l, y_b), (x_r, y_b), v_bl, v_br, level),
                3: _interp((x_l, y_t), (x_l, y_b), v_tl, v_bl, level),
            }
            for e1, e2 in pairs:
                segments.append((pts[e1], pts[e2]))

    def key(pt: tuple[float, float]) -> tuple[float, float]:
        return (round(pt[0], 2), round(pt[1], 2))

    adj: dict[tuple[float, float], list[tuple[int, tuple[float, float]]]] = defaultdict(list)
    for i, (a, b) in enumerate(segments):
        adj[key(a)].append((i, b))
        adj[key(b)].append((i, a))

    used = [False] * len(segments)
    polylines: list[list[tuple[float, float]]] = []
    for i, (a, b) in enumerate(segments):
        if used[i]:
            continue
        used[i] = True
        line = [a, b]
        cur = key(b)
        while True:
            nxt = None
            for si, pt in adj[cur]:
                if not used[si]:
                    used[si] = True
                    nxt = pt
                    break
            if nxt is None:
                break
            line.append(nxt)
            cur = key(nxt)
        cur = key(a)
        head: list[tuple[float, float]] = []
        while True:
            nxt = None
            for si, pt in adj[cur]:
                if not used[si]:
                    used[si] = True
                    nxt = pt
                    break
            if nxt is None:
                break
            head.append(nxt)
            cur = key(nxt)
        if head:
            head.reverse()
            line = head + line
        if len(line) >= 3:
            polylines.append(line)
    return polylines


def polylines_to_path_d(polylines: Sequence[Sequence[tuple[float, float]]]) -> str:
    parts: list[str] = []
    for line in polylines:
        p0x, p0y = line[0]
        parts.append(
            f"M{p0x:.1f},{p0y:.1f} L"
            + " L".join(f"{x:.1f},{y:.1f}" for x, y in line[1:])
        )
    return " ".join(parts)


def topo_contour_layers(
    grid: list[list[float]],
    x0: float,
    y0: float,
    w: float,
    h: float,
    levels: Sequence[float],
    minor_color: str,
    index_color: str,
    minor_w: float = 1.0,
    index_w: float = 1.6,
    index_every: int = 3,
    minor_op: float = 0.72,
    index_op: float = 0.9,
) -> str:
    minor_d: list[str] = []
    index_d: list[str] = []
    for idx, lvl in enumerate(levels):
        polys = contour_polylines(grid, lvl, x0, y0, w, h)
        if not polys:
            continue
        d = polylines_to_path_d(polys)
        if idx % index_every == 0:
            index_d.append(d)
        else:
            minor_d.append(d)
    parts: list[str] = []
    if minor_d:
        parts.append(
            f'<path d="{" ".join(minor_d)}" fill="none" stroke="{minor_color}" '
            f'stroke-width="{minor_w}" stroke-linecap="round" stroke-linejoin="round" opacity="{minor_op}"/>'
        )
    if index_d:
        parts.append(
            f'<path d="{" ".join(index_d)}" fill="none" stroke="{index_color}" '
            f'stroke-width="{index_w}" stroke-linecap="round" stroke-linejoin="round" opacity="{index_op}"/>'
        )
    return "\n".join(parts)


def river_path_d(
    x0: float,
    y0: float,
    w: float,
    h: float,
    steps: int = 80,
    u0: float = 0.0,
    u1: float = 1.0,
) -> str:
    pts: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        u = u0 + (u1 - u0) * t
        v = river_center_v(u)
        pts.append((x0 + t * w, y0 + v * h))
    return f"M{pts[0][0]:.1f},{pts[0][1]:.1f} " + " ".join(
        f"L{x:.1f},{y:.1f}" for x, y in pts[1:]
    )


def colony_beacon_svg(
    cx: float,
    cy: float,
    size: float,
    color: str,
    inner_bg: str,
) -> str:
    outer_half = size / 2.0
    inner_size = size * 0.44
    inner_half = inner_size / 2.0
    sw = max(1.6, size * 0.14)
    return (
        f'<rect x="{cx - outer_half:.1f}" y="{cy - outer_half:.1f}" '
        f'width="{size:.1f}" height="{size:.1f}" '
        f'fill="{inner_bg}" stroke="{color}" stroke-width="{sw:.2f}"/>'
        f'<rect x="{cx - inner_half:.1f}" y="{cy - inner_half:.1f}" '
        f'width="{inner_size:.1f}" height="{inner_size:.1f}" fill="{color}"/>'
    )


def corner_reticle(
    cx: float, cy: float, half: float, arm: float, color: str, sw: float = 2.0
) -> str:
    x1, y1 = cx - half, cy - half
    x2, y2 = cx + half, cy + half
    return (
        f'<path d="M{x1:.1f},{y1 + arm:.1f}V{y1:.1f}H{x1 + arm:.1f} '
        f"M{x2 - arm:.1f},{y1:.1f}H{x2:.1f}V{y1 + arm:.1f} "
        f"M{x2:.1f},{y2 - arm:.1f}V{y2:.1f}H{x2 - arm:.1f} "
        f'M{x1 + arm:.1f},{y2:.1f}H{x1:.1f}V{y2 - arm:.1f}" '
        f'fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="square"/>'
    )


def chunk_grid_svg(
    x0: float,
    y0: float,
    cols: int,
    rows: int,
    cell: float,
    awake: Sequence[AwakeChunk],
    line_color: str = "#1B212B",
    tick_color: str = "#2A3342",
    rx: float = 2.0,
) -> str:
    lines: list[str] = []
    for c in range(cols + 1):
        xx = x0 + c * cell
        lines.append(f"M{xx:.1f},{y0:.1f}v{rows * cell:.1f}")
    for r in range(rows + 1):
        yy = y0 + r * cell
        lines.append(f"M{x0:.1f},{yy:.1f}h{cols * cell:.1f}")

    ticks: list[str] = []
    for c in range(0, cols + 1, 2):
        for r in range(0, rows + 1, 2):
            xx = x0 + c * cell
            yy = y0 + r * cell
            ticks.append(f"M{xx - 3:.1f},{yy:.1f}h6M{xx:.1f},{yy - 3:.1f}v6")

    awake_rects: list[str] = []
    for chunk in awake:
        if 0 <= chunk.col < cols and 0 <= chunk.row < rows:
            xx = x0 + chunk.col * cell
            yy = y0 + chunk.row * cell
            fill_op = 0.12 + 0.16 * chunk.intensity
            stroke_op = 0.48 + 0.47 * chunk.intensity
            stroke_color = EMERALD_BRIGHT if chunk.intensity > 0.7 else EMERALD
            awake_rects.append(
                f'<rect x="{xx + 1:.1f}" y="{yy + 1:.1f}" width="{cell - 2:.1f}" height="{cell - 2:.1f}" '
                f'rx="{rx:g}" fill="{EMERALD}" fill-opacity="{fill_op:.2f}" '
                f'stroke="{stroke_color}" stroke-width="1.5" stroke-opacity="{stroke_op:.2f}"/>'
            )

    return (
        f'<path d="{" ".join(lines)}" stroke="{line_color}" stroke-width="1" opacity="0.85"/>'
        f'<path d="{" ".join(ticks)}" stroke="{tick_color}" stroke-width="1" opacity="0.6"/>'
        + "\n".join(awake_rects)
    )


def render_svg(
    svg_text: str, out_png: Path, width: int, height: int, tmp_dir: Path
) -> None:
    svg_path = tmp_dir / f"{out_png.stem}.svg"
    svg_path.write_text(svg_text, encoding="utf-8")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            RSVG_CONVERT,
            "-w",
            str(width),
            "-h",
            str(height),
            "-o",
            str(out_png),
            str(svg_path),
        ],
        check=True,
    )
    rel = out_png.relative_to(REPO_ROOT)
    print(f"rendered {rel} ({width}x{height}, {out_png.stat().st_size:,} bytes)")


def build_preview_svg() -> str:
    w, h = 1280, 720
    ground = "#0B100F"
    cell = 48.0
    cols, rows = 27, 15
    gx, gy = 0.0, 0.0

    grid = sample_grid(terrain_height, 160, 90, u0=0.05, u1=1.0, v0=0.0, v1=1.0)
    levels = [0.22 + i * 0.082 for i in range(10)]
    contours = topo_contour_layers(
        grid,
        0,
        0,
        w,
        h,
        levels,
        minor_color="#172220",
        index_color="#263733",
        minor_w=1.0,
        index_w=1.55,
        index_every=3,
        minor_op=0.88,
        index_op=0.96,
    )
    river_d = river_path_d(0, 0, w, h, steps=110, u0=0.05, u1=1.0)

    awake = (
        AwakeChunk(14, 7, 0.34),
        AwakeChunk(15, 6, 0.56),
        AwakeChunk(16, 6, 0.86),
        AwakeChunk(17, 6, 0.70),
        AwakeChunk(15, 7, 0.94),
        AwakeChunk(16, 7, 1.00),
        AwakeChunk(17, 7, 0.88),
        AwakeChunk(15, 8, 0.68),
        AwakeChunk(16, 8, 0.86),
        AwakeChunk(17, 8, 0.50),
        AwakeChunk(18, 6, 0.34),
        AwakeChunk(19, 5, 0.30),
        AwakeChunk(20, 4, 0.36),
        AwakeChunk(21, 3, 0.80),
        AwakeChunk(22, 3, 0.96),
        AwakeChunk(23, 3, 0.56),
        AwakeChunk(21, 4, 0.62),
        AwakeChunk(22, 4, 0.72),
        AwakeChunk(22, 2, 0.44),
        AwakeChunk(18, 8, 0.30),
        AwakeChunk(19, 9, 0.36),
        AwakeChunk(20, 10, 0.54),
        AwakeChunk(21, 10, 0.90),
        AwakeChunk(22, 10, 0.68),
        AwakeChunk(21, 11, 0.74),
        AwakeChunk(22, 11, 0.42),
    )

    def cell_center(c: int, r: int) -> tuple[float, float]:
        return (gx + (c + 0.5) * cell, gy + (r + 0.5) * cell)

    c_main = cell_center(16, 7)
    c_north = cell_center(22, 3)
    c_south = cell_center(21, 10)

    vx, vy, vw, vh = 374.0, 74.0, 116.0, 116.0

    fx, fy, fw, fh = 24.0, 24.0, 1232.0, 672.0
    reg_arm = 11.0
    frame_reg = (
        f"M{fx:.1f},{fy + reg_arm:.1f}V{fy:.1f}H{fx + reg_arm:.1f} "
        f"M{fx + fw - reg_arm:.1f},{fy:.1f}H{fx + fw:.1f}V{fy + reg_arm:.1f} "
        f"M{fx + fw:.1f},{fy + fh - reg_arm:.1f}V{fy + fh:.1f}H{fx + fw - reg_arm:.1f} "
        f"M{fx + reg_arm:.1f},{fy + fh:.1f}H{fx:.1f}V{fy + fh - reg_arm:.1f}"
    )

    coord_ticks: list[str] = []
    for idx, label in enumerate(("00", "04", "08", "12", "16")):
        tx = 240.0 + idx * 192.0
        coord_ticks.append(
            f'<path d="M{tx:.1f},{fy:.1f}v7" stroke="#314941" stroke-width="1"/>'
            f'<text x="{tx:.1f}" y="{fy + 20:.1f}" text-anchor="middle" '
            f'font-family="{MONO}" font-size="11" font-weight="500" fill="#496159">{label}</text>'
        )

    dim_ticks = (
        f"M{vx:.1f},{vy - 8:.1f}v5 M{vx + vw:.1f},{vy - 8:.1f}v5 "
        f"M{vx:.1f},{vy - 5.5:.1f}H{vx + vw:.1f} "
        f"M{vx - 8:.1f},{vy:.1f}h5 M{vx - 8:.1f},{vy + vh:.1f}h5 "
        f"M{vx - 5.5:.1f},{vy:.1f}V{vy + vh:.1f}"
    )

    meta_line = meta_line_svg(
        68,
        654,
        ("1600×1600 map", "32×32 chunks", "40× vanilla area"),
        text_color="#9EB2AA",
        sep_color="#384B44",
        accent_index=-1,
        accent_color=EMERALD_BRIGHT,
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <filter id="b-glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="6.5" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <radialGradient id="b-ambient" cx="50%" cy="50%" r="55%">
      <stop offset="0%" stop-color="{EMERALD}" stop-opacity="0.18"/>
      <stop offset="55%" stop-color="{EMERALD}" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="{EMERALD}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="b-clearing" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{ground}" stop-opacity="0.98"/>
      <stop offset="46%" stop-color="{ground}" stop-opacity="0.94"/>
      <stop offset="72%" stop-color="{ground}" stop-opacity="0.62"/>
      <stop offset="100%" stop-color="{ground}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="b-key-clearing" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{ground}" stop-opacity="0.86"/>
      <stop offset="60%" stop-color="{ground}" stop-opacity="0.54"/>
      <stop offset="100%" stop-color="{ground}" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <rect width="{w}" height="{h}" fill="{ground}"/>
  {contours}
  <path d="{river_d}" fill="none" stroke="#102B3D" stroke-width="20" stroke-linecap="round" opacity="0.92"/>
  <path d="{river_d}" fill="none" stroke="#225374" stroke-width="5" stroke-linecap="round" opacity="0.92"/>
  <ellipse cx="{c_main[0]:.1f}" cy="{c_main[1]:.1f}" rx="390" ry="290" fill="url(#b-ambient)"/>
  {chunk_grid_svg(gx, gy, cols, rows, cell, awake, line_color="#141D1B", tick_color="#23332F", rx=1)}

  <path d="M{c_main[0]:.1f},{c_main[1]:.1f} Q{gx + 19.6 * cell:.1f},{gy + 4.8 * cell:.1f} {c_north[0]:.1f},{c_north[1]:.1f}" fill="none" stroke="{EMERALD_BRIGHT}" stroke-width="2" stroke-dasharray="6 5" opacity="0.88"/>
  <path d="M{c_main[0]:.1f},{c_main[1]:.1f} Q{gx + 18.8 * cell:.1f},{gy + 9.2 * cell:.1f} {c_south[0]:.1f},{c_south[1]:.1f}" fill="none" stroke="{EMERALD_BRIGHT}" stroke-width="2" stroke-dasharray="6 5" opacity="0.88"/>

  <g>
    <path d="{dim_ticks}" fill="none" stroke="#3D544C" stroke-width="1"/>
    <rect x="{vx:.1f}" y="{vy:.1f}" width="{vw:.1f}" height="{vh:.1f}" fill="{ground}" fill-opacity="0.58" stroke="#536E64" stroke-width="1.4" stroke-dasharray="6 4"/>
    <text x="{vx + vw / 2:.1f}" y="{vy + vh / 2 - 4:.1f}" text-anchor="middle" font-family="{MONO}" font-size="13.5" font-weight="600" fill="#CFE0D9">250×250</text>
    <text x="{vx + vw / 2:.1f}" y="{vy + vh / 2 + 15:.1f}" text-anchor="middle" font-family="{SANS}" font-size="12.5" font-weight="400" fill="#88A097">Vanilla map</text>
  </g>

  <g filter="url(#b-glow)">
    {corner_reticle(c_main[0], c_main[1], 24, 7, EMERALD_BRIGHT, sw=2.2)}
    {colony_beacon_svg(c_main[0], c_main[1], 16, EMERALD_BRIGHT, ground)}
    <polygon points="{c_north[0]:.1f},{c_north[1] - 9.5:.1f} {c_north[0] + 9.5:.1f},{c_north[1]:.1f} {c_north[0]:.1f},{c_north[1] + 9.5:.1f} {c_north[0] - 9.5:.1f},{c_north[1]:.1f}" fill="{EMERALD_BRIGHT}"/>
    <polygon points="{c_south[0]:.1f},{c_south[1] - 9.5:.1f} {c_south[0] + 9.5:.1f},{c_south[1]:.1f} {c_south[0]:.1f},{c_south[1] + 9.5:.1f} {c_south[0] - 9.5:.1f},{c_south[1]:.1f}" fill="{EMERALD_BRIGHT}"/>
  </g>

  <ellipse cx="215" cy="575" rx="540" ry="290" fill="url(#b-clearing)"/>
  <ellipse cx="1110" cy="650" rx="170" ry="52" fill="url(#b-key-clearing)"/>

  <rect x="{fx:.1f}" y="{fy:.1f}" width="{fw:.1f}" height="{fh:.1f}" fill="none" stroke="#1D2B27" stroke-width="1"/>
  <path d="{frame_reg}" fill="none" stroke="#365047" stroke-width="1.5" stroke-linecap="square"/>
  {"".join(coord_ticks)}

  {awake_tile_logo_group(64, 60, 64)}
  <text x="64" y="506" font-family="{SANS}" font-size="118" font-weight="700" fill="#F2F6F4" letter-spacing="-0.04em">Vast</text>
  <rect x="68" y="528" width="56" height="4" rx="0" fill="{EMERALD_BRIGHT}"/>
  <text x="68" y="570" font-family="{SANS}" font-size="25" font-weight="400" fill="#B2C2BC">Huge maps that stay playable.</text>
  <text x="68" y="604" font-family="{SANS}" font-size="16" font-weight="400" fill="#7F948D">Quiet 32×32 chunks sleep until colonists, fire, or your camera arrive.</text>
  {meta_line}

  <g>
    <rect x="1002" y="644" width="10" height="10" rx="1" fill="{EMERALD}" fill-opacity="0.34" stroke="{EMERALD_BRIGHT}" stroke-width="1.2"/>
    <text x="1020" y="654" font-family="{MONO}" font-size="13" font-weight="500" fill="#B2C2BC">Awake chunk</text>
    <rect x="1136" y="644" width="10" height="10" rx="1" fill="{ground}" stroke="#334840" stroke-width="1.2"/>
    <text x="1154" y="654" font-family="{MONO}" font-size="13" font-weight="500" fill="#7F948D">Sleeping</text>
  </g>
</svg>"""


def build_thumbnail_svg() -> str:
    w, h = 512, 512
    cell = 64
    cols, rows = 8, 8
    grid = sample_grid(terrain_height, 70, 70, u0=0.25, u1=1.0, v0=0.1, v1=0.95)
    levels = [0.22 + i * 0.09 for i in range(9)]
    contours = topo_contour_layers(
        grid,
        0,
        0,
        w,
        h,
        levels,
        minor_color="#202733",
        index_color="#2E3848",
        minor_w=1.2,
        index_w=1.8,
        index_every=3,
        minor_op=0.8,
        index_op=0.9,
    )
    awake = (
        AwakeChunk(4, 4, 0.72),
        AwakeChunk(5, 4, 0.92),
        AwakeChunk(6, 4, 0.65),
        AwakeChunk(3, 5, 0.45),
        AwakeChunk(4, 5, 1.00),
        AwakeChunk(5, 5, 0.94),
        AwakeChunk(6, 5, 0.78),
        AwakeChunk(4, 6, 0.68),
        AwakeChunk(5, 6, 0.85),
        AwakeChunk(6, 2, 0.75),
        AwakeChunk(6, 3, 0.42),
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <radialGradient id="b-th-tl" cx="20%" cy="18%" r="65%">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="0.96"/>
      <stop offset="56%" stop-color="{DARK_BG}" stop-opacity="0.82"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="b-th-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{EMERALD}" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="{EMERALD}" stop-opacity="0"/>
    </radialGradient>
    <filter id="b-th-bloom" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="5" result="b"/>
      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
  </defs>

  <rect width="{w}" height="{h}" fill="{DARK_BG}"/>
  {contours}
  <ellipse cx="320" cy="340" rx="190" ry="170" fill="url(#b-th-glow)"/>
  {chunk_grid_svg(0, 0, cols, rows, cell, awake, line_color="#1B212B", tick_color="#2C3545")}

  <path d="M288,352 L416,160" fill="none" stroke="{EMERALD_BRIGHT}" stroke-width="3" stroke-dasharray="8 6" opacity="0.85"/>
  <g filter="url(#b-th-bloom)">
    {colony_beacon_svg(288, 352, 20, EMERALD_BRIGHT, DARK_BG)}
    <polygon points="416,149 427,160 416,171 405,160" fill="{EMERALD_BRIGHT}"/>
  </g>

  <rect width="{w}" height="{h}" fill="url(#b-th-tl)"/>
  {awake_tile_logo_group(28, 28, 104)}
  <text x="38" y="206" font-family="{SANS}" font-size="76" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">Vast</text>
  <rect x="42" y="228" width="48" height="5" rx="2.5" fill="{EMERALD_BRIGHT}"/>
  <text x="42" y="262" font-family="{MONO}" font-size="16" font-weight="600" fill="{DARK_SUB}" letter-spacing="0.06em">32×32 CHUNKS</text>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" fill="none" stroke="#26303E" stroke-width="2"/>
</svg>"""


def build_section_header_svg(spec: SectionSpec) -> str:
    grid = sample_grid(
        banner_height,
        140,
        26,
        u0=0.35 + spec.u_offset,
        u1=1.0 + spec.u_offset,
        v0=0.0,
        v1=1.0,
    )
    levels = [0.24 + i * 0.088 for i in range(8)]
    contours = topo_contour_layers(
        grid,
        HEADER_GRID_X,
        0,
        BANNER_W - HEADER_GRID_X,
        BANNER_H,
        levels,
        minor_color="#202733",
        index_color="#2E394A",
        minor_w=1.5,
        index_w=2.4,
        index_every=3,
        minor_op=0.75,
        index_op=0.9,
    )

    def cell_center(col: int, row: int) -> tuple[float, float]:
        return (
            HEADER_GRID_X + (col + 0.5) * HEADER_CELL,
            (row + 0.5) * HEADER_CELL,
        )

    total_w = sum(c.intensity for c in spec.awake)
    glow_x = (
        sum(cell_center(c.col, c.row)[0] * c.intensity for c in spec.awake) / total_w
    )
    glow_y = (
        sum(cell_center(c.col, c.row)[1] * c.intensity for c in spec.awake) / total_w
    )

    cx, cy = cell_center(*spec.colony)
    marker_parts: list[str] = []
    if spec.outpost is not None:
        ox, oy = cell_center(*spec.outpost)
        marker_parts.append(
            f'<path d="M{cx:.1f},{cy:.1f} L{ox:.1f},{oy:.1f}" '
            f'stroke="{EMERALD_BRIGHT}" stroke-width="3" stroke-dasharray="10 8" opacity="0.85"/>'
        )
        marker_parts.append(
            colony_beacon_svg(cx, cy, 22, EMERALD_BRIGHT, DARK_BG)
        )
        marker_parts.append(
            f'<polygon points="{ox:.1f},{oy - 12:.1f} {ox + 12:.1f},{oy:.1f} '
            f'{ox:.1f},{oy + 12:.1f} {ox - 12:.1f},{oy:.1f}" fill="{EMERALD_BRIGHT}"/>'
        )
    else:
        marker_parts.append(
            colony_beacon_svg(cx, cy, 22, EMERALD_BRIGHT, DARK_BG)
        )

    fade_opaque_pct = 100.0 * 1040 / 1408

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{BANNER_W}" height="{BANNER_H}" viewBox="0 0 {BANNER_W} {BANNER_H}">
  <defs>
    {banner_clip_def()}
    <linearGradient id="b-hdr-fade" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="{fade_opaque_pct:.2f}%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="b-hdr-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{EMERALD}" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="{EMERALD}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="b-hdr-logo-halo" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="0.96"/>
      <stop offset="68%" stop-color="{DARK_BG}" stop-opacity="0.86"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <g clip-path="url(#banner-clip)">
    <rect width="{BANNER_W}" height="{BANNER_H}" fill="{DARK_BG}"/>
    <ellipse cx="{glow_x:.1f}" cy="{glow_y:.1f}" rx="380" ry="220" fill="url(#b-hdr-glow)"/>
    {contours}
    {chunk_grid_svg(HEADER_GRID_X, 0, HEADER_COLS, HEADER_ROWS, HEADER_CELL, spec.awake, line_color="#1D2430", tick_color="#2D3747")}
    {"".join(marker_parts)}
    <rect x="0" y="0" width="1408" height="{BANNER_H}" fill="url(#b-hdr-fade)"/>

    <rect x="108" y="136" width="8" height="106" rx="4" fill="{EMERALD_BRIGHT}"/>
    <text x="148" y="232" font-family="{SANS}" font-size="119" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">{spec.title}</text>

    <circle cx="2294" cy="192" r="126" fill="url(#b-hdr-logo-halo)"/>
    {awake_tile_logo_group(2196, 94, 196)}
  </g>
  {banner_border_rect()}
</svg>"""


def build_card_svg() -> str:
    cell = 96
    gx, cols, rows = 1408, 12, 4
    grid = sample_grid(banner_height, 120, 26, u0=0.45, u1=1.0, v0=0.0, v1=1.0)
    levels = [0.24 + i * 0.088 for i in range(8)]
    contours = topo_contour_layers(
        grid,
        gx,
        0,
        BANNER_W - gx,
        BANNER_H,
        levels,
        minor_color="#202733",
        index_color="#2C3646",
        minor_w=1.4,
        index_w=2.1,
        index_every=3,
        minor_op=0.7,
        index_op=0.84,
    )
    awake = (
        AwakeChunk(4, 1, 0.65),
        AwakeChunk(5, 1, 0.95),
        AwakeChunk(6, 1, 0.72),
        AwakeChunk(5, 2, 1.00),
        AwakeChunk(6, 2, 0.80),
        AwakeChunk(7, 2, 0.45),
        AwakeChunk(9, 1, 0.78),
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{BANNER_W}" height="{BANNER_H}" viewBox="0 0 {BANNER_W} {BANNER_H}">
  <defs>
    {banner_clip_def()}
    <linearGradient id="b-card-fade" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="45%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="b-card-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{EMERALD}" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="{EMERALD}" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <g clip-path="url(#banner-clip)">
    <rect width="{BANNER_W}" height="{BANNER_H}" fill="{DARK_BG}"/>
    <ellipse cx="1950" cy="192" rx="380" ry="240" fill="url(#b-card-glow)"/>
    {contours}
    {chunk_grid_svg(gx, 0, cols, rows, cell, awake, line_color="#1D2430", tick_color="#2D3747")}
    <path d="M1936,240 L2320,144" stroke="{EMERALD_BRIGHT}" stroke-width="3" stroke-dasharray="10 8" opacity="0.8"/>
    {colony_beacon_svg(1936, 240, 22, EMERALD_BRIGHT, DARK_BG)}
    <polygon points="2320,132 2332,144 2320,156 2308,144" fill="{EMERALD_BRIGHT}"/>
    <rect x="1408" y="0" width="560" height="{BANNER_H}" fill="url(#b-card-fade)"/>

    {awake_tile_logo_group(163, 56, 272)}
    <text x="580" y="188" font-family="{SANS}" font-size="105" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">Vast</text>
    <text x="584" y="276" font-family="{SANS}" font-size="59" font-weight="400" fill="{DARK_SUB}" letter-spacing="0.01em">Huge maps that stay playable</text>
  </g>
  {banner_border_rect()}
</svg>"""


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


@dataclass(frozen=True)
class PngInfo:
    width: int
    height: int
    bit_depth: int
    color_type: int
    byte_size: int
    pixels: dict[tuple[int, int], tuple[int, ...]]


def read_png_info(
    path: Path, sample_coords: Sequence[tuple[int, int]] = ()
) -> PngInfo:
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path}: invalid PNG signature")

    pos = 8
    width = height = bit_depth = color_type = interlace = -1
    idat_chunks: list[bytes] = []
    while pos + 8 <= len(raw):
        length, ctype = struct.unpack(">I4s", raw[pos : pos + 8])
        data_start = pos + 8
        data_end = data_start + length
        chunk_data = raw[data_start:data_end]
        pos = data_end + 4
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _, _, interlace = struct.unpack(
                ">IIBBBBB", chunk_data
            )
        elif ctype == b"IDAT":
            idat_chunks.append(chunk_data)
        elif ctype == b"IEND":
            break

    pixels: dict[tuple[int, int], tuple[int, ...]] = {}
    if sample_coords:
        if bit_depth != 8 or interlace != 0:
            raise ValueError(
                f"{path}: unsupported bit_depth={bit_depth} interlace={interlace}"
            )
        channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type]
        stride = width * channels
        decompressed = zlib.decompress(b"".join(idat_chunks))
        max_y = max(y for _, y in sample_coords)
        coords_by_row: dict[int, list[int]] = defaultdict(list)
        for x, y in sample_coords:
            coords_by_row[y].append(x)

        prev_row = bytearray(stride)
        offset = 0
        for y in range(max_y + 1):
            flt = decompressed[offset]
            offset += 1
            scan = decompressed[offset : offset + stride]
            offset += stride
            cur = bytearray(stride)
            if flt == 0:
                cur[:] = scan
            elif flt == 1:
                for i in range(stride):
                    left = cur[i - channels] if i >= channels else 0
                    cur[i] = (scan[i] + left) & 0xFF
            elif flt == 2:
                for i in range(stride):
                    cur[i] = (scan[i] + prev_row[i]) & 0xFF
            elif flt == 3:
                for i in range(stride):
                    left = cur[i - channels] if i >= channels else 0
                    up = prev_row[i]
                    cur[i] = (scan[i] + ((left + up) >> 1)) & 0xFF
            elif flt == 4:
                for i in range(stride):
                    left = cur[i - channels] if i >= channels else 0
                    up = prev_row[i]
                    up_left = prev_row[i - channels] if i >= channels else 0
                    cur[i] = (scan[i] + _paeth(left, up, up_left)) & 0xFF
            else:
                raise ValueError(f"{path}: unknown PNG filter {flt} at row {y}")

            if y in coords_by_row:
                for x in coords_by_row[y]:
                    start = x * channels
                    pixels[(x, y)] = tuple(cur[start : start + channels])
            prev_row = cur

    return PngInfo(
        width=width,
        height=height,
        bit_depth=bit_depth,
        color_type=color_type,
        byte_size=len(raw),
        pixels=pixels,
    )


def generate_all() -> None:
    with tempfile.TemporaryDirectory(prefix="vast_svg_") as tmp:
        tmp_dir = Path(tmp)
        render_mod_icon(tmp_dir)
        render_svg(build_preview_svg(), VAST_DIR / "Preview.png", 1280, 720, tmp_dir)
        render_svg(build_thumbnail_svg(), VAST_DIR / "Thumbnail.png", 512, 512, tmp_dir)
        for spec in SECTIONS:
            render_svg(
                build_section_header_svg(spec),
                VAST_DIR / f"SectionHeader{spec.key}.png",
                BANNER_W,
                BANNER_H,
                tmp_dir,
            )
        render_svg(
            build_card_svg(),
            SHARED_DIR / "CardVast.png",
            BANNER_W,
            BANNER_H,
            tmp_dir,
        )


def check_all() -> bool:
    errors: list[str] = []

    def check_file(
        path: Path,
        exp_w: int,
        exp_h: int,
        *,
        require_rgba: bool = False,
        rounded_corners: bool = False,
        max_bytes: int | None = None,
    ) -> None:
        rel = path.relative_to(REPO_ROOT)
        if not path.exists():
            errors.append(f"MISSING {rel}")
            return
        center = (exp_w // 2, exp_h // 2)
        coords: tuple[tuple[int, int], ...] = (
            ((0, 0), (exp_w - 1, 0), (0, exp_h - 1), (exp_w - 1, exp_h - 1), center)
            if rounded_corners
            else ()
        )
        info = read_png_info(path, sample_coords=coords)
        file_errs: list[str] = []
        if (info.width, info.height) != (exp_w, exp_h):
            file_errs.append(f"dims {info.width}x{info.height} != {exp_w}x{exp_h}")
        if require_rgba and info.color_type != 6:
            file_errs.append(f"color_type {info.color_type} != 6 (RGBA)")
        if max_bytes is not None and info.byte_size >= max_bytes:
            file_errs.append(f"size {info.byte_size:,} >= {max_bytes:,}")
        alpha_note = ""
        if rounded_corners and info.color_type == 6:
            corners = (
                (0, 0),
                (exp_w - 1, 0),
                (0, exp_h - 1),
                (exp_w - 1, exp_h - 1),
            )
            for cx, cy in corners:
                a = info.pixels[(cx, cy)][3]
                if a != 0:
                    file_errs.append(f"corner ({cx},{cy}) alpha={a} != 0")
            center_a = info.pixels[center][3]
            if center_a != 255:
                file_errs.append(f"center ({center[0]},{center[1]}) alpha={center_a} != 255")
            alpha_note = (
                f", corner(0,0) alpha={info.pixels[(0, 0)][3]}, "
                f"center({center[0]},{center[1]}) alpha={center_a}"
            )

        status = "FAIL" if file_errs else "OK"
        ctype_name = {2: "RGB", 6: "RGBA"}.get(info.color_type, f"type={info.color_type}")
        print(
            f"[{status}] {rel}: {info.width}x{info.height} {ctype_name}, "
            f"{info.byte_size:,} bytes{alpha_note}"
        )
        for err in file_errs:
            errors.append(f"{rel}: {err}")

    check_file(
        VAST_DIR / "Preview.png", 1280, 720, max_bytes=PREVIEW_MAX_BYTES
    )
    check_file(VAST_DIR / "Thumbnail.png", 512, 512)
    check_file(
        VAST_DIR / "ModIcon.png",
        256,
        256,
        require_rgba=True,
        rounded_corners=True,
    )
    for spec in SECTIONS:
        check_file(
            VAST_DIR / f"SectionHeader{spec.key}.png",
            BANNER_W,
            BANNER_H,
            require_rgba=True,
            rounded_corners=True,
        )
    check_file(
        SHARED_DIR / "CardVast.png",
        BANNER_W,
        BANNER_H,
        require_rgba=True,
        rounded_corners=True,
    )

    if errors:
        print("\nFAILED CHECKS:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return False
    print("\nAll 12 Vast assets verified.")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate and verify Direction B Steam Workshop assets for Vast."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify all 12 generated Vast assets without re-rendering.",
    )
    args = parser.parse_args()

    if not args.check:
        generate_all()
    return 0 if check_all() else 1


if __name__ == "__main__":
    raise SystemExit(main())
