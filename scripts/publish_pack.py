#!/usr/bin/env python3
"""Incremental pack publisher: compresses selected packs into dist/<tag>/ & updates catalog.json.

Examples:
  # Package all packs under release tag v1.0.0:
  python3 scripts/publish_pack.py --all --tag v1.0.0

  # Later, publish ONLY one new book without touching existing packs:
  python3 scripts/publish_pack.py lib-on-the-incarnation-fr-markos-dawoud

  # After dropping/updating cover.webp files, refresh cover_url & metadata without re-compressing DBs:
  python3 scripts/publish_pack.py --refresh-metadata
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import shutil
import sqlite3
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from validate_packs import find_cover, validate_all

PACKS_DIR = ROOT / "packs"
DIST_DIR = ROOT / "dist"
COLLECTIONS_PATH = ROOT / "collections.json"
CATALOG_PATH = ROOT / "catalog.json"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _db_stats(db_path: Path, kind: str) -> tuple[int, int]:
    conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        tables = int(
            conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchone()[0]
        )
        books = 0
        if kind == "library":
            books = int(conn.execute("SELECT COUNT(*) FROM library_books").fetchone()[0])
        return tables, books
    finally:
        conn.close()


def _compress_gzip(src: Path, dest: Path) -> tuple[int, str]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with src.open("rb") as fin, dest.open("wb") as fout, gzip.GzipFile(
        filename="", mode="wb", fileobj=fout, compresslevel=6, mtime=0
    ) as gz:
        shutil.copyfileobj(fin, gz, length=1024 * 1024)
    return dest.stat().st_size, _sha256(dest)


def _format_mb(n: int) -> str:
    mb = n / (1024 * 1024)
    return f"{mb:.2f} MB" if mb >= 1.0 else f"{max(1, round(n / 1024))} KB"


def _discover_pack_dirs() -> dict[str, tuple[Path, dict[str, object]]]:
    found: dict[str, tuple[Path, dict[str, object]]] = {}
    for pack_json in sorted(PACKS_DIR.glob("*/*/pack.json")):
        meta = json.loads(pack_json.read_text(encoding="utf-8"))
        pid = str(meta["pack_id"])
        found[pid] = (pack_json.parent, meta)
    return found


def _cover_url_for(pack_dir: Path, raw_base: str) -> str:
    cover = find_cover(pack_dir)
    if cover is None:
        return ""
    rel = cover.relative_to(ROOT).as_posix()
    return f"{raw_base}/{rel}"


def _write_catalog_and_readme(
    col_cfg: dict[str, object],
    discovered: dict[str, tuple[Path, dict[str, object]]],
    entries_by_id: dict[str, dict[str, object]],
) -> None:
    def _sort_key(pid: str) -> tuple[int, str]:
        meta = discovered[pid][1] if pid in discovered else {}
        return (int(meta.get("sort_order", 100)), pid)

    ordered_ids = sorted(entries_by_id.keys(), key=_sort_key)
    packs = [entries_by_id[pid] for pid in ordered_ids]

    collections_out: list[dict[str, object]] = []
    for col in sorted(
        col_cfg.get("collections", ()), key=lambda c: int(c.get("sort_order", 100))
    ):
        cid = str(col["collection_id"])
        member_ids = [
            str(p["pack_id"]) for p in packs if cid in (p.get("collection_ids") or ())
        ]
        if not member_ids:
            continue
        collections_out.append(
            {
                "collection_id": cid,
                "title_ar": str(col["title_ar"]),
                "title_en": str(col.get("title_en") or cid),
                "description_ar": str(col.get("description_ar") or ""),
                "pack_ids": member_ids,
            }
        )

    catalog = {
        "manifest_version": 2,
        "catalog_revision": date.today().isoformat(),
        "catalog_url": str(col_cfg["catalog_url"]),
        "packs": packs,
        "collections": collections_out,
    }
    CATALOG_PATH.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"==> Updated {CATALOG_PATH}")

    lines = [
        "# Shiheet Official Packs Catalog",
        "",
        f"Last updated: `{catalog['catalog_revision']}` • Total packs: **{len(packs)}**",
        "",
        "| Pack ID | Kind | Title (AR) | Books | Download (`.db.gz`) | Uncompressed | Cover |",
        "| --- | --- | --- | ---: | ---: | ---: | --- |",
    ]
    for p in packs:
        books_cell = str(p["books_count"]) if p["kind"] == "library" else "—"
        lines.append(
            f"| `{p['pack_id']}` | `{p['kind']}` | {p['title_ar']} | "
            f"{books_cell} | {_format_mb(int(p['download_size_bytes']))} | "
            f"{_format_mb(int(p['size_bytes']))} | {'Yes' if p['cover_url'] else 'Fallback'} |"
        )
    lines.append("")
    (ROOT / "CATALOG.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"==> Updated {ROOT / 'CATALOG.md'}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack_ids", nargs="*", help="Pack IDs to compress & publish")
    parser.add_argument("--all", action="store_true", help="Publish all local packs")
    parser.add_argument(
        "--refresh-metadata",
        action="store_true",
        help="Refresh titles/descriptions/collections/cover_url in catalog.json without re-compressing DBs",
    )
    parser.add_argument(
        "--tag",
        default=None,
        help="GitHub Release tag (defaults to pack.json release_tag or <pack_id>-v<version>)",
    )
    args = parser.parse_args()

    col_cfg = json.loads(COLLECTIONS_PATH.read_text(encoding="utf-8"))
    raw_base = str(col_cfg["raw_base_url"]).rstrip("/")
    rel_base = str(col_cfg["releases_base_url"]).rstrip("/")
    discovered = _discover_pack_dirs()

    entries_by_id: dict[str, dict[str, object]] = {}
    if CATALOG_PATH.is_file():
        existing = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        for item in existing.get("packs", ()):
            pid = str(item.get("pack_id") or "")
            if pid in discovered:
                entries_by_id[pid] = dict(item)

    if args.refresh_metadata:
        errs = validate_all(require_db=False)
        if errs:
            for e in errs:
                print(f"[FAIL] {e}", file=sys.stderr)
            return 1
        for pid, entry in entries_by_id.items():
            pack_dir, meta = discovered[pid]
            entry["title_ar"] = str(meta["title_ar"])
            entry["title_en"] = str(meta["title_en"])
            entry["description_ar"] = str(meta["description_ar"])
            entry["collection_ids"] = list(meta.get("collection_ids") or ())
            entry["cover_url"] = _cover_url_for(pack_dir, raw_base)
        _write_catalog_and_readme(col_cfg, discovered, entries_by_id)
        return 0

    targets = list(discovered.keys()) if args.all else list(args.pack_ids)
    if not targets:
        parser.error("Specify one or more pack_ids, --all, or --refresh-metadata")

    unknown = [t for t in targets if t not in discovered]
    if unknown:
        print(f"[FAIL] Unknown pack_id(s): {unknown}", file=sys.stderr)
        return 1

    errs = validate_all(require_db=True)
    if errs:
        for e in errs:
            print(f"[FAIL] {e}", file=sys.stderr)
        return 1

    touched_tags: set[str] = set()
    for pid in targets:
        pack_dir, meta = discovered[pid]
        kind = str(meta["kind"])
        version = str(meta["version"])
        tag = str(args.tag or meta.get("release_tag") or f"{pid}-v{version}")
        touched_tags.add(tag)

        db_path = pack_dir / f"{pid}.db"
        gz_name = f"{pid}.db.gz"
        gz_path = DIST_DIR / tag / gz_name

        dl_size, dl_sha = _compress_gzip(db_path, gz_path)
        raw_size = db_path.stat().st_size
        raw_sha = _sha256(db_path)
        tables_count, books_count = _db_stats(db_path, kind)
        cover_url = _cover_url_for(pack_dir, raw_base)

        entries_by_id[pid] = {
            "pack_id": pid,
            "kind": kind,
            "filename": f"{pid}.db",
            "required": False,
            "version": version,
            "title_ar": str(meta["title_ar"]),
            "title_en": str(meta["title_en"]),
            "description_ar": str(meta["description_ar"]),
            "size_bytes": raw_size,
            "sha256": raw_sha,
            "tables_count": tables_count,
            "books_count": books_count,
            "download_url": f"{rel_base}/{tag}/{gz_name}",
            "download_size_bytes": dl_size,
            "download_sha256": dl_sha,
            "cover_url": cover_url,
            "collection_ids": list(meta.get("collection_ids") or ()),
        }
        print(
            f"  [dist/{tag}] {gz_name:30s} {_format_mb(dl_size):>9s} "
            f"(raw {_format_mb(raw_size)})  cover={'YES' if cover_url else 'fallback'}"
        )

    _write_catalog_and_readme(col_cfg, discovered, entries_by_id)
    for t in sorted(touched_tags):
        print(f"==> Ready to upload to GitHub Release '{t}': dist/{t}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
