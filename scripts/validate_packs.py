#!/usr/bin/env python3
"""Validates shiheet-packs metadata, naming convention, cover images, catalog.json & SQLite DBs."""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKS_DIR = ROOT / "packs"
COLLECTIONS_PATH = ROOT / "collections.json"
CATALOG_PATH = ROOT / "catalog.json"

KIND_PREFIXES = {
    "library": "lib-",
    "commentaries": "comm-",
    "visuals": "vis-",
}
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
COVER_EXTS = (".webp", ".png", ".jpg", ".jpeg")


def find_cover(pack_dir: Path) -> Path | None:
    for ext in COVER_EXTS:
        p = pack_dir / f"cover{ext}"
        if p.is_file():
            return p
    return None


def validate_all(*, require_db: bool = True) -> list[str]:
    errors: list[str] = []
    if not COLLECTIONS_PATH.is_file():
        return [f"Missing {COLLECTIONS_PATH}"]

    col_data = json.loads(COLLECTIONS_PATH.read_text(encoding="utf-8"))
    valid_cols = {c["collection_id"] for c in col_data.get("collections", ())}
    seen_ids: set[str] = set()

    for pack_json in sorted(PACKS_DIR.glob("*/*/pack.json")):
        pack_dir = pack_json.parent
        kind_dir = pack_dir.parent.name
        meta = json.loads(pack_json.read_text(encoding="utf-8"))

        pid = str(meta.get("pack_id") or "")
        kind = str(meta.get("kind") or "")
        if kind not in KIND_PREFIXES:
            errors.append(f"{pack_json}: invalid kind {kind!r}")
            continue
        if kind != kind_dir:
            errors.append(f"{pack_json}: kind {kind!r} != folder {kind_dir!r}")
        if pid != pack_dir.name:
            errors.append(f"{pack_json}: pack_id {pid!r} != folder {pack_dir.name!r}")
        if not pid.startswith(KIND_PREFIXES[kind]) or not SLUG_RE.match(pid):
            errors.append(
                f"{pack_json}: pack_id {pid!r} must start with {KIND_PREFIXES[kind]!r} and use kebab-case"
            )
        if pid in seen_ids:
            errors.append(f"Duplicate pack_id: {pid!r}")
        seen_ids.add(pid)

        for req_key in ("version", "title_ar", "title_en", "description_ar"):
            if not str(meta.get(req_key) or "").strip():
                errors.append(f"{pack_json}: missing required field {req_key!r}")

        for cid in meta.get("collection_ids") or ():
            if cid not in valid_cols:
                errors.append(f"{pack_json}: unknown collection_id {cid!r}")

        cover = find_cover(pack_dir)
        if cover is None:
            print(f"  [note]  {pid}: no cover.(webp|png|jpg) yet (fallback cover active)")
        else:
            size_kb = cover.stat().st_size / 1024
            if size_kb > 2048:
                errors.append(f"{cover}: cover exceeds 2 MiB ceiling ({size_kb:.0f} KiB)")
            else:
                print(f"  [cover] {pid}: {cover.name} ({size_kb:.1f} KiB)")

        db_path = pack_dir / f"{pid}.db"
        if not db_path.is_file():
            if require_db:
                errors.append(f"{pack_dir}: missing SQLite file {db_path.name}")
            continue

        conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            chk = conn.execute("PRAGMA quick_check").fetchone()
            if not chk or str(chk[0]).lower() != "ok":
                errors.append(f"{db_path}: PRAGMA quick_check failed")
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if kind == "library":
                needed = {"library_books", "library_chapters", "library_entries"}
                missing = needed - tables
                if missing:
                    errors.append(f"{db_path}: missing tables {sorted(missing)}")
                elif conn.execute("SELECT COUNT(*) FROM library_books").fetchone()[0] < 1:
                    errors.append(f"{db_path}: library_books is empty")
            elif kind == "commentaries":
                if "commentary_sources" not in tables:
                    errors.append(f"{db_path}: missing commentary_sources table")
        finally:
            conn.close()

    if CATALOG_PATH.is_file():
        cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        if int(cat.get("manifest_version") or 0) != 2:
            errors.append("catalog.json: manifest_version must be 2")
        for item in cat.get("packs", ()):
            pid = str(item.get("pack_id") or "")
            if pid not in seen_ids:
                errors.append(f"catalog.json: pack {pid!r} has no matching folder under packs/")
            if len(str(item.get("sha256") or "")) != 64:
                errors.append(f"catalog.json: invalid sha256 for {pid!r}")
            if not str(item.get("download_url") or "").startswith("https://"):
                errors.append(f"catalog.json: non-HTTPS download_url for {pid!r}")

    return errors


def main() -> int:
    require_db = "--metadata-only" not in sys.argv
    errs = validate_all(require_db=require_db)
    if errs:
        for e in errs:
            print(f"[FAIL] {e}", file=sys.stderr)
        return 1
    print("[OK] All shiheet-packs entries validated cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
