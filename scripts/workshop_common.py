"""Shared SVG primitives, rendering helpers, and PNG verification for Workshop assets.

Uses Python 3 stdlib and /usr/bin/rsvg-convert only (no Pillow).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
import html
import math
from pathlib import Path
import subprocess
import struct
import zlib

REPO_ROOT = Path(__file__).resolve().parent.parent
SHARED_DIR = REPO_ROOT / "shared"
RSVG_CONVERT = "/usr/bin/rsvg-convert"

SANS = "Adwaita Sans"
MONO = "JetBrainsMono Nerd Font"

DARK_BG = "#111317"
DARK_PANEL = "#0D1014"
DARK_INK = "#F3F4F5"
DARK_SUB = "#9DA4B2"
DARK_MUTED = "#8893A6"

BANNER_W = 2560
BANNER_H = 384
BANNER_RADIUS = 44
BANNER_BORDER = "#283140"

PREVIEW_W = 1280
PREVIEW_H = 720
PREVIEW_MAX_BYTES = 1_048_576

THUMB_SIZE = 512
ICON_SIZE = 256
ICON_RADIUS = 40


@dataclass(frozen=True)
class PngInfo:
    width: int
    height: int
    bit_depth: int
    color_type: int
    byte_size: int
    pixels: dict[tuple[int, int], tuple[int, ...]]


@dataclass(frozen=True)
class AssetSpec:
    path: Path
    width: int
    height: int
    require_rgba: bool = False
    rounded_corners: bool = False
    max_bytes: int | None = None


def esc(text: str) -> str:
    return html.escape(text, quote=True)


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


def check_assets(specs: Sequence[AssetSpec], label: str) -> bool:
    import sys

    errors: list[str] = []
    for spec in specs:
        rel = spec.path.relative_to(REPO_ROOT)
        if not spec.path.exists():
            errors.append(f"MISSING {rel}")
            continue
        center = (spec.width // 2, spec.height // 2)
        corners = (
            (0, 0),
            (spec.width - 1, 0),
            (0, spec.height - 1),
            (spec.width - 1, spec.height - 1),
        )
        coords = (*corners, center) if spec.rounded_corners else ()
        info = read_png_info(spec.path, sample_coords=coords)
        file_errs: list[str] = []
        if (info.width, info.height) != (spec.width, spec.height):
            file_errs.append(f"dims {info.width}x{info.height} != {spec.width}x{spec.height}")
        if spec.require_rgba and info.color_type != 6:
            file_errs.append(f"color_type {info.color_type} != 6 (RGBA)")
        if spec.max_bytes is not None and info.byte_size >= spec.max_bytes:
            file_errs.append(f"size {info.byte_size:,} >= {spec.max_bytes:,}")
        alpha_note = ""
        if spec.rounded_corners and info.color_type == 6:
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

    if errors:
        print("\nFAILED CHECKS:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return False
    print(f"\nAll {len(specs)} {label} assets verified.")
    return True


def banner_clip_def(clip_id: str = "banner-clip") -> str:
    return (
        f'<clipPath id="{clip_id}">'
        f'<rect x="0" y="0" width="{BANNER_W}" height="{BANNER_H}" '
        f'rx="{BANNER_RADIUS}" ry="{BANNER_RADIUS}"/>'
        f"</clipPath>"
    )


def banner_border_rect(stroke: str = BANNER_BORDER, sw: float = 2.0) -> str:
    r = BANNER_RADIUS - sw / 2.0
    return (
        f'<rect x="{sw / 2.0:.1f}" y="{sw / 2.0:.1f}" '
        f'width="{BANNER_W - sw:.1f}" height="{BANNER_H - sw:.1f}" '
        f'rx="{r:.1f}" ry="{r:.1f}" fill="none" stroke="{stroke}" stroke-width="{sw}"/>'
    )


def build_mod_icon_svg(
    logo_defs: str, logo_group: str, clip_id: str = "icon-clip"
) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{ICON_SIZE}" height="{ICON_SIZE}" viewBox="0 0 {ICON_SIZE} {ICON_SIZE}">\n'
        f"  <defs>\n"
        f'    <clipPath id="{clip_id}"><rect x="0" y="0" width="{ICON_SIZE}" height="{ICON_SIZE}" rx="{ICON_RADIUS}" ry="{ICON_RADIUS}"/></clipPath>\n'
        f"    {logo_defs}\n"
        f"  </defs>\n"
        f'  <g clip-path="url(#{clip_id})">\n'
        f'    <rect x="0" y="0" width="{ICON_SIZE}" height="{ICON_SIZE}" fill="{DARK_BG}"/>\n'
        f"    {logo_group}\n"
        f"  </g>\n"
        f'  <rect x="1.5" y="1.5" width="{ICON_SIZE - 3}" height="{ICON_SIZE - 3}" rx="{ICON_RADIUS - 1.5}" ry="{ICON_RADIUS - 1.5}" fill="none" stroke="{BANNER_BORDER}" stroke-width="3"/>\n'
        "</svg>"
    )


def pill_width(label: str, font_size: float = 11.0, pad: float = 26.0) -> int:
    return max(76, int(math.ceil(len(label) * (font_size * 0.68) + pad)))


def pill_svg(
    x: float,
    y: float,
    label: str,
    *,
    fill: str = "#161B23",
    stroke: str = "#2A3342",
    text_color: str = "#D4DCE8",
    h: int = 30,
    font_size: float = 11.0,
    letter_spacing: str = "0.04em",
    rx: int = 6,
    pad: float = 26.0,
) -> tuple[str, int]:
    w = pill_width(label, font_size=font_size, pad=pad)
    svg = (
        f'<g transform="translate({x:.1f},{y:.1f})">'
        f'<rect x="0" y="0" width="{w}" height="{h}" rx="{rx}" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="1"/>'
        f'<text x="{w / 2:.1f}" y="{h / 2 + font_size * 0.35:.1f}" '
        f'text-anchor="middle" font-family="{MONO}" font-size="{font_size}" '
        f'font-weight="600" fill="{text_color}" letter-spacing="{letter_spacing}">'
        f"{esc(label)}</text></g>"
    )
    return svg, w


def pill_row_svg(
    x: float,
    y: float,
    specs: Sequence[tuple[str, str, str, str]],
    *,
    gap: float = 10.0,
    h: int = 30,
    font_size: float = 11.0,
    pad: float = 26.0,
) -> str:
    cx = x
    parts: list[str] = []
    for label, fill, stroke, text_color in specs:
        s, w = pill_svg(
            cx,
            y,
            label,
            fill=fill,
            stroke=stroke,
            text_color=text_color,
            h=h,
            font_size=font_size,
            pad=pad,
        )
        parts.append(s)
        cx += w + gap
    return "".join(parts)


def corner_path(
    x: float, y: float, w: float, h: float, style: str, c: float = 10.0
) -> str:
    x2, y2 = x + w, y + h
    if style == "chamfered":
        return (
            f"M{x + c:.1f},{y:.1f} H{x2 - c:.1f} L{x2:.1f},{y + c:.1f} "
            f"V{y2 - c:.1f} L{x2 - c:.1f},{y2:.1f} H{x + c:.1f} "
            f"L{x:.1f},{y2 - c:.1f} V{y + c:.1f} Z"
        )
    if style == "notched":
        n = c * 0.85
        return (
            f"M{x + n:.1f},{y:.1f} H{x2 - n:.1f} V{y + n:.1f} H{x2:.1f} "
            f"V{y2 - n:.1f} H{x2 - n:.1f} V{y2:.1f} H{x + n:.1f} "
            f"V{y2 - n:.1f} H{x:.1f} V{y + n:.1f} H{x + n:.1f} Z"
        )
    if style == "rounded":
        r = c
        return (
            f"M{x + r:.1f},{y:.1f} H{x2 - r:.1f} A{r:.1f},{r:.1f} 0 0 1 {x2:.1f},{y + r:.1f} "
            f"V{y2 - r:.1f} A{r:.1f},{r:.1f} 0 0 1 {x2 - r:.1f},{y2:.1f} "
            f"H{x + r:.1f} A{r:.1f},{r:.1f} 0 0 1 {x:.1f},{y2 - r:.1f} "
            f"V{y + r:.1f} A{r:.1f},{r:.1f} 0 0 1 {x + r:.1f},{y:.1f} Z"
        )
    return f"M{x:.1f},{y:.1f} H{x2:.1f} V{y2:.1f} H{x:.1f} Z"


def styled_box_svg(
    x: float,
    y: float,
    w: float,
    h: float,
    style: str,
    fill: str,
    stroke: str,
    *,
    sw: float = 1.5,
    c: float = 10.0,
    fill_opacity: float = 1.0,
    accent: str | None = None,
) -> str:
    ac = accent or stroke
    if style == "insetDouble":
        inset = max(4.0, c * 0.45)
        return (
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'fill="{fill}" fill-opacity="{fill_opacity:.2f}" stroke="{stroke}" stroke-width="{sw}"/>'
            f'<rect x="{x + inset:.1f}" y="{y + inset:.1f}" width="{w - inset * 2:.1f}" '
            f'height="{h - inset * 2:.1f}" fill="none" stroke="{ac}" stroke-width="1" opacity="0.72"/>'
        )
    if style == "ornate":
        arm = max(8.0, c * 1.1)
        inset = 3.0
        x2, y2 = x + w, y + h
        flourish = (
            f"M{x - inset:.1f},{y + arm:.1f} V{y - inset:.1f} H{x + arm:.1f} "
            f"M{x2 - arm:.1f},{y - inset:.1f} H{x2 + inset:.1f} V{y + arm:.1f} "
            f"M{x2 + inset:.1f},{y2 - arm:.1f} V{y2 + inset:.1f} H{x2 - arm:.1f} "
            f"M{x + arm:.1f},{y2 + inset:.1f} H{x - inset:.1f} V{y2 - arm:.1f}"
        )
        return (
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'fill="{fill}" fill-opacity="{fill_opacity:.2f}" stroke="{stroke}" stroke-width="{sw}"/>'
            f'<path d="{flourish}" fill="none" stroke="{ac}" stroke-width="{max(1.4, sw * 1.1):.2f}"/>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.2" fill="{ac}"/>'
            f'<circle cx="{x2:.1f}" cy="{y:.1f}" r="2.2" fill="{ac}"/>'
            f'<circle cx="{x2:.1f}" cy="{y2:.1f}" r="2.2" fill="{ac}"/>'
            f'<circle cx="{x:.1f}" cy="{y2:.1f}" r="2.2" fill="{ac}"/>'
        )
    d = corner_path(x, y, w, h, style, c=c)
    return (
        f'<path d="{d}" fill="{fill}" fill-opacity="{fill_opacity:.2f}" '
        f'stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round"/>'
    )


_MS_CASES: dict[int, list[tuple[int, int]]] = {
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
        grid.append([fn(u0 + (u1 - u0) * (c / cols), v) for c in range(cols + 1)])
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
            pairs = _MS_CASES[idx]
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


def topo_contour_layers(
    grid: list[list[float]],
    x0: float,
    y0: float,
    w: float,
    h: float,
    levels: Sequence[float],
    minor_color: str,
    index_color: str,
    *,
    minor_w: float = 1.0,
    index_w: float = 1.5,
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
        d = " ".join(
            f"M{line[0][0]:.1f},{line[0][1]:.1f} L"
            + " L".join(f"{px:.1f},{py:.1f}" for px, py in line[1:])
            for line in polys
        )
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


def iso_pt(
    cx: float,
    cy: float,
    u: float,
    v: float,
    z: float = 0.0,
    *,
    tile_w: float = 42.0,
    tile_h: float = 21.0,
) -> tuple[float, float]:
    return (
        cx + (u - v) * (tile_w * 0.5),
        cy + (u + v) * (tile_h * 0.5) - z,
    )


def iso_poly(points: Sequence[tuple[float, float]]) -> str:
    return " ".join(f"{px:.1f},{py:.1f}" for px, py in points)
