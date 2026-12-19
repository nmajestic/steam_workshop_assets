#!/usr/bin/env python3
"""Generate and verify Direction A Steam Workshop assets for Depth.

Uses Python 3 stdlib and /usr/bin/rsvg-convert (via workshop_common). Intermediate
SVGs live inside a TemporaryDirectory so no stray .svg files are left in the repo.

Usage:
  python3 scripts/generate_depth.py          # render all 12 Depth assets and verify
  python3 scripts/generate_depth.py --check  # verify existing assets without rendering
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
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
    iso_poly,
    iso_pt,
    meta_line_svg,
    render_svg,
)

DEPTH_DIR = REPO_ROOT / "depth"
DEPTH_ORANGE = "#FF7A1A"
DEPTH_BRIGHT = "#FFA048"

BANNER_Z_LEVELS: tuple[int, ...] = (2, 1, 0, -1, -2)


@dataclass(frozen=True)
class DepthSectionSpec:
    key: str
    title: str
    active_z: int
    stack_dx: int

    def __post_init__(self) -> None:
        if self.active_z not in BANNER_Z_LEVELS:
            raise ValueError(
                f"{self.key}: active_z {self.active_z} outside {BANNER_Z_LEVELS}"
            )


SECTIONS: tuple[DepthSectionSpec, ...] = (
    DepthSectionSpec("Overview", "Overview", 0, 0),
    DepthSectionSpec("Features", "Features", 1, -18),
    DepthSectionSpec("Installation", "Installation", -1, 16),
    DepthSectionSpec("Compatibility", "Compatibility", 2, -10),
    DepthSectionSpec("FAQ", "FAQ", -2, 22),
    DepthSectionSpec("OtherMods", "Other Mods", 1, 10),
    DepthSectionSpec("Development", "Development", -1, -14),
    DepthSectionSpec("Credits", "Credits", 0, 12),
)


def depth_logo_a(x: float, y: float, size: float) -> str:
    """Isometric Z-Stack mark: three floor rhombuses pierced by an orange shaft."""
    slabs = (
        (178, "#232B3A", "#475569"),
        (128, "#3B475C", "#CBD5E1"),
        (78, "#2B3648", "#7C8EA8"),
    )
    parts: list[str] = []
    for cy, fill, stroke in slabs:
        parts.append(
            f'<polygon points="128,{cy - 40} 220,{cy} 128,{cy + 40} 36,{cy}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="7" stroke-linejoin="round"/>'
        )
    parts.append(
        f'<line x1="128" y1="54" x2="128" y2="202" stroke="{DEPTH_ORANGE}" '
        f'stroke-width="14" stroke-linecap="round"/>'
    )
    for cy in (78, 128, 178):
        parts.append(
            f'<circle cx="128" cy="{cy}" r="11" fill="{DEPTH_BRIGHT}" '
            f'stroke="#111317" stroke-width="3"/>'
        )
    scale = size / 256.0
    return (
        f'<g transform="translate({x:.2f},{y:.2f}) scale({scale:.5f})">'
        f'{"".join(parts)}</g>'
    )


def _iso_slab(
    cx: float,
    cy: float,
    z: float,
    fill: str,
    stroke: str,
    *,
    grid_stroke: str = "#2B3445",
    side_fill: str = "#11151E",
    thickness: float = 10.0,
    tile_w: float = 48.0,
    tile_h: float = 24.0,
    cols: int = 5,
    rows: int = 5,
    sw: float = 1.4,
    fill_op: float = 0.90,
) -> str:
    p0 = iso_pt(cx, cy, 0, 0, z, tile_w=tile_w, tile_h=tile_h)
    p1 = iso_pt(cx, cy, cols, 0, z, tile_w=tile_w, tile_h=tile_h)
    p2 = iso_pt(cx, cy, cols, rows, z, tile_w=tile_w, tile_h=tile_h)
    p3 = iso_pt(cx, cy, 0, rows, z, tile_w=tile_w, tile_h=tile_h)
    p1b = (p1[0], p1[1] + thickness)
    p2b = (p2[0], p2[1] + thickness)
    p3b = (p3[0], p3[1] + thickness)

    grid_lines: list[str] = []
    for c in range(1, cols):
        a = iso_pt(cx, cy, c, 0, z, tile_w=tile_w, tile_h=tile_h)
        b = iso_pt(cx, cy, c, rows, z, tile_w=tile_w, tile_h=tile_h)
        grid_lines.append(f"M{a[0]:.1f},{a[1]:.1f} L{b[0]:.1f},{b[1]:.1f}")
    for r in range(1, rows):
        a = iso_pt(cx, cy, 0, r, z, tile_w=tile_w, tile_h=tile_h)
        b = iso_pt(cx, cy, cols, r, z, tile_w=tile_w, tile_h=tile_h)
        grid_lines.append(f"M{a[0]:.1f},{a[1]:.1f} L{b[0]:.1f},{b[1]:.1f}")

    return (
        f'<polygon points="{iso_poly((p3, p2, p2b, p3b))}" fill="{side_fill}" '
        f'stroke="{stroke}" stroke-width="0.9" opacity="0.95"/>'
        f'<polygon points="{iso_poly((p2, p1, p1b, p2b))}" fill="{side_fill}" '
        f'opacity="0.72" stroke="{stroke}" stroke-width="0.9"/>'
        f'<polygon points="{iso_poly((p0, p1, p2, p3))}" fill="{fill}" '
        f'fill-opacity="{fill_op:.2f}" stroke="{stroke}" stroke-width="{sw}"/>'
        f'<path d="{" ".join(grid_lines)}" fill="none" stroke="{grid_stroke}" '
        f'stroke-width="0.9" opacity="0.72"/>'
    )


def _iso_cell(
    cx: float,
    cy: float,
    u: float,
    v: float,
    z: float,
    fill: str,
    stroke: str = "none",
    *,
    tile_w: float = 48.0,
    tile_h: float = 24.0,
    fill_op: float = 1.0,
    sw: float = 1.0,
) -> str:
    pts = (
        iso_pt(cx, cy, u, v, z, tile_w=tile_w, tile_h=tile_h),
        iso_pt(cx, cy, u + 1, v, z, tile_w=tile_w, tile_h=tile_h),
        iso_pt(cx, cy, u + 1, v + 1, z, tile_w=tile_w, tile_h=tile_h),
        iso_pt(cx, cy, u, v + 1, z, tile_w=tile_w, tile_h=tile_h),
    )
    st_attr = f'stroke="{stroke}" stroke-width="{sw}"' if stroke != "none" else ""
    return (
        f'<polygon points="{iso_poly(pts)}" fill="{fill}" '
        f'fill-opacity="{fill_op:.2f}" {st_attr}/>'
    )


def _iso_wall_strip(
    cx: float,
    cy: float,
    u0: float,
    v0: float,
    u1: float,
    v1: float,
    z: float,
    wall_h: float,
    *,
    tile_w: float,
    tile_h: float,
    fill: str = "#94A3B8",
    fill_op: float = 0.14,
    stroke: str = "#CBD5E1",
    sw: float = 1.2,
    stroke_op: float = 0.72,
) -> str:
    b0 = iso_pt(cx, cy, u0, v0, z, tile_w=tile_w, tile_h=tile_h)
    b1 = iso_pt(cx, cy, u1, v1, z, tile_w=tile_w, tile_h=tile_h)
    t1 = (b1[0], b1[1] - wall_h)
    t0 = (b0[0], b0[1] - wall_h)
    return (
        f'<polygon points="{iso_poly((b0, b1, t1, t0))}" fill="{fill}" fill-opacity="{fill_op:.2f}"/>'
        f'<polyline points="{iso_poly((b0, t0, t1, b1))}" fill="none" stroke="{stroke}" '
        f'stroke-width="{sw}" stroke-opacity="{stroke_op:.2f}" stroke-linejoin="miter"/>'
    )


def _iso_diamond_collar(
    cx: float,
    cy: float,
    u: float,
    v: float,
    z: float,
    *,
    tile_w: float,
    tile_h: float,
) -> str:
    outer = (
        iso_pt(cx, cy, u - 0.18, v - 0.18, z, tile_w=tile_w, tile_h=tile_h),
        iso_pt(cx, cy, u + 0.18, v - 0.18, z, tile_w=tile_w, tile_h=tile_h),
        iso_pt(cx, cy, u + 0.18, v + 0.18, z, tile_w=tile_w, tile_h=tile_h),
        iso_pt(cx, cy, u - 0.18, v + 0.18, z, tile_w=tile_w, tile_h=tile_h),
    )
    inner = (
        iso_pt(cx, cy, u - 0.08, v - 0.08, z, tile_w=tile_w, tile_h=tile_h),
        iso_pt(cx, cy, u + 0.08, v - 0.08, z, tile_w=tile_w, tile_h=tile_h),
        iso_pt(cx, cy, u + 0.08, v + 0.08, z, tile_w=tile_w, tile_h=tile_h),
        iso_pt(cx, cy, u - 0.08, v + 0.08, z, tile_w=tile_w, tile_h=tile_h),
    )
    return (
        f'<polygon points="{iso_poly(outer)}" fill="#12161E" stroke="{DEPTH_BRIGHT}" stroke-width="1.5"/>'
        f'<polygon points="{iso_poly(inner)}" fill="{DEPTH_ORANGE}"/>'
    )


def build_preview_svg() -> str:
    mark_group = depth_logo_a(68, 64, 68)
    meta_line = meta_line_svg(
        68,
        650,
        ("9 Z-levels", "-3 to +5", "See-through voids"),
        text_color="#A1AAB8",
        sep_color="#3E4656",
        accent_index=-1,
        accent_color=DEPTH_BRIGHT,
    )

    cx, cy = 872.0, 264.0
    tw, th = 54.0, 27.0
    thickness = 12.0
    z_levels = (
        (-2, -176.0, "#171416", "#4D413D", "#292222", "#0D0A0B", 1.3, "Deep cavern"),
        (-1, -88.0, "#1B222F", "#4B5A70", "#2A3446", "#0F131B", 1.4, "Basement"),
        (0, 0.0, "#263244", "#94A3B8", "#384760", "#151C27", 2.2, "Surface"),
        (1, 88.0, "#212B3B", "#5B6D86", "#313F54", "#121823", 1.5, "Second floor"),
        (2, 176.0, "#2B374C", "#788CA8", "#3C4B64", "#17202E", 1.5, "Upper loft"),
    )

    datum_rules: list[str] = []
    for lvl, z, *_ in z_levels:
        ly = iso_pt(cx, cy, 0, 5, z, tile_w=tw, tile_h=th)[1]
        grad_id = "da-datum-zero" if lvl == 0 else ("da-datum-deep" if lvl == -2 else "da-datum-std")
        sw = 1.2 if lvl == 0 else 1.0
        datum_rules.append(
            f'<line x1="0" y1="{ly:.1f}" x2="{PREVIEW_W}" y2="{ly:.1f}" '
            f'stroke="url(#{grad_id})" stroke-width="{sw}"/>'
        )

    axis_lines = (
        f'<line x1="{cx:.1f}" y1="0" x2="{cx:.1f}" y2="{PREVIEW_H}" stroke="#334155" stroke-width="1" opacity="0.16"/>'
        f'<line x1="{cx - 135:.1f}" y1="0" x2="{cx - 135:.1f}" y2="{PREVIEW_H}" stroke="#334155" stroke-width="1" opacity="0.09"/>'
        f'<line x1="{cx + 135:.1f}" y1="0" x2="{cx + 135:.1f}" y2="{PREVIEW_H}" stroke="#334155" stroke-width="1" opacity="0.09"/>'
        f'<line x1="624" y1="96" x2="624" y2="624" stroke="#334155" stroke-width="1" opacity="0.12"/>'
    )

    s_bot = iso_pt(cx, cy, 2.5, 2.5, -176.0, tile_w=tw, tile_h=th)
    s_top = iso_pt(cx, cy, 2.5, 2.5, 176.0, tile_w=tw, tile_h=th)
    r_bot = iso_pt(cx, cy, 0.5, 3.5, -176.0, tile_w=tw, tile_h=th)
    r_top = iso_pt(cx, cy, 0.5, 3.5, 176.0, tile_w=tw, tile_h=th)

    layers_svg: list[str] = []
    callouts_svg: list[str] = []
    for lvl, z, fill, stroke, gstroke, sfill, sw, tag in z_levels:
        slab = _iso_slab(
            cx,
            cy,
            z,
            fill,
            stroke,
            grid_stroke=gstroke,
            side_fill=sfill,
            thickness=thickness,
            tile_w=tw,
            tile_h=th,
            cols=5,
            rows=5,
            sw=sw,
            fill_op=0.90 if lvl != 0 else 0.95,
        )
        extra = ""
        if lvl == -2:
            extra += _iso_cell(
                cx, cy, 1, 1, z, DEPTH_ORANGE, DEPTH_BRIGHT, tile_w=tw, tile_h=th, fill_op=0.34, sw=1.2
            )
            extra += _iso_cell(
                cx, cy, 2, 1, z, DEPTH_ORANGE, DEPTH_BRIGHT, tile_w=tw, tile_h=th, fill_op=0.24, sw=1.0
            )
            extra += _iso_cell(
                cx, cy, 3, 2, z, DEPTH_ORANGE, DEPTH_BRIGHT, tile_w=tw, tile_h=th, fill_op=0.22, sw=1.0
            )
            extra += _iso_cell(
                cx, cy, 1, 3, z, DEPTH_ORANGE, DEPTH_BRIGHT, tile_w=tw, tile_h=th, fill_op=0.16, sw=0.9
            )
        elif lvl == -1:
            extra += _iso_cell(
                cx, cy, 0, 1, z, "#334257", "#7486A0", tile_w=tw, tile_h=th, fill_op=0.62, sw=1.1
            )
            extra += _iso_cell(
                cx, cy, 0, 2, z, "#334257", "#7486A0", tile_w=tw, tile_h=th, fill_op=0.48, sw=1.0
            )
            extra += _iso_cell(
                cx, cy, 1, 3, z, "#334257", "#7486A0", tile_w=tw, tile_h=th, fill_op=0.62, sw=1.1
            )
            extra += _iso_cell(
                cx, cy, 2, 3, z, "#334257", "#7486A0", tile_w=tw, tile_h=th, fill_op=0.48, sw=1.0
            )
        elif lvl == 0:
            extra += _iso_cell(
                cx, cy, 3, 3, z, "#25493C", "#4ADE80", tile_w=tw, tile_h=th, fill_op=0.44, sw=1.1
            )
            extra += _iso_cell(
                cx, cy, 4, 3, z, "#25493C", "#4ADE80", tile_w=tw, tile_h=th, fill_op=0.34, sw=1.0
            )
            extra += _iso_cell(
                cx, cy, 4, 2, z, "#25493C", "#4ADE80", tile_w=tw, tile_h=th, fill_op=0.26, sw=0.9
            )
            extra += _iso_cell(
                cx, cy, 3, 1, z, "#38BDF8", "#38BDF8", tile_w=tw, tile_h=th, fill_op=0.08, sw=0.8
            )
            extra += _iso_cell(
                cx, cy, 3, 2, z, "#38BDF8", "#38BDF8", tile_w=tw, tile_h=th, fill_op=0.10, sw=0.8
            )
            extra += _iso_wall_strip(
                cx, cy, 0.0, 3.0, 3.0, 3.0, z, 15.0, tile_w=tw, tile_h=th, fill_op=0.16, stroke_op=0.78
            )
            extra += _iso_wall_strip(
                cx, cy, 3.0, 3.0, 3.0, 3.85, z, 15.0, tile_w=tw, tile_h=th, fill_op=0.19, stroke_op=0.84
            )
            extra += _iso_wall_strip(
                cx, cy, 3.0, 4.35, 3.0, 5.0, z, 15.0, tile_w=tw, tile_h=th, fill_op=0.19, stroke_op=0.84
            )
        elif lvl == 1:
            extra += _iso_cell(
                cx, cy, 3, 1, z, "#080B10", "#38BDF8", tile_w=tw, tile_h=th, fill_op=0.94, sw=1.5
            )
            extra += _iso_cell(
                cx, cy, 3, 2, z, "#080B10", "#38BDF8", tile_w=tw, tile_h=th, fill_op=0.94, sw=1.5
            )
        elif lvl == 2:
            extra += _iso_cell(
                cx, cy, 4, 0, z, "#3A4B65", "#94A3B8", tile_w=tw, tile_h=th, fill_op=0.58, sw=1.1
            )
            extra += _iso_cell(
                cx, cy, 3, 0, z, "#33425A", "#7C8FA9", tile_w=tw, tile_h=th, fill_op=0.42, sw=1.0
            )
            extra += _iso_wall_strip(
                cx, cy, 0.0, 0.0, 5.0, 0.0, z, 7.0, tile_w=tw, tile_h=th,
                fill="#8FA2BC", fill_op=0.16, stroke="#94A3B8", sw=1.2, stroke_op=0.78,
            )
            extra += _iso_wall_strip(
                cx, cy, 0.0, 0.0, 0.0, 5.0, z, 7.0, tile_w=tw, tile_h=th,
                fill="#8FA2BC", fill_op=0.11, stroke="#94A3B8", sw=1.2, stroke_op=0.72,
            )

        extra += _iso_cell(
            cx, cy, 2, 2, z, DEPTH_ORANGE, DEPTH_BRIGHT, tile_w=tw, tile_h=th, fill_op=0.34, sw=1.3
        )
        layers_svg.append(slab + extra)

        lp = iso_pt(cx, cy, 0, 5, z, tile_w=tw, tile_h=th)
        z_str = f"+{lvl}" if lvl > 0 else f"{lvl}"
        if lvl == 0:
            num_col, txt_col, ldr_col, ldr_op = "#F4F5F7", "#F4F5F7", "#CBD5E1", 0.78
        elif lvl == -2:
            num_col, txt_col, ldr_col, ldr_op = DEPTH_BRIGHT, DEPTH_BRIGHT, DEPTH_ORANGE, 0.80
        else:
            num_col, txt_col, ldr_col, ldr_op = "#94A3B8", "#8F9BB0", "#5B6B82", 0.62

        tick_x = lp[0] - 8.0
        callouts_svg.append(
            f'<line x1="624" y1="{lp[1]:.1f}" x2="{tick_x:.1f}" y2="{lp[1]:.1f}" '
            f'stroke="{ldr_col}" stroke-width="1" opacity="{ldr_op:.2f}"/>'
            f'<rect x="{tick_x - 2.0:.1f}" y="{lp[1] - 2.0:.1f}" width="4" height="4" fill="{num_col}"/>'
            f'<text x="520" y="{lp[1] + 4.5:.1f}" text-anchor="end" font-family="{MONO}" '
            f'font-size="13" font-weight="600" fill="{num_col}">{z_str}</text>'
            f'<text x="532" y="{lp[1] + 4.5:.1f}" text-anchor="start" font-family="{SANS}" '
            f'font-size="13" font-weight="{"600" if lvl in (0, -2) else "400"}" fill="{txt_col}">{tag}</text>'
        )

    v1_top = iso_pt(cx, cy, 3.5, 1.5, 88.0, tile_w=tw, tile_h=th)
    v1_bot = iso_pt(cx, cy, 3.5, 1.5, 0.0, tile_w=tw, tile_h=th)
    v2_top = iso_pt(cx, cy, 3.5, 2.5, 88.0, tile_w=tw, tile_h=th)
    v2_bot = iso_pt(cx, cy, 3.5, 2.5, 0.0, tile_w=tw, tile_h=th)
    collars_svg = "".join(
        _iso_diamond_collar(cx, cy, 2.5, 2.5, z, tile_w=tw, tile_h=th)
        for _, z, *_ in z_levels
    )
    shaft_parts = (
        f'<line x1="{r_bot[0]:.1f}" y1="{r_bot[1]:.1f}" x2="{r_top[0]:.1f}" y2="{r_top[1]:.1f}" '
        f'stroke="#38BDF8" stroke-width="1.7" stroke-dasharray="5 4" opacity="0.80"/>'
        f'<line x1="{v1_top[0]:.1f}" y1="{v1_top[1]:.1f}" x2="{v1_bot[0]:.1f}" y2="{v1_bot[1]:.1f}" '
        f'stroke="#38BDF8" stroke-width="1.4" stroke-dasharray="3 3" opacity="0.86"/>'
        f'<line x1="{v2_top[0]:.1f}" y1="{v2_top[1]:.1f}" x2="{v2_bot[0]:.1f}" y2="{v2_bot[1]:.1f}" '
        f'stroke="#38BDF8" stroke-width="1.4" stroke-dasharray="3 3" opacity="0.86"/>'
        f'<rect x="{v1_bot[0] - 2:.1f}" y="{v1_bot[1] - 2:.1f}" width="4" height="4" fill="#38BDF8" opacity="0.90"/>'
        f'<rect x="{v2_bot[0] - 2:.1f}" y="{v2_bot[1] - 2:.1f}" width="4" height="4" fill="#38BDF8" opacity="0.90"/>'
        f'<line x1="{s_bot[0]:.1f}" y1="{s_bot[1]:.1f}" x2="{s_top[0]:.1f}" y2="{s_top[1]:.1f}" '
        f'stroke="{DEPTH_ORANGE}" stroke-width="3.4" opacity="0.95"/>'
        f'<line x1="{s_bot[0]:.1f}" y1="{s_bot[1]:.1f}" x2="{s_top[0]:.1f}" y2="{s_top[1]:.1f}" '
        f'stroke="{DEPTH_BRIGHT}" stroke-width="1.0" opacity="0.65"/>'
        f"{collars_svg}"
    )

    scale_x = 1192
    scale_items: list[str] = [
        f'<line x1="{scale_x}" y1="96" x2="{scale_x}" y2="624" stroke="#2D3748" stroke-width="1"/>',
        f'<text x="{scale_x + 28}" y="70" text-anchor="end" font-family="{MONO}" '
        f'font-size="13" font-weight="600" fill="#7C8A9E">Z</text>',
    ]
    for idx, lvl in enumerate((5, 4, 3, 2, 1, 0, -1, -2, -3)):
        ry = 96 + idx * 66
        txt = f"+{lvl}" if lvl > 0 else f"{lvl}"
        if idx < 8:
            scale_items.append(
                f'<line x1="{scale_x - 5}" y1="{ry + 33}" x2="{scale_x}" y2="{ry + 33}" '
                f'stroke="#232B38" stroke-width="1"/>'
            )
        if lvl == 0:
            scale_items.append(
                f'<rect x="{scale_x - 20}" y="{ry - 1.5:.1f}" width="20" height="3" fill="#F4F5F7"/>'
                f'<text x="{scale_x + 28}" y="{ry + 4.5:.1f}" text-anchor="end" font-family="{MONO}" '
                f'font-size="13" font-weight="700" fill="#F4F5F7">{txt}</text>'
            )
        elif lvl == -2:
            scale_items.append(
                f'<rect x="{scale_x - 20}" y="{ry - 1.5:.1f}" width="20" height="3" fill="{DEPTH_ORANGE}"/>'
                f'<text x="{scale_x + 28}" y="{ry + 4.5:.1f}" text-anchor="end" font-family="{MONO}" '
                f'font-size="13" font-weight="700" fill="{DEPTH_BRIGHT}">{txt}</text>'
            )
        else:
            in_cutaway = -2 <= lvl <= 2
            tick_col = "#64748B" if in_cutaway else "#3F4B5E"
            num_col = "#9BA7BA" if in_cutaway else "#667389"
            tick_len = 12 if in_cutaway else 8
            scale_items.append(
                f'<line x1="{scale_x - tick_len}" y1="{ry}" x2="{scale_x}" y2="{ry}" '
                f'stroke="{tick_col}" stroke-width="1"/>'
                f'<text x="{scale_x + 28}" y="{ry + 4.5:.1f}" text-anchor="end" font-family="{MONO}" '
                f'font-size="13" font-weight="500" fill="{num_col}">{txt}</text>'
            )

    drafting_key = (
        f'<line x1="686" y1="659.5" x2="712" y2="659.5" stroke="{DEPTH_ORANGE}" stroke-width="3"/>'
        f'<text x="722" y="664" font-family="{SANS}" font-size="13" font-weight="400" fill="#C4CDD9">Lift &amp; stairs</text>'
        f'<line x1="844" y1="659.5" x2="870" y2="659.5" stroke="#38BDF8" stroke-width="2" stroke-dasharray="4 3"/>'
        f'<text x="880" y="664" font-family="{SANS}" font-size="13" font-weight="400" fill="#9AA5B8">Power riser &amp; void</text>'
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{PREVIEW_W}" height="{PREVIEW_H}" viewBox="0 0 {PREVIEW_W} {PREVIEW_H}">
  <defs>
    <linearGradient id="da-geo-bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0D1118"/>
      <stop offset="48%" stop-color="#11151E"/>
      <stop offset="100%" stop-color="#17110D"/>
    </linearGradient>
    <radialGradient id="da-ember" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{DEPTH_ORANGE}" stop-opacity="0.24"/>
      <stop offset="100%" stop-color="{DEPTH_ORANGE}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="da-cool" cx="50%" cy="50%" r="55%">
      <stop offset="0%" stop-color="#38BDF8" stop-opacity="0.09"/>
      <stop offset="100%" stop-color="#38BDF8" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="da-datum-std" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="{PREVIEW_W}" y2="0">
      <stop offset="0%" stop-color="#475569" stop-opacity="0.09"/>
      <stop offset="34%" stop-color="#475569" stop-opacity="0.12"/>
      <stop offset="48%" stop-color="#475569" stop-opacity="0.32"/>
      <stop offset="83%" stop-color="#475569" stop-opacity="0.28"/>
      <stop offset="90%" stop-color="#475569" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="da-datum-zero" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="{PREVIEW_W}" y2="0">
      <stop offset="0%" stop-color="#94A3B8" stop-opacity="0.12"/>
      <stop offset="34%" stop-color="#94A3B8" stop-opacity="0.16"/>
      <stop offset="48%" stop-color="#94A3B8" stop-opacity="0.46"/>
      <stop offset="83%" stop-color="#94A3B8" stop-opacity="0.38"/>
      <stop offset="90%" stop-color="#94A3B8" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="da-datum-deep" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="{PREVIEW_W}" y2="0">
      <stop offset="0%" stop-color="{DEPTH_ORANGE}" stop-opacity="0.09"/>
      <stop offset="34%" stop-color="{DEPTH_ORANGE}" stop-opacity="0.12"/>
      <stop offset="48%" stop-color="{DEPTH_ORANGE}" stop-opacity="0.34"/>
      <stop offset="83%" stop-color="{DEPTH_ORANGE}" stop-opacity="0.28"/>
      <stop offset="90%" stop-color="{DEPTH_ORANGE}" stop-opacity="0"/>
    </linearGradient>
  </defs>

  <rect width="{PREVIEW_W}" height="{PREVIEW_H}" fill="url(#da-geo-bg)"/>
  <ellipse cx="{cx:.0f}" cy="536" rx="340" ry="200" fill="url(#da-ember)"/>
  <ellipse cx="{cx:.0f}" cy="172" rx="300" ry="160" fill="url(#da-cool)"/>

  {"".join(datum_rules)}
  {axis_lines}

  {"".join(layers_svg)}
  {"".join(callouts_svg)}
  {shaft_parts}

  {"".join(scale_items)}
  {drafting_key}

  {mark_group}
  <text x="64" y="366" font-family="{SANS}" font-size="118" font-weight="700" fill="#F4F5F7" letter-spacing="-0.04em">Depth</text>
  <rect x="68" y="390" width="56" height="4" rx="0" fill="{DEPTH_ORANGE}"/>
  <text x="68" y="434" font-family="{SANS}" font-size="25" font-weight="400" fill="#B8C2CF">Floors above and below.</text>
  <text x="68" y="474" font-family="{SANS}" font-size="16" font-weight="400" fill="#8591A3">Dig three levels down and build five</text>
  <text x="68" y="498" font-family="{SANS}" font-size="16" font-weight="400" fill="#8591A3">storeys up with stairs, lifts, and voids.</text>
  {meta_line}
</svg>"""


def build_thumbnail_svg() -> str:
    w = h = THUMB_SIZE
    tw, th = 44.0, 22.0
    # Center 4x4 isometric stack around (336, 326): u=2, v=2 maps to (cx, cy + 44)
    cx, cy = 336.0, 282.0
    slab_specs = (
        (-84.0, "#141923", "#364154", "#212A39", "#090C11", 1.3),
        (-28.0, "#1C2432", "#4B5A72", "#293447", "#0E131C", 1.4),
        (28.0, "#263143", "#94A3B8", "#37465E", "#151C27", 1.9),
        (84.0, "#2B374C", "#6E809B", "#3B4A62", "#17202E", 1.5),
    )

    slabs_svg: list[str] = []
    for idx, (z, fill, stroke, gstroke, sfill, sw) in enumerate(slab_specs):
        slab = _iso_slab(
            cx,
            cy,
            z,
            fill,
            stroke,
            grid_stroke=gstroke,
            side_fill=sfill,
            thickness=8.0,
            tile_w=tw,
            tile_h=th,
            cols=4,
            rows=4,
            sw=sw,
            fill_op=0.92 if idx == 2 else 0.88,
        )
        extra = ""
        if idx == 0:
            extra += _iso_cell(
                cx, cy, 1, 2, z, DEPTH_ORANGE, DEPTH_BRIGHT, tile_w=tw, tile_h=th, fill_op=0.28, sw=1.0
            )
            extra += _iso_cell(
                cx, cy, 2, 1, z, DEPTH_ORANGE, DEPTH_BRIGHT, tile_w=tw, tile_h=th, fill_op=0.22, sw=0.9
            )
        elif idx == 3:
            extra += _iso_cell(
                cx, cy, 3, 1, z, "#080B10", "#38BDF8", tile_w=tw, tile_h=th, fill_op=0.92, sw=1.4
            )
        extra += _iso_cell(
            cx, cy, 2, 2, z, DEPTH_ORANGE, DEPTH_BRIGHT, tile_w=tw, tile_h=th, fill_op=0.36, sw=1.3
        )
        slabs_svg.append(slab + extra)

    shaft_bot = iso_pt(cx, cy, 2.5, 2.5, -84.0, tile_w=tw, tile_h=th)
    shaft_top = iso_pt(cx, cy, 2.5, 2.5, 84.0, tile_w=tw, tile_h=th)
    void_top = iso_pt(cx, cy, 3.5, 1.5, 84.0, tile_w=tw, tile_h=th)
    void_bot = iso_pt(cx, cy, 3.5, 1.5, 28.0, tile_w=tw, tile_h=th)

    nodes_svg = "".join(
        f'<circle cx="{pt[0]:.1f}" cy="{pt[1]:.1f}" r="5.5" fill="{DEPTH_BRIGHT}" '
        f'stroke="{DARK_BG}" stroke-width="1.6"/>'
        for pt in (
            iso_pt(cx, cy, 2.5, 2.5, z, tile_w=tw, tile_h=th)
            for z, *_ in slab_specs
        )
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <pattern id="d-th-grid" width="36" height="36" patternUnits="userSpaceOnUse">
      <path d="M 36 0 L 0 0 0 36" fill="none" stroke="#171D28" stroke-width="1"/>
    </pattern>
    <radialGradient id="d-th-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{DEPTH_ORANGE}" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="{DEPTH_ORANGE}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="d-th-tl" cx="20%" cy="18%" r="68%">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="0.96"/>
      <stop offset="56%" stop-color="{DARK_BG}" stop-opacity="0.84"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </radialGradient>
    <filter id="d-th-bloom" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="4.5" result="b"/>
      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
  </defs>

  <rect width="{w}" height="{h}" fill="{DARK_BG}"/>
  <rect width="{w}" height="{h}" fill="url(#d-th-grid)"/>
  <ellipse cx="330" cy="390" rx="195" ry="170" fill="url(#d-th-glow)"/>

  {"".join(slabs_svg)}
  <line x1="{void_top[0]:.1f}" y1="{void_top[1]:.1f}" x2="{void_bot[0]:.1f}" y2="{void_bot[1]:.1f}" stroke="#38BDF8" stroke-width="1.6" stroke-dasharray="3 3" opacity="0.88"/>
  <g filter="url(#d-th-bloom)">
    <line x1="{shaft_bot[0]:.1f}" y1="{shaft_bot[1]:.1f}" x2="{shaft_top[0]:.1f}" y2="{shaft_top[1]:.1f}" stroke="{DEPTH_ORANGE}" stroke-width="4.2" stroke-linecap="round"/>
    {nodes_svg}
  </g>

  <rect width="{w}" height="{h}" fill="url(#d-th-tl)"/>
  {depth_logo_a(28, 28, 104)}
  <text x="38" y="206" font-family="{SANS}" font-size="76" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">Depth</text>
  <rect x="42" y="228" width="48" height="5" rx="2.5" fill="{DEPTH_ORANGE}"/>
  <text x="42" y="262" font-family="{MONO}" font-size="16" font-weight="600" fill="{DARK_SUB}" letter-spacing="0.06em">9 Z-LEVELS</text>
  <rect x="1" y="1" width="510" height="510" fill="none" stroke="#26303E" stroke-width="2"/>
</svg>"""


def build_section_header_svg(spec: DepthSectionSpec) -> str:
    mark_group = depth_logo_a(2196, 94, 196)
    cx = 1660 + spec.stack_dx
    cy = 196

    slab_defs = (
        (-2, -104, "#131720", "#3B475C"),
        (-1, -52, "#1A222E", "#4F5E76"),
        (0, 0, "#263040", "#94A3B8"),
        (1, 52, "#222B3B", "#5B6B85"),
        (2, 104, "#2B374C", "#7889A4"),
    )
    slabs: list[str] = []
    active_node_y = cy
    for lvl, z, f_col, st_col in slab_defs:
        pts = (
            iso_pt(cx, cy, -2, -2, z, tile_w=86, tile_h=43),
            iso_pt(cx, cy, 2, -2, z, tile_w=86, tile_h=43),
            iso_pt(cx, cy, 2, 2, z, tile_w=86, tile_h=43),
            iso_pt(cx, cy, -2, 2, z, tile_w=86, tile_h=43),
        )
        is_active = lvl == spec.active_z
        stroke = DEPTH_ORANGE if is_active else st_col
        sw = 3.2 if is_active else 2.4
        if is_active:
            active_node_y = cy - z
        slabs.append(
            f'<polygon points="{iso_poly(pts)}" fill="{f_col}" fill-opacity="0.92" '
            f'stroke="{stroke}" stroke-width="{sw}"/>'
        )

    rail_parts: list[str] = []
    for i, lvl in enumerate(BANNER_Z_LEVELS):
        lbl = f"+{lvl}" if lvl > 0 else f"{lvl}"
        if lvl == spec.active_z:
            bg, st, fg = "#2B180C", DEPTH_ORANGE, DEPTH_BRIGHT
        elif lvl == 0:
            bg, st, fg = "#1E293B", "#F3F4F5", "#F3F4F5"
        else:
            bg, st, fg = "#131720", "#2A3342", "#8893A6"
        rail_parts.append(
            f'<rect x="1952" y="{70 + i * 50}" width="66" height="38" rx="7" '
            f'fill="{bg}" stroke="{st}" stroke-width="1.8"/>'
            f'<text x="1985" y="{95 + i * 50}" text-anchor="middle" font-family="{MONO}" '
            f'font-size="18" font-weight="600" fill="{fg}">{lbl}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{BANNER_W}" height="{BANNER_H}" viewBox="0 0 {BANNER_W} {BANNER_H}">
  <defs>
    {banner_clip_def()}
    <linearGradient id="dba-fade" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="74%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="dba-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{DEPTH_ORANGE}" stop-opacity="0.30"/>
      <stop offset="100%" stop-color="{DEPTH_ORANGE}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="dba-halo" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="0.96"/>
      <stop offset="70%" stop-color="{DARK_BG}" stop-opacity="0.88"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <g clip-path="url(#banner-clip)">
    <rect width="{BANNER_W}" height="{BANNER_H}" fill="{DARK_BG}"/>
    <ellipse cx="{cx}" cy="280" rx="340" ry="180" fill="url(#dba-glow)"/>
    {"".join(slabs)}
    <line x1="{cx}" y1="78" x2="{cx}" y2="314" stroke="{DEPTH_ORANGE}" stroke-width="5"/>
    <circle cx="{cx}" cy="{active_node_y}" r="8" fill="{DEPTH_BRIGHT}" stroke="{DARK_BG}" stroke-width="2.5"/>
    {"".join(rail_parts)}
    <rect x="0" y="0" width="1380" height="{BANNER_H}" fill="url(#dba-fade)"/>
    <rect x="108" y="136" width="8" height="106" rx="4" fill="{DEPTH_ORANGE}"/>
    <text x="148" y="232" font-family="{SANS}" font-size="119" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">{esc(spec.title)}</text>
    <circle cx="2294" cy="192" r="130" fill="url(#dba-halo)"/>
    {mark_group}
  </g>
  {banner_border_rect()}
</svg>"""


def build_card_svg() -> str:
    mark_group = depth_logo_a(163, 56, 272)
    slabs = "".join(
        f'<polygon points="{iso_poly((iso_pt(2050, 198, -2, -2, z, tile_w=92, tile_h=46), iso_pt(2050, 198, 2, -2, z, tile_w=92, tile_h=46), iso_pt(2050, 198, 2, 2, z, tile_w=92, tile_h=46), iso_pt(2050, 198, -2, 2, z, tile_w=92, tile_h=46)))}" '
        f'fill="{f}" fill-opacity="0.92" stroke="{st}" stroke-width="2.4"/>'
        for z, f, st in (
            (-100, "#131720", "#3B475C"),
            (-50, "#1A222E", "#4F5E76"),
            (0, "#263040", "#94A3B8"),
            (50, "#222B3B", "#5B6B85"),
            (100, "#2B374C", "#7889A4"),
        )
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{BANNER_W}" height="{BANNER_H}" viewBox="0 0 {BANNER_W} {BANNER_H}">
  <defs>
    {banner_clip_def()}
    <linearGradient id="cda-fade" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="45%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="cda-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{DEPTH_ORANGE}" stop-opacity="0.30"/>
      <stop offset="100%" stop-color="{DEPTH_ORANGE}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <g clip-path="url(#banner-clip)">
    <rect width="{BANNER_W}" height="{BANNER_H}" fill="{DARK_BG}"/>
    <ellipse cx="2050" cy="240" rx="360" ry="200" fill="url(#cda-glow)"/>
    {slabs}
    <line x1="2050" y1="78" x2="2050" y2="314" stroke="{DEPTH_ORANGE}" stroke-width="5"/>
    <rect x="1408" y="0" width="520" height="{BANNER_H}" fill="url(#cda-fade)"/>
    {mark_group}
    <text x="580" y="188" font-family="{SANS}" font-size="105" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">Depth</text>
    <text x="584" y="276" font-family="{SANS}" font-size="59" font-weight="400" fill="{DARK_SUB}" letter-spacing="0.01em">Floors above and below</text>
  </g>
  {banner_border_rect(BANNER_BORDER)}
</svg>"""


def asset_specs() -> tuple[AssetSpec, ...]:
    return (
        AssetSpec(
            DEPTH_DIR / "Preview.png",
            PREVIEW_W,
            PREVIEW_H,
            max_bytes=PREVIEW_MAX_BYTES,
        ),
        AssetSpec(DEPTH_DIR / "Thumbnail.png", THUMB_SIZE, THUMB_SIZE),
        AssetSpec(
            DEPTH_DIR / "ModIcon.png",
            ICON_SIZE,
            ICON_SIZE,
            require_rgba=True,
            rounded_corners=True,
        ),
        *(
            AssetSpec(
                DEPTH_DIR / f"SectionHeader{spec.key}.png",
                BANNER_W,
                BANNER_H,
                require_rgba=True,
                rounded_corners=True,
            )
            for spec in SECTIONS
        ),
        AssetSpec(
            SHARED_DIR / "CardDepth.png",
            BANNER_W,
            BANNER_H,
            require_rgba=True,
            rounded_corners=True,
        ),
    )


def generate_all() -> None:
    with tempfile.TemporaryDirectory(prefix="depth_svg_") as tmp:
        tmp_dir = Path(tmp)
        render_svg(
            build_mod_icon_svg("", depth_logo_a(0, 0, ICON_SIZE)),
            DEPTH_DIR / "ModIcon.png",
            ICON_SIZE,
            ICON_SIZE,
            tmp_dir,
        )
        render_svg(
            build_preview_svg(),
            DEPTH_DIR / "Preview.png",
            PREVIEW_W,
            PREVIEW_H,
            tmp_dir,
        )
        render_svg(
            build_thumbnail_svg(),
            DEPTH_DIR / "Thumbnail.png",
            THUMB_SIZE,
            THUMB_SIZE,
            tmp_dir,
        )
        for spec in SECTIONS:
            render_svg(
                build_section_header_svg(spec),
                DEPTH_DIR / f"SectionHeader{spec.key}.png",
                BANNER_W,
                BANNER_H,
                tmp_dir,
            )
        render_svg(
            build_card_svg(),
            SHARED_DIR / "CardDepth.png",
            BANNER_W,
            BANNER_H,
            tmp_dir,
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate and verify Direction A Steam Workshop assets for Depth."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify all 12 generated Depth assets without re-rendering.",
    )
    args = parser.parse_args()

    if not args.check:
        generate_all()
    return 0 if check_assets(asset_specs(), "Depth") else 1


if __name__ == "__main__":
    raise SystemExit(main())
