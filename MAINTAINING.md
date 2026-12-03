# Maintainer Guide

## Distribution Architecture

- **`catalog.json` & `cover.*` on `main`:** Served via GitHub Raw URLs so metadata and cover updates take effect on `git push`.
- **Immutable `.db.gz` assets on GitHub Releases:** Each pack or wave uploads only its compressed SQLite `.db.gz` archives once—unchanged packs are never re-uploaded.

## Unified Pack Naming Standard

| Kind | Folder | `pack_id` | SQLite File (gitignored) | Cover Image |
| --- | --- | --- | --- | --- |
| Patristic Library | `packs/library/<pack_id>/` | `lib-<slug>` | `lib-<slug>.db` | `cover.(webp\|png\|jpg)` (2:3, 600×900) |
| Bible Commentaries | `packs/commentaries/<pack_id>/` | `comm-<slug>` | `comm-<slug>.db` | `cover.(webp\|png\|jpg)` (2:3, 600×900) |
| Visuals & Icons | `packs/visuals/<pack_id>/` | `vis-<slug>` | `vis-<slug>.db` | `cover.(webp\|png\|jpg)` |

## Publishing a New Pack

1. Create `packs/<kind>/<pack_id>/` with `pack.json`, `cover.webp`, and `<pack_id>.db`.
2. Package the pack and update `catalog.json` and `CATALOG.md`:

```bash
python3 scripts/publish_pack.py <pack_id>
```

3. Upload the generated `.db.gz` file(s) from `dist/<tag>/` to GitHub Release `<tag>`.
4. Commit and push `packs/`, `catalog.json`, and `CATALOG.md` to `main`.

## Updating Metadata or Covers Only

```bash
python3 scripts/publish_pack.py --refresh-metadata
```
