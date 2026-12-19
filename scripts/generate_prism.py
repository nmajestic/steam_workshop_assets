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
    corner_path,
    esc,
    meta_line_svg,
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
        '<rect x="46" y="44" width="22" height="14" rx="3" fill="#E5322D"/>'
        '<rect x="76" y="44" width="22" height="14" rx="3" fill="#F59A0B"/>'
        '<rect x="106" y="44" width="22" height="14" rx="3" fill="#12A15F"/>'
        '<rect x="148" y="46" width="62" height="10" rx="4" fill="#3B475C"/>'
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
    ground = "#111318"
    mark_group = prism_logo_a(64, 64, 72)

    spectrum_rule = "".join(
        f'<rect x="{66 + i * 24}" y="390" width="24" height="4" fill="{col}"/>'
        for i, col in enumerate(SWATCH_COLORS)
    )
    left_meta = meta_line_svg(
        66,
        650,
        ("25 dark & 10 light", "5 frame styles", "No restart"),
        text_color="#A1AAB8",
        sep_color="#3E4656",
        accent_index=-1,
        accent_color=PRISM_BRIGHT,
    )

    # Plate 1 (Back-Upper-Right): Phoebe warm daylight light theme
    # Box: x=844..1246, y=38..360. Unobstructed zones: y < 150 or x >= 974.
    phoebe_rows = (
        ("Mara", "Builder", 0.86, (1, 2, 3)),
        ("Torin", "Smith", 0.72, (2, 1, 3)),
        ("Sable", "Medic", 0.91, (3, 2, 1)),
        ("Vex", "Scholar", 0.64, (2, 3, 1)),
    )
    phoebe_parts: list[str] = []
    for i, (name, role, skill, prios) in enumerate(phoebe_rows):
        ry = 148 + i * 46
        if i > 0:
            phoebe_parts.append(
                f'<line x1="976" y1="{ry}" x2="1224" y2="{ry}" stroke="#D6CEBF" stroke-width="1"/>'
            )
        phoebe_parts.append(
            f'<text x="978" y="{ry + 19}" font-family="{SANS}" font-size="13" font-weight="600" fill="#1F2421">{name}</text>'
            f'<text x="978" y="{ry + 35}" font-family="{SANS}" font-size="10.5" font-weight="400" fill="#686257">{role}</text>'
            f'<rect x="1044" y="{ry + 16}" width="62" height="6" rx="1.5" fill="#DDD5C6"/>'
            f'<rect x="1044" y="{ry + 16}" width="{62 * skill:.1f}" height="6" rx="1.5" fill="#3D7A5A"/>'
        )
        for j, prio in enumerate(prios):
            bx = 1122 + j * 34
            by = ry + 10
            if prio == 1:
                bfill, bstroke, btext = "#3D7A5A", "#2F6247", "#F7F4EC"
            elif prio == 2:
                bfill, bstroke, btext = "#E5DFD3", "#3D7A5A", "#1F2421"
            else:
                bfill, bstroke, btext = "#EAE4D8", "#C8BFAE", "#686257"
            phoebe_parts.append(
                f'<rect x="{bx}" y="{by}" width="24" height="24" rx="2" fill="{bfill}" stroke="{bstroke}" stroke-width="1"/>'
                f'<text x="{bx + 12}" y="{by + 16}" text-anchor="middle" font-family="{MONO}" font-size="11.5" font-weight="600" fill="{btext}">{prio}</text>'
            )

    # Plate 2 (Back-Lower-Right): Console phosphor emerald terminal
    # Box: x=880..1246, y=396..676. Unobstructed: x >= 974 (above y=576) & full width y >= 586.
    console_rows = (
        ("Steel", "1,420", "#E4FAEE"),
        ("Plasteel", "280", "#E4FAEE"),
        ("Components", "44", "#E4FAEE"),
        ("Power", "+2.4 kW", "#2BE38A"),
    )
    console_parts: list[str] = []
    for i, (label, val, vcol) in enumerate(console_rows):
        cy = 468 + i * 26
        if i > 0:
            console_parts.append(
                f'<line x1="976" y1="{cy - 17}" x2="1224" y2="{cy - 17}" stroke="#143224" stroke-width="1"/>'
            )
        console_parts.append(
            f'<text x="976" y="{cy}" font-family="{MONO}" font-size="12" font-weight="400" fill="#7AB89A">{label}</text>'
            f'<text x="1224" y="{cy}" text-anchor="end" font-family="{MONO}" font-size="12" font-weight="600" fill="{vcol}">{val}</text>'
        )

    # Plate 3 (Top-Center): Empire royal aubergine & gold colonist strip
    # Box: x=504..820, y=38..134.
    empire_pawns = (
        ("Mara", 0.88, "#E0A96D", "#2E1C34"),
        ("Torin", 0.74, "#C9935B", "#271B31"),
        ("Sable", 0.62, "#D97757", "#321C2B"),
    )
    empire_parts: list[str] = []
    for i, (name, mood, bar_c, port_bg) in enumerate(empire_pawns):
        tx = 520 + i * 98
        ty = 68
        empire_parts.append(
            f'<rect x="{tx}" y="{ty}" width="88" height="52" rx="3" fill="#241728" stroke="#59384D" stroke-width="1"/>'
            f'<line x1="{tx}" y1="{ty + 0.75}" x2="{tx + 88}" y2="{ty + 0.75}" stroke="#E0A96D" stroke-width="1.5" opacity="0.78"/>'
            f'<rect x="{tx + 6}" y="{ty + 7}" width="26" height="29" rx="2" fill="{port_bg}" stroke="#4E3145" stroke-width="1"/>'
            f'<rect x="{tx + 14}" y="{ty + 11}" width="10" height="11" rx="4" fill="#ECDAD0"/>'
            f'<polygon points="{tx + 9},{ty + 35} {tx + 13},{ty + 24} {tx + 25},{ty + 24} {tx + 29},{ty + 35}" fill="#B798A6"/>'
            f'<text x="{tx + 38}" y="{ty + 20}" font-family="{SANS}" font-size="11.5" font-weight="600" fill="#F5EAE0">{name}</text>'
            f'<text x="{tx + 38}" y="{ty + 34}" font-family="{MONO}" font-size="9.5" font-weight="500" fill="#C7A8B7">{int(mood * 100)}%</text>'
            f'<rect x="{tx + 6}" y="{ty + 42}" width="76" height="4" rx="1" fill="#35213A"/>'
            f'<rect x="{tx + 6}" y="{ty + 42}" width="{76 * mood:.1f}" height="4" rx="1" fill="{bar_c}"/>'
        )

    # Plate 4 (Foreground Hero): Archotech obsidian indigo chamfered inspector
    # Box: x=504..956, y=158..564.
    arch_shadow_d = corner_path(514, 170, 452, 406, "chamfered", c=14)
    need_specs = (
        ("Mood", 0.84, "#2BE38A"),
        ("Rest", 0.68, "#38BDF8"),
        ("Recreation", 0.76, PRISM_BRIGHT),
        ("Beauty", 0.91, "#F59A0B"),
    )
    need_parts: list[str] = []
    for i, (lbl, pct, col) in enumerate(need_specs):
        ny = 266 + i * 30
        need_parts.append(
            f'<text x="526" y="{ny + 11}" font-family="{SANS}" font-size="12.5" font-weight="500" fill="#D2D6E6">{lbl}</text>'
            f'<rect x="616" y="{ny + 2}" width="268" height="10" rx="2" fill="#231F3C"/>'
            f'<rect x="616" y="{ny + 2}" width="{268 * pct:.1f}" height="10" rx="2" fill="{col}" opacity="0.94"/>'
            f'<line x1="683" y1="{ny + 2}" x2="683" y2="{ny + 12}" stroke="#151326" stroke-width="1" opacity="0.5"/>'
            f'<line x1="750" y1="{ny + 2}" x2="750" y2="{ny + 12}" stroke="#151326" stroke-width="1" opacity="0.5"/>'
            f'<line x1="817" y1="{ny + 2}" x2="817" y2="{ny + 12}" stroke="#151326" stroke-width="1" opacity="0.5"/>'
            f'<text x="934" y="{ny + 11}" text-anchor="end" font-family="{MONO}" font-size="12" font-weight="600" fill="#E6E9F2">{int(pct * 100)}%</text>'
        )

    corner_specs = (
        ("Rounded", "rounded"),
        ("Chamfer", "chamfered"),
        ("Notched", "notched"),
        ("Ornate", "ornate"),
        ("Inset", "insetDouble"),
    )
    cs_parts: list[str] = []
    for i, (lbl, sty) in enumerate(corner_specs):
        sx = 526 + i * 84
        sy = 488
        active = i == 1
        bx, by, bw, bh, bc = (sx + 3, sy + 2, 66, 30, 6) if sty == "ornate" else (sx, sy, 72, 34, 7)
        cs_parts.append(
            styled_box_svg(
                bx,
                by,
                bw,
                bh,
                sty,
                "#241C44" if active else "#1A1730",
                PRISM_BRIGHT if active else "#4C4670",
                sw=1.6 if active else 1.2,
                c=bc,
                accent="#D8C9FF" if active else "#7770A0",
            )
            + f'<text x="{sx + 36}" y="{sy + 51}" text-anchor="middle" font-family="{SANS}" '
            f'font-size="11" font-weight="{"600" if active else "400"}" '
            f'fill="{"#F3F4F5" if active else "#9A95BA"}">{lbl}</text>'
        )

    # Bottom-Center Unboxed Palette Strip (x=504..856, y=596..660)
    palette_bars = "".join(
        f'<rect x="{504 + i * 36}" y="612" width="36" height="6" fill="{col}"/>'
        for i, col in enumerate(SWATCH_COLORS)
    )
    palette_meta = meta_line_svg(
        504,
        646,
        ("35 themes", "35 fonts", "prism:v1: share codes"),
        text_color="#9DA4B2",
        sep_color="#3E4656",
        font_size=12.0,
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{PREVIEW_W}" height="{PREVIEW_H}" viewBox="0 0 {PREVIEW_W} {PREVIEW_H}">
  <defs>
    <linearGradient id="pa-spectrum" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#E5322D"/>
      <stop offset="25%" stop-color="#F59A0B"/>
      <stop offset="50%" stop-color="#12A15F"/>
      <stop offset="75%" stop-color="#1769FF"/>
      <stop offset="100%" stop-color="#7A35E8"/>
    </linearGradient>
    <linearGradient id="pa-opacity-grad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#7A35E8" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#A78BFA" stop-opacity="1"/>
    </linearGradient>
  </defs>

  <rect width="{PREVIEW_W}" height="{PREVIEW_H}" fill="{ground}"/>

  <!-- Plate 1: Phoebe (Warm Daylight Parchment Light Theme) -->
  {styled_box_svg(844, 38, 402, 322, "ornate", "#EFEAE0", "#B9B09E", sw=1.5, c=10, accent="#3D7A5A")}
  <text x="866" y="72" font-family="{SANS}" font-size="18" font-weight="700" fill="#1F2421">Phoebe</text>
  <text x="866" y="92" font-family="{SANS}" font-size="12" font-weight="400" fill="#5D6158">Work priorities</text>
  <text x="1224" y="72" text-anchor="end" font-family="{MONO}" font-size="11" font-weight="600" fill="#3D7A5A">Light / Ornate</text>
  <line x1="866" y1="106" x2="1224" y2="106" stroke="#D6CEBF" stroke-width="1"/>
  <rect x="866" y="121" width="12" height="12" rx="2" fill="#3D7A5A"/>
  <path d="M869,127 L871.5,129.5 L875.5,124.5" fill="none" stroke="#F7F4EC" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
  <text x="885" y="131" font-family="{SANS}" font-size="11.5" font-weight="500" fill="#3C423D">Manual</text>
  <text x="978" y="132" font-family="{MONO}" font-size="10" font-weight="600" fill="#6E685C">Pawn</text>
  <text x="1044" y="132" font-family="{MONO}" font-size="10" font-weight="600" fill="#6E685C">Skill</text>
  <text x="1134" y="132" text-anchor="middle" font-family="{MONO}" font-size="10" font-weight="600" fill="#6E685C">Bld</text>
  <text x="1168" y="132" text-anchor="middle" font-family="{MONO}" font-size="10" font-weight="600" fill="#6E685C">Crf</text>
  <text x="1202" y="132" text-anchor="middle" font-family="{MONO}" font-size="10" font-weight="600" fill="#6E685C">Lab</text>
  {"".join(phoebe_parts)}
  <text x="978" y="346" font-family="{MONO}" font-size="10" font-weight="500" fill="#777063">Daylight parchment / #EFEAE0</text>

  <!-- Plate 2: Console (Phosphor Emerald Terminal) -->
  {styled_box_svg(880, 396, 366, 280, "notched", "#0B1410", "#1F6E4A", sw=1.5, c=10, accent="#2BE38A")}
  <text x="976" y="432" font-family="{SANS}" font-size="16" font-weight="700" fill="#D8F5E5">Console</text>
  <text x="1224" y="432" text-anchor="end" font-family="{MONO}" font-size="11" font-weight="600" fill="#2BE38A">Notched</text>
  <line x1="976" y1="444" x2="1224" y2="444" stroke="#183D2B" stroke-width="1"/>
  {"".join(console_parts)}
  <line x1="900" y1="586" x2="1224" y2="586" stroke="#1B4732" stroke-width="1"/>
  <text x="900" y="608" font-family="{MONO}" font-size="11" font-weight="500" fill="#7AB89A">Grid load</text>
  <text x="1224" y="608" text-anchor="end" font-family="{MONO}" font-size="11" font-weight="600" fill="#2BE38A">64% / 21 °C</text>
  <rect x="900" y="618" width="324" height="8" rx="1" fill="#12261C"/>
  <rect x="900" y="618" width="207" height="8" rx="1" fill="#2BE38A"/>
  <line x1="981" y1="618" x2="981" y2="626" stroke="#0B1410" stroke-width="1.5"/>
  <line x1="1062" y1="618" x2="1062" y2="626" stroke="#0B1410" stroke-width="1.5"/>
  <line x1="1143" y1="618" x2="1143" y2="626" stroke="#0B1410" stroke-width="1.5"/>
  <text x="900" y="649" font-family="{MONO}" font-size="10.5" font-weight="400" fill="#5D9A7D">Colony grid nominal</text>
  <text x="1224" y="649" text-anchor="end" font-family="{MONO}" font-size="10.5" font-weight="500" fill="#4A7C64">#0B1410</text>

  <!-- Plate 3: Empire (Royal Aubergine & Gold Colonist Strip) -->
  {styled_box_svg(504, 38, 316, 96, "insetDouble", "#1D1320", "#6B455D", sw=1.4, c=9, accent="#E0A96D")}
  <text x="520" y="59" font-family="{SANS}" font-size="12.5" font-weight="700" fill="#F5EAE0">Empire</text>
  <text x="804" y="59" text-anchor="end" font-family="{MONO}" font-size="10" font-weight="600" fill="#E0A96D">Inset double</text>
  {"".join(empire_parts)}

  <!-- Plate 4: Archotech (Foreground Hero Obsidian Indigo Chamfered Inspector) -->
  <path d="{arch_shadow_d}" fill="#06070A" fill-opacity="0.72"/>
  {styled_box_svg(504, 158, 452, 406, "chamfered", "#151326", "#8B5CF6", sw=1.6, c=14, fill_opacity=0.97)}
  <path d="M518,159.5 H942" stroke="#FFFFFF" stroke-width="1" opacity="0.24"/>

  <text x="526" y="194" font-family="{SANS}" font-size="18" font-weight="700" fill="#F3F4F5">Mara</text>
  <text x="580" y="194" font-family="{SANS}" font-size="11.5" font-weight="400" fill="{PRISM_BRIGHT}">Architect</text>
  <text x="934" y="193" text-anchor="end" font-family="{MONO}" font-size="11" font-weight="500" fill="#C4B5FD">Archotech / Chamfered</text>

  <line x1="526" y1="244" x2="934" y2="244" stroke="#2B254A" stroke-width="1"/>
  <text x="526" y="232" font-family="{SANS}" font-size="13" font-weight="600" fill="#F3F4F5">Needs</text>
  <rect x="526" y="242" width="39" height="2" fill="{PRISM_BRIGHT}"/>
  <text x="598" y="232" font-family="{SANS}" font-size="13" font-weight="400" fill="#8D87B0">Gear</text>
  <text x="656" y="232" font-family="{SANS}" font-size="13" font-weight="400" fill="#8D87B0">Health</text>
  <text x="726" y="232" font-family="{SANS}" font-size="13" font-weight="400" fill="#8D87B0">Bio</text>

  {"".join(need_parts)}

  <line x1="526" y1="396" x2="934" y2="396" stroke="#2D274E" stroke-width="1"/>

  <rect x="526" y="414" width="226" height="20" rx="2" fill="url(#pa-spectrum)" stroke="#39335C" stroke-width="1"/>
  <rect x="719" y="410" width="6" height="28" rx="1" fill="#151326"/>
  <rect x="720.5" y="411" width="3" height="26" rx="0.5" fill="#FFFFFF"/>
  <rect x="526" y="446" width="14" height="14" rx="2" fill="{PRISM_VIOLET}" stroke="#C4A5FF" stroke-width="1"/>
  <text x="548" y="457" font-family="{MONO}" font-size="12" font-weight="600" fill="#E6E9F2">#7A35E8</text>
  <text x="618" y="457" font-family="{SANS}" font-size="11.5" font-weight="400" fill="#8D87B0">Accent hue</text>

  <text x="774" y="424" font-family="{SANS}" font-size="12" font-weight="400" fill="#A39EC4">Opacity</text>
  <text x="934" y="424" text-anchor="end" font-family="{MONO}" font-size="12" font-weight="600" fill="#E6E9F2">88%</text>
  <rect x="774" y="434" width="160" height="4" rx="1" fill="#272244"/>
  <rect x="774" y="434" width="141" height="4" rx="1" fill="url(#pa-opacity-grad)"/>
  <rect x="913" y="429" width="3" height="14" rx="0.5" fill="#FFFFFF"/>
  <text x="774" y="457" font-family="{SANS}" font-size="11.5" font-weight="400" fill="#8D87B0">Window blur</text>
  <text x="934" y="457" text-anchor="end" font-family="{MONO}" font-size="11.5" font-weight="600" fill="{PRISM_BRIGHT}">Active</text>

  {"".join(cs_parts)}

  <!-- Bottom-Center Unboxed Palette Strip -->
  {palette_bars}
  {palette_meta}

  <!-- Left Editorial Lockup -->
  {mark_group}
  <text x="62" y="366" font-family="{SANS}" font-size="116" font-weight="700" fill="{DARK_INK}" letter-spacing="-0.04em">Prism</text>
  {spectrum_rule}
  <text x="66" y="434" font-family="{SANS}" font-size="24" font-weight="400" fill="#B5BCC9">Themes for the whole interface.</text>
  <text x="66" y="472" font-family="{SANS}" font-size="16" font-weight="400" fill="#8893A6">35 themes, 35 fonts, and custom corner frames.</text>
  <text x="66" y="496" font-family="{SANS}" font-size="16" font-weight="400" fill="#8893A6">Instant edits with zero save impact.</text>
  {left_meta}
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
    swatches_svg = "".join(
        f'<rect x="{cx + 22 + i * 26}" y="{cy + 197}" width="18" height="18" rx="3" fill="{col}"'
        + (' stroke="#F3F4F5" stroke-width="1.6"' if i == len(SWATCH_COLORS) - 1 else "")
        + "/>"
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
  <text x="{cx + cw - 22}" y="{cy + 30}" text-anchor="end" font-family="{MONO}" font-size="10" font-weight="600" fill="{PRISM_BRIGHT}">#7A35E8</text>
  <line x1="{cx + 22}" y1="{cy + 40}" x2="{cx + cw - 22}" y2="{cy + 40}" stroke="#2A2546" stroke-width="1"/>

  <rect x="{cx + 22}" y="{cy + 52}" width="{cw - 44}" height="46" rx="7" fill="url(#pt-spectrum)"/>
  <rect x="{cx + 22}" y="{cy + 52}" width="{cw - 44}" height="46" rx="7" fill="url(#pt-hsv-val)" stroke="#3D465E" stroke-width="1"/>
  <rect x="{cx + cw - 55}" y="{cy + 48}" width="6" height="54" rx="1.5" fill="#151326"/>
  <rect x="{cx + cw - 54}" y="{cy + 49}" width="4" height="52" rx="1" fill="#FFFFFF"/>

  {bars_svg}
  {swatches_svg}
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
