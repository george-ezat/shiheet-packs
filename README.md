# Shiheet Official Content Packs (`shiheet-packs`)

Official modular content packs, patristic books, Orthodox Bible commentaries, and cover artwork for **[Shiheet (شيهيت)](https://github.com/george-ezat/shiheet)**.

## Distribution Architecture

- **`catalog.json` & `cover.*` on `main`:** Served directly via GitHub Raw URLs so cover art and catalog metadata update with a simple `git push`.
- **Immutable `.db.gz` assets on GitHub Releases:** Each pack or wave uploads only its compressed SQLite `.db.gz` files once—never re-uploading unchanged packs.
- **Strict Official Verification:** Shiheet verifies exact compressed and uncompressed SHA-256 checksums plus SQLite `PRAGMA quick_check` before mounting any pack.

## Unified Pack Naming Standard

| Kind | Folder | `pack_id` | SQLite File | Cover Image |
| --- | --- | --- | --- | --- |
| Patristic Library | `packs/library/<pack_id>/` | `lib-<slug>` | `lib-<slug>.db` | `cover.(webp\|png\|jpg)` (2:3, 600×900) |
| Bible Commentaries | `packs/commentaries/<pack_id>/` | `comm-<slug>` | `comm-<slug>.db` | `cover.(webp\|png\|jpg)` (2:3, 600×900) |
| Visuals & Icons | `packs/visuals/<pack_id>/` | `vis-<slug>` | `vis-<slug>.db` | `cover.(webp\|png\|jpg)` |

## Publishing Workflow

1. Add `packs/library/lib-<slug>/pack.json`, `cover.webp`, and `lib-<slug>.db` (gitignored).
2. Package only the new pack and update `catalog.json`:

```bash
python3 scripts/publish_pack.py lib-<slug>
```

3. Upload the generated `.db.gz` from `dist/<tag>/` to a GitHub Release with tag `<tag>`.
4. Commit and push `packs/`, `catalog.json`, and `CATALOG.md` to `main`.

If you only add or update a book cover image later, run:

```bash
python3 scripts/publish_pack.py --refresh-metadata
```
