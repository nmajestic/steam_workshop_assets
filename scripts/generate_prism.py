#!/usr/bin/env python3
"""Generate and verify Direction A + Logo A Steam Workshop assets for Prism.

Uses Python 3 stdlib and /usr/bin/rsvg-convert (no Pillow). Intermediate SVGs live
inside a TemporaryDirectory so no stray .svg files are left in the repository.

Usage:
  python3 scripts/generate_prism.py          # render all 15 Prism assets and verify
  python3 scripts/generate_prism.py --check  # verify existing assets without rendering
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
    styled_box_svg,
)

PRISM_DIR = REPO_ROOT / "prism"

PRISM_VIOLET = "#7A35E8"
PRISM_BRIGHT = "#A78BFA"
TIDE_BLUE = "#1769FF"
SWATCH_COLORS: tuple[str, ...] = (
    "#E5322D",
    "#F59A0B",
    "#12A15F",
    "#1769FF",
    "#7A35E8",
)


@dataclass(frozen=True)
class PrismSectionSpec:
    key: str
    title: str
    phase: float
    focus_idx: int

    def __post_init__(self) -> None:
        if not (0 <= self.focus_idx < len(SWATCH_COLORS)):
            raise ValueError(
                f"{self.key}: focus_idx {self.focus_idx} outside 0..{len(SWATCH_COLORS) - 1}"
            )


SECTIONS: tuple[PrismSectionSpec, ...] = (
    PrismSectionSpec("Overview", "Overview", 0.0, 4),
    PrismSectionSpec("Features", "Features", 0.7, 2),
    PrismSectionSpec("Themes", "Themes", 1.3, 0),
    PrismSectionSpec("ThemeStudio", "Theme Studio", 2.0, 4),
    PrismSectionSpec("ThemePacks", "Theme Packs", 2.6, 1),
    PrismSectionSpec("Installation", "Installation", 3.2, 3),
    PrismSectionSpec("Compatibility", "Compatibility", 3.9, 2),
    PrismSectionSpec("FAQ", "FAQ", 4.5, 1),
    PrismSectionSpec("OtherMods", "Other Mods", 5.1, 3),
    PrismSectionSpec("Development", "Development", 5.8, 0),
    PrismSectionSpec("Credits", "Credits", 6.3, 4),
)


def prism_logo_a(x: float, y: float, size: float) -> str:
    """Modular Theme Grid mark in 256x256 space scaled to size at (x, y)."""
    scale = size / 256.0
    body = (
        '<rect x="30" y="30" width="196" height="42" rx="10" fill="#262F3F"/>'
        '<circle cx="56" cy="51" r="8" fill="#E5322D"/>'
        '<circle cx="82" cy="51" r="8" fill="#F59A0B"/>'
        '<circle cx="108" cy="51" r="8" fill="#12A15F"/>'
        '<rect x="30" y="84" width="56" height="142" rx="10" fill="#1E2634"/>'
        '<rect x="44" y="106" width="28" height="10" rx="5" fill="#475569"/>'
        '<rect x="44" y="130" width="28" height="10" rx="5" fill="#334155"/>'
        f'<rect x="98" y="84" width="128" height="82" rx="10" fill="{PRISM_VIOLET}"/>'
        '<rect x="116" y="106" width="76" height="12" rx="6" fill="#E9D5FF"/>'
        f'<rect x="116" y="130" width="52" height="10" rx="5" fill="{PRISM_BRIGHT}" opacity="0.85"/>'
        f'<rect x="98" y="178" width="58" height="48" rx="10" fill="{TIDE_BLUE}"/>'
        f'<rect x="168" y="178" width="58" height="48" rx="10" fill="{DARK_INK}"/>'
    )
    return f'<g transform="translate({x:.2f},{y:.2f}) scale({scale:.5f})">{body}</g>'


def build_prism_mod_icon_svg() -> str:
    return build_mod_icon_svg("", prism_logo_a(0, 0, ICON_SIZE))


def build_preview_svg() -> str:
    mark_group = prism_logo_a(57, 144, 98)
    pills = pill_row_svg(
        70,
        506,
        (
            ("35 THEMES", "#161B23", "#2A3342", "#D4DCE8"),
            ("35 FONTS", "#161B23", "#2A3342", "#D4DCE8"),
            ("NO RESTART", "#21153B", PRISM_VIOLET, "#C4A5FF"),
        ),
        gap=10,
    )

    px, py, pw, ph = 508, 60, 712, 600

    colonists = (
        ("MARA", "#2BE38A", "#253344", 0.88),
        ("TORIN", "#38BDF8", "#2B2D42", 0.74),
        ("SABLE", "#F59A0B", "#3A2C2A", 0.52),
        ("VEX", "#A78BFA", "#2D2247", 0.81),
        ("KAI", "#2BE38A", "#223438", 0.67),
    )
    cbar_parts: list[str] = []
    for i, (name, mood_c, bg_c, pct) in enumerate(colonists):
        cx = px + 148 + i * 86
        cy = py + 62
        cbar_parts.append(
            f'<rect x="{cx}" y="{cy}" width="74" height="58" rx="8" fill="#141821" fill-opacity="0.92" stroke="#313B4D" stroke-width="1"/>'
            f'<rect x="{cx + 8}" y="{cy + 7}" width="58" height="29" rx="5" fill="{bg_c}"/>'
            f'<circle cx="{cx + 37}" cy="{cy + 19}" r="7.5" fill="#E5E9F0" opacity="0.88"/>'
            f'<path d="M{cx + 23},{cy + 36} Q{cx + 37},{cy + 25} {cx + 51},{cy + 36}" fill="#94A3B8" opacity="0.72"/>'
            f'<rect x="{cx + 8}" y="{cy + 41}" width="58" height="4" rx="2" fill="#232B38"/>'
            f'<rect x="{cx + 8}" y="{cy + 41}" width="{58 * pct:.1f}" height="4" rx="2" fill="{mood_c}"/>'
            f'<text x="{cx + 37}" y="{cy + 54}" text-anchor="middle" font-family="{MONO}" font-size="8" font-weight="600" fill="#B8C2D4" letter-spacing="0.06em">{name}</text>'
        )

    chip_specs = (
        ("CLASSIC", "#4DA3FF", "#161B26", "#2C3548", "#CBD5E1"),
        ("ARCHOTECH", "#A78BFA", "#21163B", "#7A35E8", "#F3F4F5"),
        ("EMPIRE", "#E5A97C", "#241628", "#613C57", "#E5D5D0"),
        ("CONSOLE", "#2BE38A", "#0D1A14", "#1F4D37", "#A7F3D0"),
        ("PHOEBE", "#4A8B68", "#F0EBE1", "#C6BEAE", "#2C312D"),
    )
    chip_parts: list[str] = []
    for i, (label, dot_c, bg_c, st_c, tx_c) in enumerate(chip_specs):
        cy = py + 318 + i * 32
        chip_parts.append(
            f'<rect x="{px + 42}" y="{cy}" width="268" height="25" rx="6" fill="{bg_c}" stroke="{st_c}" stroke-width="1"/>'
            f'<circle cx="{px + 58}" cy="{cy + 12.5}" r="4.5" fill="{dot_c}"/>'
            f'<text x="{px + 72}" y="{cy + 16.5}" font-family="{MONO}" font-size="10" font-weight="600" fill="{tx_c}" letter-spacing="0.05em">{label}</text>'
        )
        if label == "ARCHOTECH":
            chip_parts.append(
                f'<text x="{px + 298}" y="{cy + 16.5}" text-anchor="end" font-family="{MONO}" font-size="9" font-weight="600" fill="#C4A5FF">ACTIVE</text>'
            )

    corner_specs = (
        ("ROUNDED", "rounded"),
        ("CHAMFER", "chamfered"),
        ("NOTCHED", "notched"),
        ("ORNATE", "ornate"),
        ("INSET", "insetDouble"),
    )
    cs_parts: list[str] = []
    for i, (lbl, sty) in enumerate(corner_specs):
        sx = px + 362 + i * 62
        sy = py + 438
        cs_parts.append(
            styled_box_svg(
                sx,
                sy,
                50,
                32,
                sty,
                "#1A1730",
                "#8B5CF6" if i == 1 else "#5A667E",
                sw=1.4,
                c=7,
                accent="#C4A5FF" if i == 1 else "#7D889E",
            )
            + f'<text x="{sx + 25}" y="{sy + 48}" text-anchor="middle" font-family="{MONO}" font-size="7.5" fill="#9DA6B8" letter-spacing="0.03em">{lbl}</text>'
        )

    need_specs = (
        ("MOOD", 0.84, "#2BE38A"),
        ("REST", 0.68, "#38BDF8"),
        ("REC", 0.76, "#A78BFA"),
        ("BEAUTY", 0.91, "#F59A0B"),
    )
    need_parts: list[str] = []
    for i, (lbl, pct, col) in enumerate(need_specs):
        ny = py + 236 + i * 28
        need_parts.append(
            f'<text x="{px + 372}" y="{ny + 11}" font-family="{MONO}" font-size="9.5" fill="#B8C2D4" letter-spacing="0.05em">{lbl}</text>'
            f'<rect x="{px + 432}" y="{ny + 2}" width="218" height="10" rx="4" fill="#1D2230"/>'
            f'<rect x="{px + 432}" y="{ny + 2}" width="{218 * pct:.1f}" height="10" rx="4" fill="{col}" opacity="0.92"/>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{PREVIEW_W}" height="{PREVIEW_H}" viewBox="0 0 {PREVIEW_W} {PREVIEW_H}">
  <defs>
    <clipPath id="pa-panel-clip">
      <rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="14" ry="14"/>
    </clipPath>
    <radialGradient id="pa-glow-v" cx="50%" cy="50%" r="55%">
      <stop offset="0%" stop-color="{PRISM_VIOLET}" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="{PRISM_VIOLET}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="pa-glow-b" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#1769FF" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#1769FF" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="pa-glow-r" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#E5322D" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#E5322D" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="pa-spectrum" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#E5322D"/>
      <stop offset="25%" stop-color="#F59A0B"/>
      <stop offset="50%" stop-color="#12A15F"/>
      <stop offset="75%" stop-color="#1769FF"/>
      <stop offset="100%" stop-color="#7A35E8"/>
    </linearGradient>
    <linearGradient id="pa-hsv-val" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.28"/>
      <stop offset="55%" stop-color="#000000" stop-opacity="0"/>
      <stop offset="100%" stop-color="#0B0D14" stop-opacity="0.65"/>
    </linearGradient>
    <linearGradient id="pa-opacity-grad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#7A35E8" stop-opacity="0.15"/>
      <stop offset="100%" stop-color="#A78BFA" stop-opacity="1"/>
    </linearGradient>
    <pattern id="pa-grid" width="36" height="36" patternUnits="userSpaceOnUse">
      <path d="M 36 0 L 0 0 0 36" fill="none" stroke="#181E29" stroke-width="1"/>
    </pattern>
  </defs>

  <rect width="{PREVIEW_W}" height="{PREVIEW_H}" fill="{DARK_BG}"/>
  <ellipse cx="860" cy="340" rx="420" ry="300" fill="url(#pa-glow-v)"/>

  <g clip-path="url(#pa-panel-clip)">
    <rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="{DARK_PANEL}"/>
    <rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="url(#pa-grid)"/>
    <ellipse cx="{px + 180}" cy="{py + 210}" rx="230" ry="180" fill="url(#pa-glow-r)"/>
    <ellipse cx="{px + 520}" cy="{py + 310}" rx="280" ry="220" fill="url(#pa-glow-b)"/>
    <ellipse cx="{px + 340}" cy="{py + 380}" rx="320" ry="200" fill="url(#pa-glow-v)"/>

    <path d="M{px - 20},{py + 380} C{px + 190},{py + 160} {px + 420},{py + 520} {px + 740},{py + 200}" fill="none" stroke="url(#pa-spectrum)" stroke-width="34" opacity="0.14"/>
    <path d="M{px - 20},{py + 440} C{px + 220},{py + 220} {px + 440},{py + 570} {px + 740},{py + 260}" fill="none" stroke="url(#pa-spectrum)" stroke-width="10" opacity="0.22"/>

    {"".join(cbar_parts)}

    <rect x="{px + 24}" y="{py + 138}" width="304" height="388" rx="12" fill="#131620" fill-opacity="0.88" stroke="#363E56" stroke-width="1.2"/>
    <rect x="{px + 24}" y="{py + 138}" width="304" height="3" rx="1.5" fill="url(#pa-spectrum)"/>
    <text x="{px + 42}" y="{py + 166}" font-family="{SANS}" font-size="14" font-weight="600" fill="{DARK_INK}">Theme Studio</text>
    <text x="{px + 310}" y="{py + 165}" text-anchor="end" font-family="{MONO}" font-size="9.5" fill="#A78BFA">LIVE</text>
    <line x1="{px + 42}" y1="{py + 178}" x2="{px + 310}" y2="{py + 178}" stroke="#252C3C" stroke-width="1"/>

    <rect x="{px + 42}" y="{py + 192}" width="268" height="62" rx="7" fill="url(#pa-spectrum)"/>
    <rect x="{px + 42}" y="{py + 192}" width="268" height="62" rx="7" fill="url(#pa-hsv-val)" stroke="#3D465E" stroke-width="1"/>
    <circle cx="{px + 262}" cy="{py + 218}" r="9" fill="none" stroke="#FFFFFF" stroke-width="2.2"/>
    <circle cx="{px + 262}" cy="{py + 218}" r="4.5" fill="{PRISM_VIOLET}"/>

    <rect x="{px + 42}" y="{py + 266}" width="110" height="24" rx="5" fill="#0D1017" stroke="#394158" stroke-width="1"/>
    <rect x="{px + 49}" y="{py + 272}" width="12" height="12" rx="3" fill="{PRISM_VIOLET}"/>
    <text x="{px + 68}" y="{py + 282}" font-family="{MONO}" font-size="10.5" font-weight="600" fill="#E2E8F0">#7A35E8</text>

    <text x="{px + 166}" y="{py + 276}" font-family="{MONO}" font-size="8.5" fill="#8C96A8">OPACITY</text>
    <text x="{px + 310}" y="{py + 276}" text-anchor="end" font-family="{MONO}" font-size="8.5" fill="#E2E8F0">88%</text>
    <rect x="{px + 166}" y="{py + 282}" width="144" height="6" rx="3" fill="#23293A"/>
    <rect x="{px + 166}" y="{py + 282}" width="126" height="6" rx="3" fill="url(#pa-opacity-grad)"/>
    <circle cx="{px + 292}" cy="{py + 285}" r="5.5" fill="#FFFFFF" stroke="{PRISM_VIOLET}" stroke-width="2"/>

    <text x="{px + 42}" y="{py + 308}" font-family="{MONO}" font-size="9" font-weight="600" fill="#7D889E" letter-spacing="0.06em">BUILT-IN PRESETS (5 OF 35)</text>
    {"".join(chip_parts)}

    <path d="M{px + 328},{py + 332} L{px + 346},{py + 332}" stroke="#A78BFA" stroke-width="2"/>
    <polygon points="{px + 344},{py + 327} {px + 353},{py + 332} {px + 344},{py + 337}" fill="#A78BFA"/>

    {styled_box_svg(px + 352, py + 138, 336, 252, "chamfered", "#151326", "#7A35E8", sw=1.5, c=14, fill_opacity=0.88)}
    <path d="M{px + 366},{py + 139} H{px + 674}" stroke="#FFFFFF" stroke-width="1" opacity="0.22"/>
    <text x="{px + 372}" y="{py + 168}" font-family="{SANS}" font-size="16" font-weight="600" fill="#F3F4F5">Mara</text>
    <text x="{px + 422}" y="{py + 167}" font-family="{MONO}" font-size="10" fill="#A78BFA">· ARCHITECT</text>
    <rect x="{px + 580}" y="{py + 152}" width="88" height="20" rx="5" fill="#2A1D4A" stroke="#7A35E8" stroke-width="1"/>
    <text x="{px + 624}" y="{py + 165}" text-anchor="middle" font-family="{MONO}" font-size="8.5" font-weight="600" fill="#D8C9FF">FROSTED</text>

    <rect x="{px + 372}" y="{py + 186}" width="72" height="24" rx="4" fill="#7A35E8" fill-opacity="0.34" stroke="#A78BFA" stroke-width="1"/>
    <text x="{px + 408}" y="{py + 202}" text-anchor="middle" font-family="{MONO}" font-size="9.5" font-weight="600" fill="#F3F4F5">NEEDS</text>
    <rect x="{px + 450}" y="{py + 186}" width="64" height="24" rx="4" fill="#1E1C33" stroke="#312E4F" stroke-width="1"/>
    <text x="{px + 482}" y="{py + 202}" text-anchor="middle" font-family="{MONO}" font-size="9.5" fill="#9DA6B8">GEAR</text>
    <rect x="{px + 520}" y="{py + 186}" width="72" height="24" rx="4" fill="#1E1C33" stroke="#312E4F" stroke-width="1"/>
    <text x="{px + 556}" y="{py + 202}" text-anchor="middle" font-family="{MONO}" font-size="9.5" fill="#9DA6B8">HEALTH</text>
    <rect x="{px + 598}" y="{py + 186}" width="70" height="24" rx="4" fill="#1E1C33" stroke="#312E4F" stroke-width="1"/>
    <text x="{px + 633}" y="{py + 202}" text-anchor="middle" font-family="{MONO}" font-size="9.5" fill="#9DA6B8">BIO</text>

    {"".join(need_parts)}

    <rect x="{px + 372}" y="{py + 349}" width="92" height="25" rx="5" fill="#7A35E8"/>
    <text x="{px + 418}" y="{py + 365}" text-anchor="middle" font-family="{MONO}" font-size="9.5" font-weight="600" fill="#FFFFFF">APPLY</text>
    <rect x="{px + 472}" y="{py + 349}" width="92" height="25" rx="5" fill="#1E1C33" stroke="#423D6B" stroke-width="1"/>
    <text x="{px + 518}" y="{py + 365}" text-anchor="middle" font-family="{MONO}" font-size="9.5" fill="#CBD5E1">DUPLICATE</text>
    <rect x="{px + 572}" y="{py + 349}" width="96" height="25" rx="5" fill="#1E1C33" stroke="#423D6B" stroke-width="1"/>
    <text x="{px + 620}" y="{py + 365}" text-anchor="middle" font-family="{MONO}" font-size="9.5" fill="#CBD5E1">EXPORT</text>

    <rect x="{px + 352}" y="{py + 402}" width="336" height="124" rx="10" fill="#121620" fill-opacity="0.90" stroke="#2D354A" stroke-width="1"/>
    <text x="{px + 366}" y="{py + 422}" font-family="{MONO}" font-size="9" font-weight="600" fill="#9DA6B8" letter-spacing="0.06em">5 CORNER GEOMETRIES · SHADER DRAWN</text>
    {"".join(cs_parts)}
    <text x="{px + 366}" y="{py + 514}" font-family="{MONO}" font-size="9" fill="#7D889E">Sharp at any UI scale · prism:v1: share codes</text>

    <rect x="{px + 18}" y="{py + 18}" width="212" height="28" rx="6" fill="#0B0E12" fill-opacity="0.90" stroke="#2E3648" stroke-width="1"/>
    <circle cx="{px + 34}" cy="{py + 32}" r="4.5" fill="{PRISM_BRIGHT}"/>
    <text x="{px + 46}" y="{py + 36}" font-family="{MONO}" font-size="10.5" font-weight="600" fill="{DARK_INK}" letter-spacing="0.06em">THEME STUDIO · LIVE</text>

    <rect x="{px + 18}" y="{py + ph - 46}" width="328" height="28" rx="6" fill="#0B0E12" fill-opacity="0.90" stroke="#2E3648" stroke-width="1"/>
    <circle cx="{px + 34}" cy="{py + ph - 32}" r="4" fill="#E5322D"/>
    <circle cx="{px + 46}" cy="{py + ph - 32}" r="4" fill="#F59A0B"/>
    <circle cx="{px + 58}" cy="{py + ph - 32}" r="4" fill="#12A15F"/>
    <circle cx="{px + 70}" cy="{py + ph - 32}" r="4" fill="#1769FF"/>
    <circle cx="{px + 82}" cy="{py + ph - 32}" r="4" fill="#7A35E8"/>
    <text x="{px + 98}" y="{py + ph - 28}" font-family="{MONO}" font-size="10" fill="#D5DCE6" letter-spacing="0.05em">25 DARK · 10 LIGHT · NO SAVE DATA</text>
  </g>
  <rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="14" ry="14" fill="none" stroke="{BANNER_BORDER}" stroke-width="1.2"/>

  {mark_group}
  <text x="66" y="346" font-family="{SANS}" font-size="94" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">Prism</text>
  <text x="70" y="396" font-family="{SANS}" font-size="25" font-weight="400" fill="{DARK_SUB}">Themes for the whole interface.</text>
  <text x="70" y="438" font-family="{SANS}" font-size="16" font-weight="400" fill="{DARK_MUTED}">35 themes, 35 fonts, and frosted glass</text>
  <text x="70" y="462" font-family="{SANS}" font-size="16" font-weight="400" fill="{DARK_MUTED}">shaders. Live edits with zero save impact.</text>
  {pills}
</svg>"""


def build_thumbnail_svg() -> str:
    w = h = THUMB_SIZE
    cx, cy, cw, ch = 204, 244, 276, 236

    need_bars = (
        ("#2BE38A", 0.86),
        ("#38BDF8", 0.68),
        ("#F59A0B", 0.78),
    )
    bars_svg = "".join(
        f'<rect x="{cx + 22}" y="{cy + 114 + i * 26}" width="{cw - 44}" height="12" rx="5" fill="#1D2230"/>'
        f'<rect x="{cx + 22}" y="{cy + 114 + i * 26}" width="{(cw - 44) * pct:.1f}" height="12" rx="5" fill="{col}" opacity="0.94"/>'
        for i, (col, pct) in enumerate(need_bars)
    )
    dots_svg = "".join(
        f'<circle cx="{cx + 32 + i * 28}" cy="{cy + 206}" r="7.5" fill="{col}"/>'
        for i, col in enumerate(SWATCH_COLORS)
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <pattern id="pt-grid" width="36" height="36" patternUnits="userSpaceOnUse">
      <path d="M 36 0 L 0 0 0 36" fill="none" stroke="#171D28" stroke-width="1"/>
    </pattern>
    <radialGradient id="pt-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{PRISM_VIOLET}" stop-opacity="0.38"/>
      <stop offset="100%" stop-color="{PRISM_VIOLET}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="pt-tl" cx="20%" cy="18%" r="68%">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="0.96"/>
      <stop offset="46%" stop-color="{DARK_BG}" stop-opacity="0.84"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="pt-spectrum" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#E5322D"/>
      <stop offset="25%" stop-color="#F59A0B"/>
      <stop offset="50%" stop-color="#12A15F"/>
      <stop offset="75%" stop-color="#1769FF"/>
      <stop offset="100%" stop-color="#7A35E8"/>
    </linearGradient>
    <linearGradient id="pt-hsv-val" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.26"/>
      <stop offset="55%" stop-color="#000000" stop-opacity="0"/>
      <stop offset="100%" stop-color="#0B0D14" stop-opacity="0.58"/>
    </linearGradient>
  </defs>

  <rect width="{w}" height="{h}" fill="{DARK_BG}"/>
  <rect width="{w}" height="{h}" fill="url(#pt-grid)"/>
  <ellipse cx="340" cy="350" rx="220" ry="190" fill="url(#pt-glow)"/>
  <path d="M120,440 C240,300 370,450 530,240" fill="none" stroke="url(#pt-spectrum)" stroke-width="28" opacity="0.16"/>

  <rect width="{w}" height="{h}" fill="url(#pt-tl)"/>

  {styled_box_svg(cx, cy, cw, ch, "chamfered", "#151326", PRISM_VIOLET, sw=1.8, c=14, fill_opacity=0.90)}
  <path d="M{cx + 14},{cy + 1} H{cx + cw - 14}" stroke="#FFFFFF" stroke-width="1" opacity="0.24"/>
  <text x="{cx + 22}" y="{cy + 30}" font-family="{MONO}" font-size="11" font-weight="600" fill="#D8C9FF" letter-spacing="0.06em">THEME STUDIO</text>
  <text x="{cx + cw - 22}" y="{cy + 30}" text-anchor="end" font-family="{MONO}" font-size="10" font-weight="600" fill="{PRISM_BRIGHT}">LIVE</text>
  <line x1="{cx + 22}" y1="{cy + 40}" x2="{cx + cw - 22}" y2="{cy + 40}" stroke="#2A2546" stroke-width="1"/>

  <rect x="{cx + 22}" y="{cy + 52}" width="{cw - 44}" height="46" rx="7" fill="url(#pt-spectrum)"/>
  <rect x="{cx + 22}" y="{cy + 52}" width="{cw - 44}" height="46" rx="7" fill="url(#pt-hsv-val)" stroke="#3D465E" stroke-width="1"/>
  <circle cx="{cx + cw - 52}" cy="{cy + 73}" r="8" fill="none" stroke="#FFFFFF" stroke-width="2.2"/>
  <circle cx="{cx + cw - 52}" cy="{cy + 73}" r="4" fill="{PRISM_VIOLET}"/>

  {bars_svg}
  {dots_svg}
  <rect x="{cx + cw - 92}" y="{cy + 194}" width="70" height="24" rx="5" fill="{PRISM_VIOLET}"/>
  <text x="{cx + cw - 57}" y="{cy + 210}" text-anchor="middle" font-family="{MONO}" font-size="10" font-weight="600" fill="#FFFFFF">APPLY</text>

  {prism_logo_a(28, 28, 104)}
  <text x="38" y="206" font-family="{SANS}" font-size="76" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">Prism</text>
  <rect x="42" y="228" width="48" height="5" rx="2.5" fill="{PRISM_BRIGHT}"/>
  <text x="42" y="262" font-family="{MONO}" font-size="16" font-weight="600" fill="{DARK_SUB}" letter-spacing="0.06em">35 THEMES</text>
  <rect x="1" y="1" width="510" height="510" fill="none" stroke="#26303E" stroke-width="2"/>
</svg>"""


def build_section_header_svg(spec: PrismSectionSpec) -> str:
    focus_col = SWATCH_COLORS[spec.focus_idx]
    focus_x = 1260 + spec.focus_idx * 164 + 72
    focus_y = 139 + round(36.0 * math.sin(spec.phase + spec.focus_idx * 0.9)) + 53

    r_y1 = 266 + round(36.0 * math.sin(spec.phase))
    r_y2 = 112 + round(34.0 * math.cos(spec.phase + 0.6))
    r_y3 = 286 + round(34.0 * math.sin(spec.phase + 1.4))
    r_y4 = 128 + round(32.0 * math.cos(spec.phase + 2.1))

    chips: list[str] = []
    for i, col in enumerate(SWATCH_COLORS):
        cx = 1260 + i * 164
        cy = 139 + round(36.0 * math.sin(spec.phase + i * 0.9))
        focused = i == spec.focus_idx
        fill_op = 0.96 if focused else 0.86
        stroke_w = 2.8 if focused else 1.8
        stroke_op = 0.98 if focused else 0.58
        accent_tint = (
            f'<rect x="{cx}" y="{cy}" width="144" height="106" rx="12" fill="{col}" fill-opacity="0.16"/>'
            if focused
            else ""
        )
        chips.append(
            f'<rect x="{cx}" y="{cy}" width="144" height="106" rx="12" '
            f'fill="#141822" fill-opacity="{fill_op:.2f}" stroke="{col}" '
            f'stroke-width="{stroke_w:.1f}" stroke-opacity="{stroke_op:.2f}"/>'
            f"{accent_tint}"
            f'<rect x="{cx + 18}" y="{cy + 22}" width="{"82" if focused else "64"}" height="10" rx="4" fill="{col}" opacity="{"1.0" if focused else "0.85"}"/>'
            f'<rect x="{cx + 18}" y="{cy + 46}" width="108" height="8" rx="4" fill="{"#3B465E" if focused else "#2A3346"}"/>'
            f'<rect x="{cx + 18}" y="{cy + 64}" width="84" height="8" rx="4" fill="{"#2F394F" if focused else "#232B3C"}"/>'
            + (
                f'<circle cx="{cx + 118}" cy="{cy + 27}" r="5" fill="{col}"/>'
                if focused
                else ""
            )
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{BANNER_W}" height="{BANNER_H}" viewBox="0 0 {BANNER_W} {BANNER_H}">
  <defs>
    {banner_clip_def()}
    <linearGradient id="p-hdr-fade" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="74%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="p-hdr-spec" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#E5322D"/>
      <stop offset="25%" stop-color="#F59A0B"/>
      <stop offset="50%" stop-color="#12A15F"/>
      <stop offset="75%" stop-color="#1769FF"/>
      <stop offset="100%" stop-color="#7A35E8"/>
    </linearGradient>
    <radialGradient id="p-hdr-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{PRISM_VIOLET}" stop-opacity="0.30"/>
      <stop offset="100%" stop-color="{PRISM_VIOLET}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="p-hdr-focus" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{focus_col}" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="{focus_col}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="p-hdr-halo" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="0.96"/>
      <stop offset="68%" stop-color="{DARK_BG}" stop-opacity="0.88"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <g clip-path="url(#banner-clip)">
    <rect width="{BANNER_W}" height="{BANNER_H}" fill="{DARK_BG}"/>
    <ellipse cx="1760" cy="192" rx="460" ry="220" fill="url(#p-hdr-glow)"/>
    <ellipse cx="{focus_x}" cy="{focus_y}" rx="200" ry="150" fill="url(#p-hdr-focus)"/>
    <path d="M980,{r_y1} C1340,{r_y2} 1680,{r_y3} 2200,{r_y4}" fill="none" stroke="url(#p-hdr-spec)" stroke-width="44" opacity="0.20"/>
    <path d="M980,{r_y1 + 26} C1340,{r_y2 + 26} 1680,{r_y3 + 26} 2200,{r_y4 + 26}" fill="none" stroke="url(#p-hdr-spec)" stroke-width="10" opacity="0.26"/>
    {"".join(chips)}
    <rect x="0" y="0" width="1380" height="{BANNER_H}" fill="url(#p-hdr-fade)"/>
    <rect x="108" y="136" width="8" height="106" rx="4" fill="{PRISM_BRIGHT}"/>
    <text x="148" y="232" font-family="{SANS}" font-size="119" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">{esc(spec.title)}</text>
    <circle cx="2294" cy="192" r="130" fill="url(#p-hdr-halo)"/>
    {prism_logo_a(2196, 94, 196)}
  </g>
  {banner_border_rect()}
</svg>"""


def build_card_svg() -> str:
    mark_group = prism_logo_a(163, 56, 272)
    chips = "".join(
        f'<rect x="{1560 + i * 190}" y="{114 + (i % 2) * 42}" width="164" height="114" rx="12" '
        f'fill="#151924" fill-opacity="0.92" stroke="{col}" stroke-width="2" stroke-opacity="0.82"/>'
        f'<rect x="{1580 + i * 190}" y="{138 + (i % 2) * 42}" width="72" height="10" rx="4" fill="{col}"/>'
        f'<rect x="{1580 + i * 190}" y="{164 + (i % 2) * 42}" width="122" height="8" rx="4" fill="#2A3346"/>'
        for i, col in enumerate(SWATCH_COLORS)
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{BANNER_W}" height="{BANNER_H}" viewBox="0 0 {BANNER_W} {BANNER_H}">
  <defs>
    {banner_clip_def("cpa-clip")}
    <linearGradient id="cpa-fade" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="50%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="cpa-glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{PRISM_VIOLET}" stop-opacity="0.30"/>
      <stop offset="100%" stop-color="{PRISM_VIOLET}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <g clip-path="url(#cpa-clip)">
    <rect width="{BANNER_W}" height="{BANNER_H}" fill="{DARK_BG}"/>
    <ellipse cx="2040" cy="192" rx="420" ry="220" fill="url(#cpa-glow)"/>
    {chips}
    <rect x="1408" y="0" width="520" height="{BANNER_H}" fill="url(#cpa-fade)"/>
    {mark_group}
    <text x="580" y="188" font-family="{SANS}" font-size="105" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">Prism</text>
    <text x="584" y="276" font-family="{SANS}" font-size="59" font-weight="400" fill="{DARK_SUB}" letter-spacing="0.01em">Themes for the whole interface</text>
  </g>
  {banner_border_rect(BANNER_BORDER)}
</svg>"""


def asset_specs() -> tuple[AssetSpec, ...]:
    return (
        AssetSpec(
            PRISM_DIR / "Preview.png",
            PREVIEW_W,
            PREVIEW_H,
            max_bytes=PREVIEW_MAX_BYTES,
        ),
        AssetSpec(PRISM_DIR / "Thumbnail.png", THUMB_SIZE, THUMB_SIZE),
        AssetSpec(
            PRISM_DIR / "ModIcon.png",
            ICON_SIZE,
            ICON_SIZE,
            require_rgba=True,
            rounded_corners=True,
        ),
        *(
            AssetSpec(
                PRISM_DIR / f"SectionHeader{spec.key}.png",
                BANNER_W,
                BANNER_H,
                require_rgba=True,
                rounded_corners=True,
            )
            for spec in SECTIONS
        ),
        AssetSpec(
            SHARED_DIR / "CardPrism.png",
            BANNER_W,
            BANNER_H,
            require_rgba=True,
            rounded_corners=True,
        ),
    )


def generate_all() -> None:
    with tempfile.TemporaryDirectory(prefix="prism_svg_") as tmp:
        tmp_dir = Path(tmp)
        render_svg(
            build_prism_mod_icon_svg(),
            PRISM_DIR / "ModIcon.png",
            ICON_SIZE,
            ICON_SIZE,
            tmp_dir,
        )
        render_svg(
            build_preview_svg(),
            PRISM_DIR / "Preview.png",
            PREVIEW_W,
            PREVIEW_H,
            tmp_dir,
        )
        render_svg(
            build_thumbnail_svg(),
            PRISM_DIR / "Thumbnail.png",
            THUMB_SIZE,
            THUMB_SIZE,
            tmp_dir,
        )
        for spec in SECTIONS:
            render_svg(
                build_section_header_svg(spec),
                PRISM_DIR / f"SectionHeader{spec.key}.png",
                BANNER_W,
                BANNER_H,
                tmp_dir,
            )
        render_svg(
            build_card_svg(),
            SHARED_DIR / "CardPrism.png",
            BANNER_W,
            BANNER_H,
            tmp_dir,
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate and verify Direction A Steam Workshop assets for Prism."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify all 15 generated Prism assets without re-rendering.",
    )
    args = parser.parse_args()

    if not args.check:
        generate_all()
    return 0 if check_assets(asset_specs(), "Prism") else 1


if __name__ == "__main__":
    raise SystemExit(main())
