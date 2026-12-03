#!/usr/bin/env python3
"""Extracts page 1 of a book PDF, trims dark scanner borders, and saves a clean 600x900 cover."""
from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

import cairo

TARGET_W = 600
TARGET_H = 900


def _render_pdf_page1_png(pdf_path: Path, out_png: Path, dpi: int = 240) -> None:
    if shutil.which("pdftoppm"):
        prefix = out_png.with_suffix("")
        subprocess.run(
            ["pdftoppm", "-png", "-f", "1", "-l", "1", "-r", str(dpi), str(pdf_path), str(prefix)],
            check=True,
        )
        candidates = sorted(prefix.parent.glob(f"{prefix.name}-*.png"))
        if not candidates:
            raise RuntimeError("pdftoppm produced no PNG output")
        candidates[0].rename(out_png)
        return

    try:
        import fitz  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Install poppler-utils (pdftoppm) or PyMuPDF (fitz) to render PDF pages."
        ) from exc

    doc = fitz.open(str(pdf_path))
    try:
        doc[0].get_pixmap(dpi=dpi).save(str(out_png))
    finally:
        doc.close()


def _trim_dark_margins(
    surface: cairo.ImageSurface,
    x_start: int,
    y_start: int,
    x_end: int,
    y_end: int,
    *,
    dark_threshold: int = 62,
    bright_ratio: float = 0.35,
) -> tuple[int, int, int, int]:
    """Trims dark scanner margins inward from all 4 edges within [x_start..x_end, y_start..y_end]."""
    surface.flush()
    w = surface.get_width()
    h = surface.get_height()
    stride = surface.get_stride()
    buf = memoryview(surface.get_data())

    xs = max(0, x_start)
    xe = min(w, x_end)
    ys = max(0, y_start)
    ye = min(h, y_end)
    step = 3

    def _row_is_content(y: int) -> bool:
        off = y * stride
        bright = 0
        total = 0
        for x in range(xs, xe, step):
            i = off + x * 4
            if (buf[i] + buf[i + 1] + buf[i + 2]) // 3 > dark_threshold:
                bright += 1
            total += 1
        return total > 0 and (bright / total) >= bright_ratio

    def _col_is_content(x: int, top_y: int, bot_y: int) -> bool:
        bright = 0
        total = 0
        for y in range(top_y, bot_y, step):
            i = y * stride + x * 4
            if (buf[i] + buf[i + 1] + buf[i + 2]) // 3 > dark_threshold:
                bright += 1
            total += 1
        return total > 0 and (bright / total) >= bright_ratio

    ny0 = ys
    while ny0 < ye and not _row_is_content(ny0):
        ny0 += 1

    ny1 = ye
    while ny1 > ny0 and not _row_is_content(ny1 - 1):
        ny1 -= 1

    nx0 = xs
    while nx0 < xe and not _col_is_content(nx0, ny0, ny1):
        nx0 += 1

    nx1 = xe
    while nx1 > nx0 and not _col_is_content(nx1 - 1, ny0, ny1):
        nx1 -= 1

    if (nx1 - nx0) < (xe - xs) * 0.25 or (ny1 - ny0) < (ye - ys) * 0.25:
        return (xs, ys, xe, ye)
    return (nx0, ny0, nx1, ny1)


def _save_final_image(surface: cairo.ImageSurface, dest_stem: Path) -> Path:
    tmp_png = dest_stem.with_suffix(".tmp.png")
    surface.write_to_png(str(tmp_png))

    webp_out = dest_stem.with_suffix(".webp")
    try:
        from PIL import Image  # type: ignore[import-not-found]

        with Image.open(tmp_png) as img:
            img.convert("RGB").save(webp_out, "WEBP", quality=90, method=6)
        tmp_png.unlink(missing_ok=True)
        return webp_out
    except ImportError:
        pass

    if shutil.which("cwebp"):
        subprocess.run(
            ["cwebp", "-quiet", "-q", "90", str(tmp_png), "-o", str(webp_out)],
            check=True,
        )
        tmp_png.unlink(missing_ok=True)
        return webp_out

    png_out = dest_stem.with_suffix(".png")
    tmp_png.rename(png_out)
    return png_out


def extract_cover(
    pdf_path: Path,
    pack_dir: Path,
    *,
    left: float = 0.002,
    right: float = 0.442,
    top: float = 0.002,
    bottom: float = 0.996,
    single_page: bool = False,
    no_trim: bool = False,
) -> Path:
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    with tempfile.TemporaryDirectory(prefix="shiheet_pdf_cover_") as td:
        page_png = Path(td) / "page1.png"
        _render_pdf_page1_png(pdf_path, page_png)
        src = cairo.ImageSurface.create_from_png(str(page_png))

    sw, sh = src.get_width(), src.get_height()
    if no_trim:
        bx0, by0, bx1, by1 = 0, 0, sw, sh
    else:
        bx0, by0, bx1, by1 = _trim_dark_margins(src, 0, 0, sw, sh)
    bw, bh = float(bx1 - bx0), float(by1 - by0)

    if single_page:
        x0, y0, x1, y1 = float(bx0), float(by0), float(bx1), float(by1)
    else:
        px0 = int(bx0 + bw * max(0.0, min(0.95, left)))
        px1 = int(bx0 + bw * max(left + 0.05, min(1.0, right)))
        if no_trim:
            tx0, ty0, tx1, ty1 = px0, by0, px1, by1
        else:
            tx0, ty0, tx1, ty1 = _trim_dark_margins(src, px0, by0, px1, by1)
        ph = float(ty1 - ty0)
        x0 = float(tx0)
        x1 = float(tx1)
        y0 = ty0 + ph * max(0.0, min(0.95, top))
        y1 = ty0 + ph * max(top + 0.05, min(1.0, bottom))

    cw = max(1.0, x1 - x0)
    ch = max(1.0, y1 - y0)

    # Fit cleanly into 600x900 (2:3): if already within 10% of 2:3, map edge-to-edge so
    # zero top/bottom title text is ever sliced off; otherwise use top-aligned cover crop.
    target_ar = TARGET_W / TARGET_H
    crop_ar = cw / ch
    dst = cairo.ImageSurface(cairo.FORMAT_ARGB32, TARGET_W, TARGET_H)
    ctx = cairo.Context(dst)
    ctx.set_source_rgb(0.08, 0.07, 0.06)
    ctx.paint()

    ctx.save()
    if abs(crop_ar - target_ar) / target_ar <= 0.10:
        sx = TARGET_W / cw
        sy = TARGET_H / ch
        ctx.scale(sx, sy)
        ctx.set_source_surface(src, -x0, -y0)
    else:
        scale = max(TARGET_W / cw, TARGET_H / ch)
        ox = (TARGET_W - cw * scale) / 2.0
        oy = 0.0  # Anchor top so book titles near the top edge are never clipped
        ctx.translate(ox, oy)
        ctx.scale(scale, scale)
        ctx.set_source_surface(src, -x0, -y0)
    ctx.get_source().set_filter(cairo.FILTER_BEST)
    ctx.paint()
    ctx.restore()

    # Subtle RTL spine shadow on the right edge
    spine = cairo.LinearGradient(TARGET_W - 18, 0, TARGET_W, 0)
    spine.add_color_stop_rgba(0.0, 0.0, 0.0, 0.0, 0.0)
    spine.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.24)
    ctx.set_source(spine)
    ctx.rectangle(TARGET_W - 18, 0, 18, TARGET_H)
    ctx.fill()

    for old_ext in (".webp", ".png", ".jpg", ".jpeg"):
        (pack_dir / f"cover{old_ext}").unlink(missing_ok=True)

    out_path = _save_final_image(dst, pack_dir / "cover")
    print(
        f"==> Extracted cover: page={sw}x{sh} jacket=[{bx0},{by0},{bx1},{by1}] "
        f"panel=[{int(x0)},{int(y0)},{int(x1)},{int(y1)}] ar={crop_ar:.3f} -> "
        f"{out_path} ({out_path.stat().st_size / 1024:.1f} KB)"
    )
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("pack_dir", type=Path)
    parser.add_argument("--left", type=float, default=0.002)
    parser.add_argument("--right", type=float, default=0.442)
    parser.add_argument("--top", type=float, default=0.002)
    parser.add_argument("--bottom", type=float, default=0.996)
    parser.add_argument("--single-page", action="store_true")
    parser.add_argument("--no-trim", action="store_true")
    args = parser.parse_args()

    extract_cover(
        args.pdf,
        args.pack_dir,
        left=args.left,
        right=args.right,
        top=args.top,
        bottom=args.bottom,
        single_page=args.single_page,
        no_trim=args.no_trim,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
