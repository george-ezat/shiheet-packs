#!/usr/bin/env python3
"""Generates refined 600x900 (2:3) Alexandrian hardcover covers using Shiheet's Coptic cross SVG."""
from __future__ import annotations

import argparse
import ctypes
import io
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

import cairo
import gi

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Pango, PangoCairo

ROOT = Path(__file__).resolve().parents[1]
PACKS_DIR = ROOT / "packs"
SHIHEET_DIR = ROOT.parent / "shiheet"
CROSS_SVG_PATH = (
    SHIHEET_DIR / "data/icons/hicolor/scalable/actions/gc-cross-symbolic.svg"
)
TARGET_W = 600
TARGET_H = 900

# (top_rgb, bottom_rgb, gold_rgb, gold_hex, glow_rgb, ribbon_label_ar)
PALETTES: dict[str, tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float], str, tuple[float, float, float], str]] = {
    "commentaries": (
        (0.27, 0.08, 0.11),
        (0.10, 0.03, 0.05),
        (0.87, 0.74, 0.42),
        "#DFBD6B",
        (0.56, 0.18, 0.22),
        "تفسير الكتاب المقدس",
    ),
    "desert-fathers": (
        (0.25, 0.18, 0.11),
        (0.10, 0.07, 0.04),
        (0.87, 0.74, 0.43),
        "#DFBD6E",
        (0.46, 0.33, 0.18),
        "آباء البرية والنسكيات",
    ),
    "alexandrian-fathers": (
        (0.09, 0.17, 0.28),
        (0.04, 0.07, 0.13),
        (0.87, 0.74, 0.42),
        "#DFBD6B",
        (0.18, 0.34, 0.50),
        "مدرسة الإسكندرية",
    ),
    "patristic-homilies": (
        (0.12, 0.22, 0.17),
        (0.05, 0.09, 0.07),
        (0.87, 0.74, 0.42),
        "#DFBD6B",
        (0.22, 0.38, 0.30),
        "عظات وتأملات الآباء",
    ),
    "library": (
        (0.22, 0.16, 0.12),
        (0.09, 0.07, 0.05),
        (0.87, 0.74, 0.42),
        "#DFBD6B",
        (0.38, 0.28, 0.20),
        "المكتبة الآبائية",
    ),
}


def _register_shiheet_fonts() -> None:
    fonts_dir = SHIHEET_DIR / "data/fonts"
    if not fonts_dir.is_dir():
        return
    try:
        fc = ctypes.CDLL("libfontconfig.so.1")
        fc.FcConfigAppFontAddDir.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        fc.FcConfigAppFontAddDir.restype = ctypes.c_int
        fc.FcConfigAppFontAddDir(None, str(fonts_dir).encode("utf-8"))
    except OSError:
        pass


def _render_shiheet_cross_surface(gold_hex: str, size_px: int) -> cairo.ImageSurface | None:
    """Renders Shiheet's exact gc-cross-symbolic.svg recolored to burnished gold."""
    if not CROSS_SVG_PATH.is_file():
        return None
    raw = CROSS_SVG_PATH.read_text(encoding="utf-8")
    colored = raw.replace("currentColor", gold_hex)
    colored = re.sub(r'(?<![\w-])width="[^"]*"', f'width="{size_px}"', colored, count=1)
    colored = re.sub(r'(?<![\w-])height="[^"]*"', f'height="{size_px}"', colored, count=1)

    try:
        tex = Gdk.Texture.new_from_bytes(GLib.Bytes.new(colored.encode("utf-8")))
        png_bytes = tex.save_to_png_bytes().get_data()
        if png_bytes:
            return cairo.ImageSurface.create_from_png(io.BytesIO(png_bytes))
    except Exception:
        pass
    return None


def _draw_subtle_lattice(
    ctx: cairo.Context, fx: float, fy: float, fw: float, fh: float, gold: tuple[float, float, float]
) -> None:
    """Draws a faint Coptic diamond-lattice emboss inside the cover frame."""
    ctx.save()
    ctx.rectangle(fx + 10, fy + 10, fw - 20, fh - 20)
    ctx.clip()
    ctx.set_source_rgba(*gold, 0.045)
    ctx.set_line_width(1.0)
    step = 44
    diag_span = int(fw + fh)
    for d in range(-diag_span, diag_span, step):
        ctx.new_path()
        ctx.move_to(fx + d, fy)
        ctx.line_to(fx + d + fh, fy + fh)
        ctx.stroke()

        ctx.new_path()
        ctx.move_to(fx + d + fh, fy)
        ctx.line_to(fx + d, fy + fh)
        ctx.stroke()
    ctx.restore()


def _draw_corner_flourishes(
    ctx: cairo.Context, fx: float, fy: float, fw: float, fh: float, gold: tuple[float, float, float]
) -> None:
    """Draws illuminated manuscript L-brackets and corner jewels at all 4 corners."""
    arm = 22
    inset = 15
    corners = (
        (fx + inset, fy + inset, 1, 1),
        (fx + fw - inset, fy + inset, -1, 1),
        (fx + inset, fy + fh - inset, 1, -1),
        (fx + fw - inset, fy + fh - inset, -1, -1),
    )
    ctx.save()
    ctx.set_source_rgba(*gold, 0.72)
    ctx.set_line_width(1.6)
    for x, y, dx, dy in corners:
        ctx.new_path()
        ctx.move_to(x + dx * arm, y)
        ctx.line_to(x, y)
        ctx.line_to(x, y + dy * arm)
        ctx.stroke()

        ctx.new_path()
        ctx.arc(x + dx * 6, y + dy * 6, 2.3, 0, math.tau)
        ctx.fill()
    ctx.restore()


def _draw_cross_medallion(
    ctx: cairo.Context,
    cx: float,
    cy: float,
    gold: tuple[float, float, float],
    gold_hex: str,
) -> None:
    """Draws a double-ring Coptic medallion housing Shiheet's official cross icon."""
    ctx.save()
    # Soft warm inner medallion glow
    glow = cairo.RadialGradient(cx, cy, 8, cx, cy, 68)
    glow.add_color_stop_rgba(0.0, *gold, 0.22)
    glow.add_color_stop_rgba(1.0, *gold, 0.0)
    ctx.new_path()
    ctx.set_source(glow)
    ctx.arc(cx, cy, 68, 0, math.tau)
    ctx.fill()

    # Outer & inner crisp gold rings (always start with new_path to avoid stray lines)
    ctx.new_path()
    ctx.set_source_rgba(*gold, 0.52)
    ctx.set_line_width(1.4)
    ctx.arc(cx, cy, 56, 0, math.tau)
    ctx.stroke()

    ctx.new_path()
    ctx.set_source_rgba(*gold, 0.24)
    ctx.set_line_width(1.0)
    ctx.arc(cx, cy, 48, 0, math.tau)
    ctx.stroke()

    # 4 cardinal micro-diamonds on outer ring
    ctx.set_source_rgba(*gold, 0.85)
    for angle in (0.0, math.pi / 2, math.pi, 3 * math.pi / 2):
        px = cx + math.cos(angle) * 56
        py = cy + math.sin(angle) * 56
        ctx.new_path()
        ctx.arc(px, py, 2.6, 0, math.tau)
        ctx.fill()

    # Official Shiheet gc-cross-symbolic.svg rendered crisply at 2x
    cross_size = 76
    cross_surf = _render_shiheet_cross_surface(gold_hex, cross_size * 2)
    if cross_surf is not None:
        ctx.save()
        ctx.translate(cx - cross_size / 2.0, cy - cross_size / 2.0)
        ctx.scale(0.5, 0.5)
        ctx.set_source_surface(cross_surf, 0, 0)
        ctx.get_source().set_filter(cairo.FILTER_BEST)
        ctx.paint()
        ctx.restore()
    ctx.restore()


def _draw_ornamental_rule(
    ctx: cairo.Context, cx: float, y: float, half_w: float, gold: tuple[float, float, float]
) -> None:
    ctx.save()
    grad_l = cairo.LinearGradient(cx - half_w, y, cx - 14, y)
    grad_l.add_color_stop_rgba(0.0, *gold, 0.05)
    grad_l.add_color_stop_rgba(1.0, *gold, 0.72)
    ctx.new_path()
    ctx.set_source(grad_l)
    ctx.set_line_width(1.3)
    ctx.move_to(cx - half_w, y)
    ctx.line_to(cx - 14, y)
    ctx.stroke()

    grad_r = cairo.LinearGradient(cx + 14, y, cx + half_w, y)
    grad_r.add_color_stop_rgba(0.0, *gold, 0.72)
    grad_r.add_color_stop_rgba(1.0, *gold, 0.05)
    ctx.new_path()
    ctx.set_source(grad_r)
    ctx.set_line_width(1.3)
    ctx.move_to(cx + 14, y)
    ctx.line_to(cx + half_w, y)
    ctx.stroke()

    # Center diamond
    ctx.new_path()
    ctx.set_source_rgba(*gold, 0.92)
    ctx.move_to(cx, y - 5)
    ctx.line_to(cx + 6, y)
    ctx.line_to(cx, y + 5)
    ctx.line_to(cx - 6, y)
    ctx.close_path()
    ctx.fill()
    ctx.restore()


def _draw_pill_badge(
    ctx: cairo.Context,
    cx: float,
    y: float,
    text: str,
    gold: tuple[float, float, float],
    font_desc: str = "Noto Sans Arabic Semi-Bold 14",
) -> float:
    layout = PangoCairo.create_layout(ctx)
    layout.set_alignment(Pango.Alignment.CENTER)
    layout.set_auto_dir(True)
    layout.set_font_description(Pango.FontDescription.from_string(font_desc))
    layout.set_text(text, -1)
    _ink, log = layout.get_pixel_extents()

    pad_x = 24
    pad_y = 8
    pw = log.width + pad_x * 2
    ph = log.height + pad_y * 2
    x0 = cx - pw / 2.0
    r = ph / 2.0

    ctx.save()
    ctx.new_path()
    ctx.arc(x0 + r, y + r, r, math.pi / 2, 3 * math.pi / 2)
    ctx.arc(x0 + pw - r, y + r, r, -math.pi / 2, math.pi / 2)
    ctx.close_path()
    ctx.set_source_rgba(*gold, 0.13)
    ctx.fill_preserve()
    ctx.set_source_rgba(*gold, 0.55)
    ctx.set_line_width(1.1)
    ctx.stroke()

    ctx.new_path()
    ctx.set_source_rgba(*gold, 0.96)
    ctx.move_to(cx - log.width / 2.0, y + pad_y)
    PangoCairo.show_layout(ctx, layout)
    ctx.restore()
    return float(ph)


def _draw_centered_text(
    ctx: cairo.Context,
    text: str,
    *,
    cx: float,
    y: float,
    max_width: float,
    font_desc: str,
    rgba: tuple[float, float, float, float],
    line_spacing: float = 1.25,
    shadow: bool = False,
    markup: bool = False,
) -> float:
    layout = PangoCairo.create_layout(ctx)
    layout.set_width(int(max_width * Pango.SCALE))
    layout.set_wrap(Pango.WrapMode.WORD_CHAR)
    layout.set_alignment(Pango.Alignment.CENTER)
    layout.set_auto_dir(True)
    layout.set_line_spacing(line_spacing)
    layout.set_font_description(Pango.FontDescription.from_string(font_desc))
    if markup:
        layout.set_markup(text, -1)
    else:
        layout.set_text(text, -1)

    _ink, logical = layout.get_pixel_extents()
    x0 = cx - max_width / 2.0

    ctx.save()
    if shadow:
        ctx.new_path()
        ctx.set_source_rgba(0.0, 0.0, 0.0, 0.45)
        ctx.move_to(x0, y + 3.0)
        PangoCairo.show_layout(ctx, layout)
    ctx.new_path()
    ctx.set_source_rgba(*rgba)
    ctx.move_to(x0, y)
    PangoCairo.show_layout(ctx, layout)
    ctx.restore()
    return float(logical.height)


def _save_image(surface: cairo.ImageSurface, dest_stem: Path) -> Path:
    tmp_png = dest_stem.with_suffix(".tmp.png")
    surface.write_to_png(str(tmp_png))
    webp_out = dest_stem.with_suffix(".webp")
    try:
        from PIL import Image  # type: ignore[import-not-found]

        with Image.open(tmp_png) as img:
            img.convert("RGB").save(webp_out, "WEBP", quality=92, method=6)
        tmp_png.unlink(missing_ok=True)
        return webp_out
    except ImportError:
        pass
    if shutil.which("cwebp"):
        subprocess.run(
            ["cwebp", "-quiet", "-q", "92", str(tmp_png), "-o", str(webp_out)],
            check=True,
        )
        tmp_png.unlink(missing_ok=True)
        return webp_out
    png_out = dest_stem.with_suffix(".png")
    tmp_png.rename(png_out)
    return png_out


def generate_cover_for_pack(pack_dir: Path) -> Path:
    meta = json.loads((pack_dir / "pack.json").read_text(encoding="utf-8"))
    kind = str(meta.get("kind") or "library")
    col_ids = list(meta.get("collection_ids") or ())
    pal_key = kind if kind in PALETTES else "library"
    if kind == "library" and col_ids and col_ids[0] in PALETTES:
        pal_key = col_ids[0]
    top_rgb, bot_rgb, gold, gold_hex, glow_rgb, ribbon_ar = PALETTES[pal_key]

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, TARGET_W, TARGET_H)
    ctx = cairo.Context(surface)

    # 1. Deep Leather Gradient Backdrop + Cathedral Radiance
    bg = cairo.LinearGradient(0, 0, 0, TARGET_H)
    bg.add_color_stop_rgb(0.0, *top_rgb)
    bg.add_color_stop_rgb(1.0, *bot_rgb)
    ctx.set_source(bg)
    ctx.rectangle(0, 0, TARGET_W, TARGET_H)
    ctx.fill()

    fx, fy, fw, fh = 32.0, 34.0, float(TARGET_W - 76), float(TARGET_H - 68)
    center_x = fx + fw / 2.0
    text_w = fw - 68.0

    rad = cairo.RadialGradient(center_x, 260, 12, center_x, 300, 390)
    rad.add_color_stop_rgba(0.0, *glow_rgb, 0.42)
    rad.add_color_stop_rgba(1.0, *glow_rgb, 0.0)
    ctx.set_source(rad)
    ctx.rectangle(0, 0, TARGET_W, TARGET_H)
    ctx.fill()

    # 2. Faint Coptic Lattice Watermark inside Frame
    _draw_subtle_lattice(ctx, fx, fy, fw, fh, gold)

    # 3. RTL Hardcover Spine Groove on Right Edge
    spine = cairo.LinearGradient(TARGET_W - 42, 0, TARGET_W, 0)
    spine.add_color_stop_rgba(0.0, 0.0, 0.0, 0.0, 0.0)
    spine.add_color_stop_rgba(0.55, 0.0, 0.0, 0.0, 0.24)
    spine.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.52)
    ctx.set_source(spine)
    ctx.rectangle(TARGET_W - 42, 0, 42, TARGET_H)
    ctx.fill()

    ctx.new_path()
    ctx.set_source_rgba(*gold, 0.24)
    ctx.set_line_width(1.2)
    ctx.move_to(TARGET_W - 26, 0)
    ctx.line_to(TARGET_W - 26, TARGET_H)
    ctx.stroke()

    # 4. Double Gold Illuminated Border + Corner Filigree
    ctx.new_path()
    ctx.set_source_rgba(*gold, 0.65)
    ctx.set_line_width(1.8)
    ctx.rectangle(fx, fy, fw, fh)
    ctx.stroke()

    ctx.new_path()
    ctx.set_source_rgba(*gold, 0.30)
    ctx.set_line_width(1.0)
    ctx.rectangle(fx + 8, fy + 8, fw - 16, fh - 16)
    ctx.stroke()

    _draw_corner_flourishes(ctx, fx, fy, fw, fh, gold)

    # 5. Top Category Label + Official Shiheet Cross Medallion
    _draw_centered_text(
        ctx,
        ribbon_ar,
        cx=center_x,
        y=82,
        max_width=text_w,
        font_desc="Noto Sans Arabic Semi-Bold 14",
        rgba=(*gold, 0.88),
    )
    _draw_cross_medallion(ctx, center_x, 206, gold, gold_hex)
    _draw_ornamental_rule(ctx, center_x, 302, 160, gold)

    # 6. Commandingly Sized Amiri Title + Optional Pill Badge
    raw_title = str(meta.get("title_ar") or "")
    main_title = raw_title
    sub_badge = ""
    if "(" in raw_title and raw_title.endswith(")"):
        main_title, rest = raw_title.split("(", 1)
        main_title = main_title.strip()
        sub_badge = rest[:-1].strip()

    title_h = _draw_centered_text(
        ctx,
        main_title,
        cx=center_x,
        y=334,
        max_width=text_w,
        font_desc="Amiri Bold 42",
        rgba=(0.98, 0.95, 0.89, 0.98),
        line_spacing=1.18,
        shadow=True,
    )

    cur_y = 334 + title_h + 18
    if sub_badge:
        pill_h = _draw_pill_badge(ctx, center_x, cur_y, sub_badge, gold)
        cur_y += pill_h + 24

    _draw_ornamental_rule(ctx, center_x, cur_y + 4, 130, gold)

    # 7. Commentators / Author Credit Lines
    author_ar = str(meta.get("author_ar") or "").strip()
    if author_ar:
        formatted_authors = author_ar.replace(" • ", "\n")
        _draw_centered_text(
            ctx,
            formatted_authors,
            cx=center_x,
            y=cur_y + 34,
            max_width=text_w,
            font_desc="Noto Sans Arabic 15",
            rgba=(0.94, 0.91, 0.85, 0.90),
            line_spacing=1.55,
        )

    # 8. Crisp Shiheet Imprint Seal at Bottom (True Frame Center)
    _draw_centered_text(
        ctx,
        '<span font_family="CS Avva Shenouda">Ϣⲓϩⲏⲧ</span>  •  شيهيت',
        cx=center_x,
        y=TARGET_H - 92,
        max_width=text_w,
        font_desc="Noto Sans Arabic 13",
        rgba=(*gold, 0.68),
        markup=True,
    )

    for old_ext in (".webp", ".png", ".jpg", ".jpeg"):
        (pack_dir / f"cover{old_ext}").unlink(missing_ok=True)
    out = _save_image(surface, pack_dir / "cover")
    print(f"==> Generated refined Coptic hardcover: {out} ({out.stat().st_size / 1024:.1f} KB)")
    return out


def main() -> int:
    _register_shiheet_fonts()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack_ids", nargs="+")
    args = parser.parse_args()

    by_id = {
        p.parent.name: p.parent
        for p in sorted(PACKS_DIR.glob("*/*/pack.json"))
    }
    for pid in args.pack_ids:
        if pid not in by_id:
            print(f"[FAIL] Unknown pack_id: {pid}", file=sys.stderr)
            return 1
        generate_cover_for_pack(by_id[pid])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
