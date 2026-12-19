#!/usr/bin/env python3
"""Generate and verify Direction A Steam Workshop assets for Deadlock.

Uses Python 3 stdlib and /usr/bin/rsvg-convert (via workshop_common). Intermediate
SVGs live inside a TemporaryDirectory so no stray .svg files are left in the repo.

Usage:
  python3 scripts/generate_deadlock.py          # render all 13 Deadlock assets and verify
  python3 scripts/generate_deadlock.py --check  # verify existing assets without rendering
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import math
import os
from pathlib import Path
import struct
import tempfile
import zlib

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
    esc,
    meta_line_svg,
    render_svg,
)

DEADLOCK_DIR = REPO_ROOT / "deadlock"

# Unified Custodian salvage palette
CERAMIC_HI = "#e6e2d7"
CERAMIC = "#d6d1c4"
CERAMIC_SH = "#b8b2a2"
CERAMIC_DK = "#918b7c"

TEAL_HI = "#7a9491"
TEAL = "#5b7573"
TEAL_SH = "#435857"
TEAL_RIM = "#9bb5b2"
OCHRE = "#c4a862"
OCHRE_DK = "#8f7539"
OPTIC_TEAL = "#6cb5b8"
OPTIC_TEAL_CORE = "#e2f7f7"

CRIMSON_HI = "#9c5649"
CRIMSON = "#7d3e34"
CRIMSON_SH = "#5e2c24"
CRIMSON_RIM = "#bc7365"
AMBER = "#d18a47"
AMBER_DK = "#945e30"
OPTIC_CRIMSON = "#c45248"
OPTIC_CRIMSON_CORE = "#fbd2c9"

IRON_HI = "#6e7270"
IRON = "#4d504e"
IRON_SH = "#363837"
IRON_DK = "#202221"
CRT_BG = "#14181b"
OPTIC_HOT = "#fce8b6"

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_BPP_BY_COLOR_TYPE = {0: 1, 2: 3, 4: 2, 6: 4}


@dataclass(frozen=True)
class DeadlockSectionSpec:
    key: str
    title: str
    jam: float
    balance: float
    phase: float


SECTIONS: tuple[DeadlockSectionSpec, ...] = (
    DeadlockSectionSpec("Overview", "Overview", 0.14, 0.08, 0.0),
    DeadlockSectionSpec("Features", "Features", 0.12, 0.24, 0.8),
    DeadlockSectionSpec("Factions", "Factions", 0.18, 0.0, 1.6),
    DeadlockSectionSpec("Installation", "Installation", 0.08, 0.36, 2.3),
    DeadlockSectionSpec("Compatibility", "Compatibility", 0.10, -0.18, 3.1),
    DeadlockSectionSpec("FAQ", "FAQ", 0.12, 0.14, 3.9),
    DeadlockSectionSpec("OtherMods", "Other Mods", 0.06, -0.06, 4.7),
    DeadlockSectionSpec("Development", "Development", 0.15, -0.28, 5.4),
    DeadlockSectionSpec("Credits", "Credits", 0.0, 0.0, 6.1),
)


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


def _make_chunk(chunk_type: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + chunk_type + payload + struct.pack(">I", crc)


def ensure_rgba_png(path: Path) -> None:
    """Convert an 8-bit RGB/greyscale PNG to 8-bit RGBA atomically in place."""
    raw = path.read_bytes()
    if len(raw) < 33 or raw[:8] != PNG_SIGNATURE:
        raise ValueError(f"{path}: invalid PNG signature")
    pos = 8
    ihdr: tuple[int, int, int, int, int, int, int] | None = None
    idat_parts: list[bytes] = []
    while pos + 12 <= len(raw):
        length, ctype = struct.unpack(">I4s", raw[pos : pos + 8])
        payload = raw[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", payload)
        elif ctype == b"IDAT":
            idat_parts.append(payload)
        elif ctype == b"IEND":
            break
    if ihdr is None:
        raise ValueError(f"{path}: missing IHDR chunk")
    width, height, bit_depth, color_type, comp, flt_m, interlace = ihdr
    if bit_depth != 8 or comp != 0 or flt_m != 0 or interlace != 0:
        raise ValueError(f"{path}: unsupported PNG header ({ihdr})")
    if color_type == 6:
        return
    if color_type not in _BPP_BY_COLOR_TYPE:
        raise ValueError(f"{path}: unsupported color_type {color_type}")

    bpp = _BPP_BY_COLOR_TYPE[color_type]
    stride = width * bpp
    decompressed = zlib.decompress(b"".join(idat_parts))
    prev = bytearray(stride)
    opaque_alpha = b"\xff" * width
    out_stream = bytearray()
    offset = 0
    for _ in range(height):
        flt = decompressed[offset]
        scan = decompressed[offset + 1 : offset + 1 + stride]
        offset += 1 + stride
        cur = bytearray(stride)
        if flt == 0:
            cur[:] = scan
        elif flt == 1:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (scan[i] + left) & 0xFF
        elif flt == 2:
            for i in range(stride):
                cur[i] = (scan[i] + prev[i]) & 0xFF
        elif flt == 3:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (scan[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif flt == 4:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                up = prev[i]
                up_left = prev[i - bpp] if i >= bpp else 0
                cur[i] = (scan[i] + _paeth(left, up, up_left)) & 0xFF
        else:
            raise ValueError(f"{path}: unknown PNG filter {flt}")
        row_out = bytearray(1 + width * 4)
        row_out[0] = 0
        if color_type == 2:
            row_out[1::4] = cur[0::3]
            row_out[2::4] = cur[1::3]
            row_out[3::4] = cur[2::3]
            row_out[4::4] = opaque_alpha
        elif color_type == 4:
            grey = cur[0::2]
            row_out[1::4] = grey
            row_out[2::4] = grey
            row_out[3::4] = grey
            row_out[4::4] = cur[1::2]
        else:
            row_out[1::4] = cur
            row_out[2::4] = cur
            row_out[3::4] = cur
            row_out[4::4] = opaque_alpha
        out_stream.extend(row_out)
        prev = cur

    compressed = zlib.compress(bytes(out_stream), 9)
    new_ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    out_png = (
        PNG_SIGNATURE
        + _make_chunk(b"IHDR", new_ihdr)
        + _make_chunk(b"IDAT", compressed)
        + _make_chunk(b"IEND", b"")
    )
    tmp_path = path.with_name(f".{path.name}.tmp")
    tmp_path.write_bytes(out_png)
    os.replace(tmp_path, path)
    os.chmod(path, 0o644)
    print(f"converted {path.relative_to(REPO_ROOT)} to RGBA32 ({len(out_png):,} bytes)")


def _ring_arc_path(cx: float, cy: float, r_out: float, r_in: float, a0_deg: float, a1_deg: float) -> str:
    a0 = math.radians(a0_deg)
    a1 = math.radians(a1_deg)
    ox0, oy0 = cx + r_out * math.cos(a0), cy + r_out * math.sin(a0)
    ox1, oy1 = cx + r_out * math.cos(a1), cy + r_out * math.sin(a1)
    ix1, iy1 = cx + r_in * math.cos(a1), cy + r_in * math.sin(a1)
    ix0, iy0 = cx + r_in * math.cos(a0), cy + r_in * math.sin(a0)
    large = 1 if (a1_deg - a0_deg) % 360 > 180 else 0
    return (
        f"M{ox0:.2f},{oy0:.2f} A{r_out:.2f},{r_out:.2f} 0 {large} 1 {ox1:.2f},{oy1:.2f} "
        f"L{ix1:.2f},{iy1:.2f} A{r_in:.2f},{r_in:.2f} 0 {large} 0 {ix0:.2f},{iy0:.2f} Z"
    )


def deadlock_logo_defs(prefix: str = "dl") -> str:
    return (
        f'<linearGradient id="{prefix}_teal" x1="0%" y1="0%" x2="100%" y2="100%">'
        f'<stop offset="0%" stop-color="{TEAL_HI}"/>'
        f'<stop offset="55%" stop-color="{TEAL}"/>'
        f'<stop offset="100%" stop-color="{TEAL_SH}"/>'
        "</linearGradient>"
        f'<linearGradient id="{prefix}_crim" x1="0%" y1="0%" x2="100%" y2="100%">'
        f'<stop offset="0%" stop-color="{CRIMSON_HI}"/>'
        f'<stop offset="55%" stop-color="{CRIMSON}"/>'
        f'<stop offset="100%" stop-color="{CRIMSON_SH}"/>'
        "</linearGradient>"
        f'<radialGradient id="{prefix}_eye" cx="52%" cy="40%" r="60%">'
        '<stop offset="0%" stop-color="#283034"/>'
        f'<stop offset="68%" stop-color="{CRT_BG}"/>'
        '<stop offset="100%" stop-color="#0a0c0e"/>'
        "</radialGradient>"
        f'<filter id="{prefix}_optic" x="-60%" y="-60%" width="220%" height="220%">'
        '<feGaussianBlur stdDeviation="3.2" result="b"/>'
        '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>'
        "</filter>"
    )


def deadlock_logo(
    x: float,
    y: float,
    size: float,
    *,
    jam: float = 0.14,
    prefix: str = "dl",
) -> str:
    """Fractured Custodian Core mark in 256x256 space scaled to size at (x, y)."""
    cx, cy, r = 128.0, 128.0, 96.0
    gap = r * 0.095
    dy = r * jam
    r_in = r * 0.56
    r_trim_out = r * 0.65
    r_trim_in = r * 0.57
    lx, ly = cx - gap, cy - dy
    rx, ry = cx + gap, cy + dy

    left_ring = _ring_arc_path(lx, ly, r, r_in, 94, 266)
    left_ceramic = _ring_arc_path(lx, ly, r_trim_out, r_trim_in, 96, 264)
    left_ochre = _ring_arc_path(lx, ly, r * 0.99, r * 0.88, 198, 232)

    right_ring = _ring_arc_path(rx, ry, r, r_in, -86, 86)
    right_amber = _ring_arc_path(rx, ry, r_trim_out, r_trim_in, -84, 84)
    right_scorch = _ring_arc_path(rx, ry, r * 0.99, r * 0.88, -50, -16)

    parts: list[str] = [
        '<g fill="#080a0c" stroke="#080a0c" stroke-width="11" stroke-linejoin="round" stroke-linecap="round">'
        f'<path d="{left_ring}"/><path d="{right_ring}"/>'
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r * 0.41:.1f}"/>'
        "</g>",
        f'<path d="{left_ring}" fill="url(#{prefix}_teal)" stroke="#0c0f12" stroke-width="3" stroke-linejoin="round"/>',
        f'<path d="{left_ceramic}" fill="{CERAMIC}" stroke="#0c0f12" stroke-width="2"/>',
        f'<path d="{left_ochre}" fill="{OCHRE}" stroke="#0c0f12" stroke-width="2"/>',
        f'<path d="{_ring_arc_path(lx, ly, r * 0.96, r * 0.91, 226, 260)}" fill="{TEAL_RIM}" opacity="0.65"/>',
    ]
    for deg in (132, 180, 228):
        rad = math.radians(deg)
        bx = lx + r * 0.79 * math.cos(rad)
        by = ly + r * 0.79 * math.sin(rad)
        parts.append(
            f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="4.6" fill="{IRON}" stroke="#0c0f12" stroke-width="1.6"/>'
            f'<circle cx="{bx + 1.3:.1f}" cy="{by - 1.3:.1f}" r="1.5" fill="{TEAL_RIM}"/>'
        )

    parts.extend(
        [
            f'<path d="{right_ring}" fill="url(#{prefix}_crim)" stroke="#0c0f12" stroke-width="3" stroke-linejoin="round"/>',
            f'<path d="{right_amber}" fill="{AMBER}" stroke="#0c0f12" stroke-width="2"/>',
            f'<path d="{right_scorch}" fill="{CRIMSON_RIM}" opacity="0.7"/>',
            f'<line x1="{rx + r * 0.68:.1f}" y1="{ry + r * 0.14:.1f}" x2="{rx + r * 0.94:.1f}" y2="{ry + r * 0.34:.1f}" '
            'stroke="#1c110f" stroke-width="2.4" stroke-linecap="round"/>',
        ]
    )
    for deg in (-48, 0, 48):
        rad = math.radians(deg)
        bx = rx + r * 0.79 * math.cos(rad)
        by = ry + r * 0.79 * math.sin(rad)
        parts.append(
            f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="4.6" fill="{IRON}" stroke="#0c0f12" stroke-width="1.6"/>'
            f'<circle cx="{bx + 1.3:.1f}" cy="{by - 1.3:.1f}" r="1.5" fill="{CRIMSON_RIM}"/>'
        )

    if abs(jam) > 0.01:
        parts.append(
            f'<path d="M{cx - 9:.1f},{cy - 54:.1f} L{cx + 3:.1f},{cy - 46:.1f} '
            f'L{cx - 4:.1f},{cy - 39:.1f} L{cx + 10:.1f},{cy - 44:.1f}" '
            f'fill="none" stroke="{OPTIC_HOT}" stroke-width="3" stroke-linecap="round" opacity="0.92"/>'
        )

    r_bez = r * 0.40
    r_glass = r * 0.31
    lr = r_glass * 0.62
    parts.extend(
        [
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_bez:.1f}" fill="{IRON}" stroke="#0c0f12" stroke-width="3"/>',
            f'<path d="{_ring_arc_path(cx, cy, r_bez * 0.95, r_glass * 1.03, -72, 20)}" fill="{IRON_HI}" opacity="0.82"/>',
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_glass:.1f}" fill="url(#{prefix}_eye)" stroke="#0c0f12" stroke-width="2.6"/>',
            f'<g filter="url(#{prefix}_optic)">',
            f'<path d="M{cx - r_glass * 0.08:.1f},{cy - lr:.1f} A{lr:.1f},{lr:.1f} 0 0 0 {cx - r_glass * 0.08:.1f},{cy + lr:.1f}" '
            f'fill="none" stroke="{OPTIC_TEAL}" stroke-width="4.4" stroke-linecap="round"/>',
            f'<path d="M{cx + r_glass * 0.08:.1f},{cy + lr * 0.72:.1f} L{cx + r_glass * 0.68:.1f},{cy - lr * 0.54:.1f}" '
            f'fill="none" stroke="{OPTIC_CRIMSON}" stroke-width="5.6" stroke-linecap="round"/>',
            f'<path d="M{cx + r_glass * 0.14:.1f},{cy + lr * 0.54:.1f} L{cx + r_glass * 0.60:.1f},{cy - lr * 0.40:.1f}" '
            f'fill="none" stroke="{AMBER}" stroke-width="2.8" stroke-linecap="round"/>',
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6.8" fill="{OPTIC_HOT}"/>',
            "</g>",
            f'<path d="M{cx + r_glass * 0.22:.1f},{cy - r_glass * 0.68:.1f} '
            f'A{r_glass * 0.72:.1f},{r_glass * 0.72:.1f} 0 0 1 {cx + r_glass * 0.66:.1f},{cy - r_glass * 0.22:.1f}" '
            'fill="none" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round" opacity="0.34"/>',
        ]
    )
    scale = size / 256.0
    return f'<g transform="translate({x:.2f},{y:.2f}) scale({scale:.5f})">{"".join(parts)}</g>'


def _bastion_bust(cx: float, cy: float, scale: float = 1.0) -> str:
    """Crisp vector Custodian salvage Bastion frame bust (ceramic + teal-slate + cyan CRT)."""
    parts = (
        # Rear comms antenna mast
        f'<line x1="-68" y1="-22" x2="-68" y2="-112" stroke="#0a0c0e" stroke-width="10" stroke-linecap="round"/>'
        f'<line x1="-68" y1="-22" x2="-68" y2="-112" stroke="{IRON_HI}" stroke-width="5" stroke-linecap="round"/>'
        f'<circle cx="-68" cy="-115" r="7" fill="{OCHRE}" stroke="#0a0c0e" stroke-width="2.8"/>'
        f'<rect x="-86" y="-88" width="36" height="9" rx="3" fill="{TEAL}" stroke="#0a0c0e" stroke-width="2.4"/>'
        f'<rect x="-82" y="-68" width="28" height="8" rx="3" fill="{TEAL_SH}" stroke="#0a0c0e" stroke-width="2.2"/>'
        # Broad bolted torso
        f'<path d="M-98,128 L-88,52 L-54,32 L54,32 L88,52 L98,128 Z" fill="{TEAL}" stroke="#0a0c0e" stroke-width="4" stroke-linejoin="round"/>'
        f'<path d="M-48,46 L48,46 L54,128 L-54,128 Z" fill="{CERAMIC_SH}" stroke="#0a0c0e" stroke-width="2.8"/>'
        f'<rect x="-36" y="60" width="72" height="14" rx="3" fill="{OCHRE}" stroke="#0a0c0e" stroke-width="2.2"/>'
        f'<rect x="-30" y="84" width="60" height="22" rx="4" fill="{IRON_DK}" stroke="#0a0c0e" stroke-width="2"/>'
        f'<rect x="-22" y="91" width="28" height="8" rx="2" fill="{OPTIC_TEAL}" opacity="0.88"/>'
        # Left heavy rounded pauldron + hazard band
        f'<path d="M-104,64 C-102,34 -74,24 -44,30 L-44,86 L-98,92 Z" fill="{TEAL_HI}" stroke="#0a0c0e" stroke-width="3.6" stroke-linejoin="round"/>'
        f'<path d="M-96,58 L-48,54" stroke="{OCHRE}" stroke-width="7" stroke-linecap="butt"/>'
        # Right bolted patch pauldron
        f'<path d="M44,30 C74,24 102,34 104,64 L98,92 L44,86 Z" fill="{TEAL_SH}" stroke="#0a0c0e" stroke-width="3.6" stroke-linejoin="round"/>'
        f'<rect x="52" y="42" width="38" height="28" rx="4" fill="{CERAMIC}" stroke="#0a0c0e" stroke-width="2.2"/>'
        # Neck cables
        f'<rect x="-26" y="18" width="52" height="20" rx="4" fill="{IRON_SH}" stroke="#0a0c0e" stroke-width="3"/>'
        f'<line x1="-12" y1="20" x2="-12" y2="36" stroke="{IRON_DK}" stroke-width="2.4"/>'
        f'<line x1="0" y1="20" x2="0" y2="36" stroke="{IRON_DK}" stroke-width="2.4"/>'
        f'<line x1="12" y1="20" x2="12" y2="36" stroke="{IRON_DK}" stroke-width="2.4"/>'
        # Ceramic dome helmet
        f'<path d="M-56,18 L-56,-42 C-56,-84 -32,-102 0,-102 C32,-102 56,-84 56,-42 L56,18 L34,28 L-34,28 Z" '
        f'fill="{CERAMIC}" stroke="#0a0c0e" stroke-width="4" stroke-linejoin="round"/>'
        f'<path d="M-16,-100 L16,-100 L14,-54 L-14,-54 Z" fill="{TEAL}" stroke="#0a0c0e" stroke-width="2.2"/>'
        # Ear sensor pods
        f'<rect x="-68" y="-44" width="14" height="36" rx="4" fill="{TEAL_SH}" stroke="#0a0c0e" stroke-width="3"/>'
        f'<rect x="54" y="-44" width="14" height="36" rx="4" fill="{TEAL_SH}" stroke="#0a0c0e" stroke-width="3"/>'
        # Recessed CRT bezel & cyan concentric reticle
        f'<rect x="-42" y="-54" width="84" height="60" rx="10" fill="{IRON}" stroke="#0a0c0e" stroke-width="3.2"/>'
        f'<rect x="-34" y="-46" width="68" height="44" rx="6" fill="{CRT_BG}" stroke="#0a0c0e" stroke-width="2"/>'
        f'<circle cx="0" cy="-24" r="15" fill="none" stroke="{OPTIC_TEAL}" stroke-width="3.2" opacity="0.95"/>'
        f'<circle cx="0" cy="-24" r="6" fill="{OPTIC_TEAL_CORE}"/>'
        f'<line x1="-22" y1="-24" x2="-10" y2="-24" stroke="{OPTIC_TEAL}" stroke-width="2.4" stroke-linecap="round"/>'
        f'<line x1="10" y1="-24" x2="22" y2="-24" stroke="{OPTIC_TEAL}" stroke-width="2.4" stroke-linecap="round"/>'
        f'<line x1="0" y1="-42" x2="0" y2="-33" stroke="{OPTIC_TEAL}" stroke-width="2.2" stroke-linecap="round"/>'
        f'<line x1="0" y1="-15" x2="0" y2="-6" stroke="{OPTIC_TEAL}" stroke-width="2.2" stroke-linecap="round"/>'
        # Rivets
        f'<circle cx="-78" cy="112" r="3.4" fill="{IRON_DK}"/><circle cx="78" cy="112" r="3.4" fill="{IRON_DK}"/>'
        f'<circle cx="-40" cy="40" r="3.0" fill="{IRON_DK}"/><circle cx="40" cy="40" r="3.0" fill="{IRON_DK}"/>'
        f'<circle cx="59" cy="49" r="2.2" fill="{IRON_DK}"/><circle cx="83" cy="63" r="2.2" fill="{IRON_DK}"/>'
        # Glass reflection tick
        '<path d="M12,-41 L27,-41 L27,-31" fill="none" stroke="#ffffff" stroke-width="2" stroke-linecap="round" opacity="0.28"/>'
    )
    return f'<g transform="translate({cx:.1f},{cy:.1f}) scale({scale:.4f})">{parts}</g>'


def _breach_bust(cx: float, cy: float, scale: float = 1.0) -> str:
    """Crisp vector Custodian salvage Breach frame bust (oxidized crimson + scorched amber + red CRT)."""
    parts = (
        # Twin rusted exhaust stacks
        f'<rect x="46" y="-114" width="18" height="92" rx="4" fill="{IRON_SH}" stroke="#0a0c0e" stroke-width="3.6"/>'
        f'<rect x="70" y="-102" width="16" height="80" rx="4" fill="{CRIMSON_SH}" stroke="#0a0c0e" stroke-width="3.6"/>'
        f'<circle cx="55" cy="-94" r="3.2" fill="#0a0c0e"/><circle cx="55" cy="-78" r="3.2" fill="#0a0c0e"/>'
        f'<circle cx="78" cy="-84" r="2.8" fill="#0a0c0e"/><circle cx="78" cy="-68" r="2.8" fill="#0a0c0e"/>'
        f'<ellipse cx="52" cy="-126" rx="14" ry="7" fill="#525a63" opacity="0.45"/>'
        f'<ellipse cx="72" cy="-120" rx="10" ry="5" fill="#525a63" opacity="0.35"/>'
        # Jagged industrial torso
        f'<path d="M-98,128 L-86,48 L-52,32 L52,32 L86,48 L98,128 Z" fill="{CRIMSON_SH}" stroke="#0a0c0e" stroke-width="4" stroke-linejoin="round"/>'
        f'<path d="M-46,44 L48,44 L54,128 L-54,128 Z" fill="{IRON_DK}" stroke="#0a0c0e" stroke-width="2.8"/>'
        f'<path d="M-38,56 L38,56 L34,76 L-34,76 Z" fill="{AMBER}" stroke="#0a0c0e" stroke-width="2.2"/>'
        f'<path d="M-30,56 L-18,76 M-10,56 L2,76 M10,56 L22,76" stroke="#1b1412" stroke-width="5"/>'
        f'<rect x="-24" y="88" width="48" height="22" rx="3" fill="{IRON_SH}" stroke="#0a0c0e" stroke-width="2"/>'
        f'<rect x="-18" y="94" width="36" height="4" rx="2" fill="{OPTIC_CRIMSON}"/>'
        f'<rect x="-18" y="101" width="24" height="4" rx="2" fill="{AMBER}"/>'
        # Heavy angular breach pauldrons
        f'<path d="M-108,68 L-92,28 L-44,32 L-46,88 L-98,94 Z" fill="{CRIMSON}" stroke="#0a0c0e" stroke-width="3.6" stroke-linejoin="round"/>'
        f'<path d="M-98,62 L-50,52" stroke="{AMBER}" stroke-width="6.5" stroke-linecap="butt"/>'
        f'<path d="M44,32 L92,26 L108,68 L98,94 L46,88 Z" fill="{CRIMSON_HI}" stroke="#0a0c0e" stroke-width="3.6" stroke-linejoin="round"/>'
        f'<line x1="60" y1="42" x2="86" y2="74" stroke="#1e110f" stroke-width="2.6" stroke-linecap="round"/>'
        # Exposed hydraulic neck
        f'<rect x="-24" y="18" width="48" height="20" rx="4" fill="{IRON}" stroke="#0a0c0e" stroke-width="3"/>'
        f'<path d="M-14,18 L-14,38 M0,18 L0,38 M14,18 L14,38" stroke="#0a0c0e" stroke-width="2.2"/>'
        # Chipped ceramic helmet with crimson welded patch plate
        f'<path d="M-54,18 L-54,-40 C-54,-82 -30,-100 0,-100 C30,-100 54,-82 54,-40 L54,18 L34,28 L-34,28 Z" '
        f'fill="{CERAMIC_DK}" stroke="#0a0c0e" stroke-width="4" stroke-linejoin="round"/>'
        f'<path d="M-52,-90 L8,-102 L14,-66 L-48,-54 Z" fill="{CRIMSON}" stroke="#0a0c0e" stroke-width="3" stroke-linejoin="round"/>'
        f'<circle cx="-40" cy="-64" r="2.6" fill="{IRON_HI}"/><circle cx="4" cy="-72" r="2.6" fill="{IRON_HI}"/>'
        # Angled jaw vents
        f'<rect x="-32" y="10" width="64" height="14" rx="3" fill="{IRON_SH}" stroke="#0a0c0e" stroke-width="2.4"/>'
        f'<path d="M-20,10 V24 M-8,10 V24 M4,10 V24 M16,10 V24" stroke="#0a0c0e" stroke-width="2"/>'
        # Recessed cracked CRT visor & crimson scanline optic
        f'<rect x="-42" y="-52" width="84" height="58" rx="10" fill="{IRON_SH}" stroke="#0a0c0e" stroke-width="3.2"/>'
        f'<rect x="-34" y="-44" width="68" height="42" rx="6" fill="{CRT_BG}" stroke="#0a0c0e" stroke-width="2"/>'
        f'<path d="M-24,-18 L24,-30" stroke="{OPTIC_CRIMSON}" stroke-width="11" stroke-linecap="round" opacity="0.45"/>'
        f'<path d="M-22,-18 L22,-29" stroke="{OPTIC_CRIMSON}" stroke-width="5" stroke-linecap="round"/>'
        f'<path d="M-16,-19 L16,-27" stroke="{AMBER}" stroke-width="2.2" stroke-linecap="round"/>'
        f'<circle cx="2" cy="-23.5" r="4.2" fill="{OPTIC_CRIMSON_CORE}"/>'
        # Visor glass crack line
        '<path d="M12,-42 L6,-22 L16,-6" fill="none" stroke="#9ea6b2" stroke-width="1.6" stroke-linecap="round" opacity="0.62"/>'
        # Armor rivets
        f'<circle cx="-78" cy="112" r="3.4" fill="{IRON_DK}"/><circle cx="78" cy="112" r="3.4" fill="{IRON_DK}"/>'
        f'<circle cx="-40" cy="40" r="3.0" fill="{IRON_DK}"/><circle cx="40" cy="40" r="3.0" fill="{IRON_DK}"/>'
    )
    return f'<g transform="translate({cx:.1f},{cy:.1f}) scale({scale:.4f})">{parts}</g>'


def _mod_icon_svg() -> str:
    return build_mod_icon_svg(deadlock_logo_defs("mi"), deadlock_logo(0, 0, ICON_SIZE, prefix="mi"))


def build_preview_svg() -> str:
    ground = "#101110"
    cleave_x = 872
    mark_group = deadlock_logo(64, 64, 84, prefix="pv_lg")
    meta_line = meta_line_svg(
        64,
        650,
        ("2 AI factions", "3 storytellers", "6 salvage robots"),
        text_color="#9EA4A6",
        sep_color="#3D4346",
        accent_index=-1,
        accent_color=OPTIC_TEAL,
        font_size=13.0,
    )

    # Telemetry strip coordinates (unboxed, full right stage width)
    tx0, tx1 = 520, 1220
    tmid = 870
    bar_x, bar_w = 608, 524
    bal_x, bal_w = 622, 488
    bal_mid = bal_x + bal_w // 2
    needle_x = 848

    # Subtle structural weld cross-marks along armor-plate seam hairlines (zero circles)
    seam_ticks = "".join(
        f'<path d="M{sx - 3},{sy} H{sx + 3} M{sx},{sy - 3} V{sy + 3}" '
        'stroke="#2A2E2C" stroke-width="1" opacity="0.75"/>'
        for sx, sy in (
            (496, 64),
            (496, 486),
            (496, 656),
            (64, 486),
            (1220, 486),
        )
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{PREVIEW_W}" height="{PREVIEW_H}" viewBox="0 0 {PREVIEW_W} {PREVIEW_H}">
  <defs>
    {deadlock_logo_defs("pv_lg")}
    <clipPath id="dl-left-front">
      <rect x="0" y="0" width="{cleave_x}" height="{PREVIEW_H}"/>
    </clipPath>
    <clipPath id="dl-right-front">
      <rect x="{cleave_x}" y="0" width="{PREVIEW_W - cleave_x}" height="{PREVIEW_H}"/>
    </clipPath>
    <radialGradient id="dl-wash-teal" cx="50%" cy="46%" r="54%">
      <stop offset="0%" stop-color="{TEAL}" stop-opacity="0.34"/>
      <stop offset="55%" stop-color="{TEAL}" stop-opacity="0.11"/>
      <stop offset="100%" stop-color="{TEAL}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="dl-wash-crim" cx="50%" cy="46%" r="54%">
      <stop offset="0%" stop-color="{CRIMSON}" stop-opacity="0.38"/>
      <stop offset="55%" stop-color="{CRIMSON}" stop-opacity="0.13"/>
      <stop offset="100%" stop-color="{CRIMSON}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="dl-core-teal" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{OPTIC_TEAL}" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="{OPTIC_TEAL}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="dl-core-crim" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{OPTIC_CRIMSON}" stop-opacity="0.18"/>
      <stop offset="100%" stop-color="{OPTIC_CRIMSON}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="dl-fracture-line" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#3C4240" stop-opacity="0"/>
      <stop offset="18%" stop-color="#5A615E" stop-opacity="0.78"/>
      <stop offset="48%" stop-color="{OPTIC_HOT}" stop-opacity="0.92"/>
      <stop offset="82%" stop-color="#5A615E" stop-opacity="0.74"/>
      <stop offset="100%" stop-color="#3C4240" stop-opacity="0"/>
    </linearGradient>
    <filter id="dl-arc-glow" x="-60%" y="-60%" width="220%" height="220%">
      <feGaussianBlur stdDeviation="4.5" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <pattern id="dl-caution-hatch" width="22" height="22" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width="9" height="22" fill="{CERAMIC}"/>
    </pattern>
  </defs>

  <!-- Full-bleed weathered charcoal ground -->
  <rect width="{PREVIEW_W}" height="{PREVIEW_H}" fill="{ground}"/>

  <!-- Split-front atmospheric washes cleaved cleanly at x=872 -->
  <g clip-path="url(#dl-left-front)">
    <ellipse cx="720" cy="274" rx="340" ry="310" fill="url(#dl-wash-teal)"/>
    <ellipse cx="688" cy="242" rx="185" ry="175" fill="url(#dl-core-teal)"/>
  </g>
  <g clip-path="url(#dl-right-front)">
    <ellipse cx="1024" cy="274" rx="340" ry="310" fill="url(#dl-wash-crim)"/>
    <ellipse cx="1056" cy="242" rx="185" ry="175" fill="url(#dl-core-crim)"/>
  </g>

  <!-- Faint diagonal caution hatching in upper-right corner -->
  <polygon points="1040,0 1280,0 1280,240" fill="url(#dl-caution-hatch)" opacity="0.05"/>

  <!-- Whisper-subtle riveted armor-plate seam hairlines -->
  <g stroke="#1C1F1E" stroke-width="1">
    <line x1="0" y1="486" x2="{PREVIEW_W}" y2="486" opacity="0.72"/>
    <line x1="496" y1="0" x2="496" y2="{PREVIEW_H}" opacity="0.65"/>
    <line x1="0" y1="184" x2="496" y2="184" opacity="0.45"/>
    <line x1="496" y1="64" x2="{PREVIEW_W}" y2="64" opacity="0.42"/>
  </g>
  {seam_ticks}

  <!-- Crisp vertical battlefront fracture line at x=872 (y=64..468) -->
  <line x1="{cleave_x}" y1="64" x2="{cleave_x}" y2="468" stroke="url(#dl-fracture-line)" stroke-width="1.6"/>
  <line x1="{cleave_x - 3}" y1="118" x2="{cleave_x - 3}" y2="412" stroke="{OPTIC_TEAL}" stroke-width="1" opacity="0.16"/>
  <line x1="{cleave_x + 3}" y1="118" x2="{cleave_x + 3}" y2="412" stroke="{OPTIC_CRIMSON}" stroke-width="1" opacity="0.16"/>

  <!-- Jagged amber-white plasma arc across the fracture (y=235..265) -->
  <g filter="url(#dl-arc-glow)" fill="none" stroke-linecap="square" stroke-linejoin="miter">
    <path d="M846,246 L860,238 L868,254 L876,236 L885,259 L898,248" stroke="{AMBER}" stroke-width="5.2" opacity="0.65"/>
    <path d="M848,246 L860,238 L868,254 L876,236 L885,259 L896,248" stroke="{OPTIC_HOT}" stroke-width="2.4"/>
    <path d="M858,263 L868,254 L879,264" stroke="{OPTIC_HOT}" stroke-width="1.4" opacity="0.82"/>
  </g>

  <!-- Oversized Custodian salvage confrontation busts -->
  {_bastion_bust(688, 252, scale=1.18)}
  {_breach_bust(1056, 252, scale=1.18)}

  <!-- Unboxed stenciled unit designations (y=432..468) -->
  <rect x="670" y="426" width="36" height="3" fill="{OPTIC_TEAL}"/>
  <text x="688" y="447" text-anchor="middle" font-family="{MONO}" font-size="14" font-weight="700" fill="{OPTIC_TEAL}" letter-spacing="0.14em">BASTION</text>
  <text x="688" y="467" text-anchor="middle" font-family="{SANS}" font-size="13.5" font-weight="400" fill="#9AA6A8">Preserve</text>

  <rect x="1038" y="426" width="36" height="3" fill="{OPTIC_CRIMSON}"/>
  <text x="1056" y="447" text-anchor="middle" font-family="{MONO}" font-size="14" font-weight="700" fill="{OPTIC_CRIMSON}" letter-spacing="0.14em">BREACH</text>
  <text x="1056" y="467" text-anchor="middle" font-family="{SANS}" font-size="13.5" font-weight="400" fill="#A89592">Teardown</text>

  <!-- Unboxed Industrial War-Front Telemetry Strip (x=520..1220, y=506..660) -->
  <rect x="{tx0}" y="506" width="{tmid - tx0}" height="2" fill="{OPTIC_TEAL}"/>
  <rect x="{tmid}" y="506" width="{tx1 - tmid}" height="2" fill="{OPTIC_CRIMSON}"/>

  <text x="{tx0}" y="534" font-family="{SANS}" font-size="15" font-weight="600" fill="{CERAMIC_HI}">War chests &amp; sector balance</text>
  <text x="{tx1}" y="534" text-anchor="end" font-family="{MONO}" font-size="13" font-weight="500" fill="{OCHRE}">Relay pod&#160;&#160;/&#160;&#160;Phase II</text>
  <line x1="{tx0}" y1="546" x2="{tx1}" y2="546" stroke="#222625" stroke-width="1"/>

  <!-- Bastion war-chest bar -->
  <text x="{tx0}" y="573" font-family="{SANS}" font-size="14" font-weight="600" fill="{OPTIC_TEAL}">Bastion</text>
  <rect x="{bar_x}" y="564" width="{bar_w}" height="10" rx="1" fill="#1B1F1E"/>
  <rect x="{bar_x}" y="564" width="388" height="10" rx="1" fill="{OPTIC_TEAL}"/>
  <text x="{tx1}" y="573" text-anchor="end" font-family="{MONO}" font-size="13.5" font-weight="600" fill="{CERAMIC}">740 pts</text>

  <!-- Breach war-chest bar -->
  <text x="{tx0}" y="605" font-family="{SANS}" font-size="14" font-weight="600" fill="{OPTIC_CRIMSON}">Breach</text>
  <rect x="{bar_x}" y="596" width="{bar_w}" height="10" rx="1" fill="#1B1F1E"/>
  <rect x="{bar_x}" y="596" width="362" height="10" rx="1" fill="{OPTIC_CRIMSON}"/>
  <text x="{tx1}" y="605" text-anchor="end" font-family="{MONO}" font-size="13.5" font-weight="600" fill="{CERAMIC}">690 pts</text>

  <!-- Tug-of-war Sector Balance meter -->
  <text x="{tx0}" y="642" font-family="{MONO}" font-size="13" font-weight="500" fill="#A89592">Breach -1.0</text>
  <rect x="{bal_x}" y="634" width="{bal_w}" height="8" rx="1" fill="#1B1F1E"/>
  <rect x="{bal_x}" y="634" width="{needle_x - bal_x}" height="8" rx="1" fill="{CRIMSON}"/>
  <rect x="{needle_x}" y="634" width="{bal_x + bal_w - needle_x}" height="8" rx="1" fill="{TEAL}"/>
  <line x1="{bal_mid}" y1="628" x2="{bal_mid}" y2="648" stroke="#6E7270" stroke-width="1.5"/>
  <polygon points="{needle_x},627 {needle_x + 8},638 {needle_x},649 {needle_x - 8},638" fill="{OPTIC_HOT}" stroke="{ground}" stroke-width="2" stroke-linejoin="miter"/>
  <text x="{tx1}" y="642" text-anchor="end" font-family="{MONO}" font-size="13" font-weight="500" fill="#9AA6A8">Bastion +1.0</text>

  <!-- Editorial title lockup (Left Field, x=64..464) -->
  {mark_group}
  <text x="62" y="366" font-family="{SANS}" font-size="96" font-weight="700" fill="#F1EFEA" letter-spacing="-0.04em">Deadlock</text>
  <rect x="64" y="390" width="28" height="4" fill="{OPTIC_TEAL}"/>
  <rect x="96" y="390" width="28" height="4" fill="{OPTIC_CRIMSON}"/>
  <text x="64" y="434" font-family="{SANS}" font-size="24" font-weight="400" fill="#C0C2BF">Two halves of an AI at war.</text>
  <text x="64" y="472" font-family="{SANS}" font-size="16" font-weight="400" fill="#8A8F92">Bastion preserves. Breach tears down.</text>
  <text x="64" y="496" font-family="{SANS}" font-size="16" font-weight="400" fill="#8A8F92">Your colony sits in the crossfire.</text>
  {meta_line}
</svg>"""


def build_thumbnail_svg() -> str:
    w = h = THUMB_SIZE
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    {deadlock_logo_defs("th")}
    <pattern id="d-th-grid" width="36" height="36" patternUnits="userSpaceOnUse">
      <path d="M 36 0 L 0 0 0 36" fill="none" stroke="#171D28" stroke-width="1"/>
    </pattern>
    <radialGradient id="d-th-teal" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{OPTIC_TEAL}" stop-opacity="0.30"/>
      <stop offset="100%" stop-color="{OPTIC_TEAL}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="d-th-crim" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{OPTIC_CRIMSON}" stop-opacity="0.32"/>
      <stop offset="100%" stop-color="{OPTIC_CRIMSON}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="d-th-tl" cx="20%" cy="18%" r="68%">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="0.96"/>
      <stop offset="52%" stop-color="{DARK_BG}" stop-opacity="0.86"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <rect width="{w}" height="{h}" fill="{DARK_BG}"/>
  <rect width="{w}" height="{h}" fill="url(#d-th-grid)"/>
  <ellipse cx="195" cy="405" rx="180" ry="150" fill="url(#d-th-teal)"/>
  <ellipse cx="380" cy="390" rx="180" ry="150" fill="url(#d-th-crim)"/>

  <!-- Bottom-right tactical visor cards -->
  <rect x="200" y="294" width="132" height="96" rx="10" fill="#131922" fill-opacity="0.92" stroke="{OPTIC_TEAL}" stroke-width="2"/>
  <circle cx="266" cy="336" r="22" fill="none" stroke="{OPTIC_TEAL}" stroke-width="3.6"/>
  <circle cx="266" cy="336" r="8" fill="{OPTIC_TEAL_CORE}"/>
  <text x="266" y="376" text-anchor="middle" font-family="{MONO}" font-size="10" font-weight="600" fill="{OPTIC_TEAL}" letter-spacing="0.06em">BASTION</text>

  <rect x="350" y="294" width="132" height="96" rx="10" fill="#191315" fill-opacity="0.92" stroke="{OPTIC_CRIMSON}" stroke-width="2"/>
  <path d="M388,342 L444,328" stroke="{OPTIC_CRIMSON}" stroke-width="8" stroke-linecap="round"/>
  <path d="M394,340.5 L438,329.5" stroke="{AMBER}" stroke-width="2.6" stroke-linecap="round"/>
  <text x="416" y="376" text-anchor="middle" font-family="{MONO}" font-size="10" font-weight="600" fill="{OPTIC_CRIMSON}" letter-spacing="0.06em">BREACH</text>

  <!-- Sector control bar -->
  <rect x="200" y="408" width="282" height="66" rx="10" fill="#121720" fill-opacity="0.94" stroke="#2D3748" stroke-width="1.5"/>
  <text x="218" y="431" font-family="{MONO}" font-size="9.5" font-weight="600" fill="{DARK_SUB}" letter-spacing="0.06em">SECTOR CONTROL</text>
  <text x="464" y="431" text-anchor="end" font-family="{MONO}" font-size="9.5" font-weight="600" fill="{OCHRE}">PHASE II</text>
  <rect x="218" y="446" width="128" height="12" rx="4" fill="{OPTIC_TEAL}"/>
  <rect x="346" y="446" width="118" height="12" rx="4" fill="{OPTIC_CRIMSON}"/>
  <polygon points="346,443 355,452 346,461 337,452" fill="{OPTIC_HOT}" stroke="{DARK_BG}" stroke-width="2" stroke-linejoin="miter"/>

  <rect width="{w}" height="{h}" fill="url(#d-th-tl)"/>
  {deadlock_logo(28, 28, 104, prefix="th")}
  <text x="36" y="200" font-family="{SANS}" font-size="66" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">Deadlock</text>
  <rect x="40" y="220" width="24" height="5" rx="2.5" fill="{OPTIC_TEAL}"/>
  <rect x="68" y="220" width="24" height="5" rx="2.5" fill="{OPTIC_CRIMSON}"/>
  <text x="40" y="254" font-family="{MONO}" font-size="15" font-weight="600" fill="{DARK_SUB}" letter-spacing="0.06em">CUSTODIAN WAR</text>
  <rect x="1" y="1" width="510" height="510" fill="none" stroke="#26303E" stroke-width="2"/>
</svg>"""


def build_section_header_svg(spec: DeadlockSectionSpec) -> str:
    p = f"dh_{spec.key.lower()}"
    mark_group = deadlock_logo(2196, 94, 196, jam=spec.jam, prefix=f"{p}_lg")

    # Right-side telemetry graphic representing opposing Bastion / Breach fronts
    track_x, track_y, track_w = 1360, 178, 660
    mid_x = track_x + track_w * 0.5
    pip_x = mid_x + spec.balance * (track_w * 0.36)
    bars: list[str] = []
    for i in range(6):
        by = 98 + i * 32
        lw = 120 + round(108 * (0.5 + 0.5 * math.sin(spec.phase + i * 0.8)))
        rw = 120 + round(108 * (0.5 + 0.5 * math.cos(spec.phase + i * 0.9)))
        bars.append(
            f'<rect x="{mid_x - 28 - lw:.1f}" y="{by}" width="{lw}" height="10" rx="4" fill="{TEAL}" opacity="{0.30 + 0.08 * (i % 3):.2f}"/>'
            f'<rect x="{mid_x + 28:.1f}" y="{by}" width="{rw}" height="10" rx="4" fill="{CRIMSON}" opacity="{0.30 + 0.08 * ((i + 1) % 3):.2f}"/>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{BANNER_W}" height="{BANNER_H}" viewBox="0 0 {BANNER_W} {BANNER_H}">
  <defs>
    {banner_clip_def()}
    {deadlock_logo_defs(f"{p}_lg")}
    <linearGradient id="{p}_fade" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="72%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="{p}_teal" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{OPTIC_TEAL}" stop-opacity="0.26"/>
      <stop offset="100%" stop-color="{OPTIC_TEAL}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="{p}_crim" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{OPTIC_CRIMSON}" stop-opacity="0.26"/>
      <stop offset="100%" stop-color="{OPTIC_CRIMSON}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="{p}_halo" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="0.96"/>
      <stop offset="70%" stop-color="{DARK_BG}" stop-opacity="0.88"/>
      <stop offset="100%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <g clip-path="url(#banner-clip)">
    <rect width="{BANNER_W}" height="{BANNER_H}" fill="{DARK_BG}"/>
    <ellipse cx="1510" cy="192" rx="310" ry="200" fill="url(#{p}_teal)"/>
    <ellipse cx="1870" cy="192" rx="310" ry="200" fill="url(#{p}_crim)"/>
    {"".join(bars)}
    <line x1="{mid_x:.1f}" y1="68" x2="{mid_x:.1f}" y2="316" stroke="#2D3748" stroke-width="2" stroke-dasharray="8 8"/>
    <rect x="{track_x}" y="{track_y}" width="{track_w}" height="28" rx="8" fill="#121720" fill-opacity="0.92" stroke="#2A3342" stroke-width="1.6"/>
    <rect x="{track_x + 12}" y="{track_y + 9}" width="{max(20.0, pip_x - track_x - 12):.1f}" height="10" rx="5" fill="{OPTIC_TEAL}"/>
    <rect x="{pip_x:.1f}" y="{track_y + 9}" width="{max(20.0, track_x + track_w - 12 - pip_x):.1f}" height="10" rx="5" fill="{OPTIC_CRIMSON}"/>
    <polygon points="{pip_x:.1f},{track_y + 1} {pip_x + 12:.1f},{track_y + 14} {pip_x:.1f},{track_y + 27} {pip_x - 12:.1f},{track_y + 14}" fill="{OPTIC_HOT}" stroke="{DARK_BG}" stroke-width="3" stroke-linejoin="miter"/>
    <rect x="0" y="0" width="1380" height="{BANNER_H}" fill="url(#{p}_fade)"/>
    <rect x="108" y="136" width="8" height="51" rx="4" fill="{OPTIC_TEAL}"/>
    <rect x="108" y="191" width="8" height="51" rx="4" fill="{OPTIC_CRIMSON}"/>
    <text x="148" y="232" font-family="{SANS}" font-size="119" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">{esc(spec.title)}</text>
    <circle cx="2294" cy="192" r="130" fill="url(#{p}_halo)"/>
    {mark_group}
  </g>
  {banner_border_rect()}
</svg>"""


def build_card_svg() -> str:
    mark_group = deadlock_logo(163, 56, 272, prefix="cd_lg")
    bars = "".join(
        f'<rect x="{1930 - (140 + (i % 3) * 58)}" y="{96 + i * 38}" width="{140 + (i % 3) * 58}" height="16" rx="6" fill="{TEAL}" opacity="{0.42 + 0.14 * (i % 2):.2f}"/>'
        f'<rect x="1970" y="{96 + i * 38}" width="{150 + ((i + 1) % 3) * 62}" height="16" rx="6" fill="{CRIMSON}" opacity="{0.42 + 0.14 * ((i + 1) % 2):.2f}"/>'
        for i in range(6)
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{BANNER_W}" height="{BANNER_H}" viewBox="0 0 {BANNER_W} {BANNER_H}">
  <defs>
    {banner_clip_def("cd-clip")}
    {deadlock_logo_defs("cd_lg")}
    <linearGradient id="cd-fade" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{DARK_BG}" stop-opacity="1"/>
      <stop offset="48%" stop-color="{DARK_BG}" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="cd-teal" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{OPTIC_TEAL}" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="{OPTIC_TEAL}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="cd-crim" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{OPTIC_CRIMSON}" stop-opacity="0.30"/>
      <stop offset="100%" stop-color="{OPTIC_CRIMSON}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <g clip-path="url(#cd-clip)">
    <rect width="{BANNER_W}" height="{BANNER_H}" fill="{DARK_BG}"/>
    <ellipse cx="1820" cy="192" rx="330" ry="210" fill="url(#cd-teal)"/>
    <ellipse cx="2160" cy="192" rx="330" ry="210" fill="url(#cd-crim)"/>
    {bars}
    <line x1="1950" y1="68" x2="1950" y2="316" stroke="#2D3748" stroke-width="2.5" stroke-dasharray="8 8"/>
    <polygon points="1950,174 1966,192 1950,210 1934,192" fill="{OPTIC_HOT}" stroke="{DARK_BG}" stroke-width="4" stroke-linejoin="miter"/>
    <rect x="1408" y="0" width="520" height="{BANNER_H}" fill="url(#cd-fade)"/>
    {mark_group}
    <text x="580" y="188" font-family="{SANS}" font-size="105" font-weight="600" fill="{DARK_INK}" letter-spacing="-0.035em">Deadlock</text>
    <text x="584" y="276" font-family="{SANS}" font-size="59" font-weight="400" fill="{DARK_SUB}" letter-spacing="0.01em">Two halves of an AI at war</text>
  </g>
  {banner_border_rect(BANNER_BORDER)}
</svg>"""


def asset_specs() -> tuple[AssetSpec, ...]:
    return (
        AssetSpec(
            DEADLOCK_DIR / "Preview.png",
            PREVIEW_W,
            PREVIEW_H,
            require_rgba=True,
            max_bytes=PREVIEW_MAX_BYTES,
        ),
        AssetSpec(DEADLOCK_DIR / "Thumbnail.png", THUMB_SIZE, THUMB_SIZE),
        AssetSpec(
            DEADLOCK_DIR / "ModIcon.png",
            ICON_SIZE,
            ICON_SIZE,
            require_rgba=True,
            rounded_corners=True,
        ),
        *(
            AssetSpec(
                DEADLOCK_DIR / f"SectionHeader{spec.key}.png",
                BANNER_W,
                BANNER_H,
                require_rgba=True,
                rounded_corners=True,
            )
            for spec in SECTIONS
        ),
        AssetSpec(
            SHARED_DIR / "CardDeadlock.png",
            BANNER_W,
            BANNER_H,
            require_rgba=True,
            rounded_corners=True,
        ),
    )


def generate_all() -> None:
    with tempfile.TemporaryDirectory(prefix="deadlock_svg_") as tmp:
        tmp_dir = Path(tmp)
        render_svg(
            _mod_icon_svg(),
            DEADLOCK_DIR / "ModIcon.png",
            ICON_SIZE,
            ICON_SIZE,
            tmp_dir,
        )
        preview_out = DEADLOCK_DIR / "Preview.png"
        render_svg(
            build_preview_svg(),
            preview_out,
            PREVIEW_W,
            PREVIEW_H,
            tmp_dir,
        )
        ensure_rgba_png(preview_out)
        render_svg(
            build_thumbnail_svg(),
            DEADLOCK_DIR / "Thumbnail.png",
            THUMB_SIZE,
            THUMB_SIZE,
            tmp_dir,
        )
        for spec in SECTIONS:
            render_svg(
                build_section_header_svg(spec),
                DEADLOCK_DIR / f"SectionHeader{spec.key}.png",
                BANNER_W,
                BANNER_H,
                tmp_dir,
            )
        render_svg(
            build_card_svg(),
            SHARED_DIR / "CardDeadlock.png",
            BANNER_W,
            BANNER_H,
            tmp_dir,
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate and verify Direction A Steam Workshop assets for Deadlock."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify all 13 generated Deadlock assets without re-rendering.",
    )
    args = parser.parse_args()

    if not args.check:
        generate_all()
    return 0 if check_assets(asset_specs(), "Deadlock") else 1


if __name__ == "__main__":
    raise SystemExit(main())
