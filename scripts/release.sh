#!/usr/bin/env bash
# Automates validating, tagging, pushing, and uploading dist/<tag>/*.db.gz to GitHub Releases.
set -euo pipefail

TAG="${1:-}"
TITLE="${2:-Shiheet Official Packs${TAG}}"
NOTES="${3:-Official Shiheet content packs release (${TAG}).}"
REPO="george-ezat/shiheet-packs"

if [[ -z "$TAG" ]]; then
  echo "Usage: $0 <tag> [title] [notes]" >&2
  exit 1
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_DIR="$ROOT/dist/$TAG"

if [[ ! -d "$DIST_DIR" ]]; then
  echo "[FAIL] Release folder not found: $DIST_DIR" >&2
  echo "Run: python3 scripts/publish_pack.py --all --tag $TAG" >&2
  exit 1
fi

shopt -s nullglob
ASSETS=("$DIST_DIR"/*.db.gz)
shopt -u nullglob

if [[ "${#ASSETS[@]}" -eq 0 ]]; then
  echo "[FAIL] No .db.gz files found in $DIST_DIR" >&2
  exit 1
fi

echo "==> Validating packs & catalog.json..."
python3 "$ROOT/scripts/validate_packs.py"

if ! git -C "$ROOT" rev-parse "$TAG" >/dev/null 2>&1; then
  echo "==> Creating annotated git tag $TAG..."
  git -C "$ROOT" tag -a "$TAG" -m "$TITLE"
fi

echo "==> Pushing main and $TAG to origin..."
git -C "$ROOT" push origin main "$TAG"

if command -v gh >/dev/null 2>&1; then
  if gh release view "$TAG" --repo "$REPO" >/dev/null 2>&1; then
    echo "==> Release $TAG exists; uploading/replacing assets..."
    gh release upload "$TAG" "${ASSETS[@]}" --clobber --repo "$REPO"
  else
    echo "==> Creating GitHub Release $TAG via gh CLI..."
    gh release create "$TAG" "${ASSETS[@]}" \
      --repo "$REPO" \
      --title "$TITLE" \
      --notes "$NOTES"
  fi
  echo "==> Done: https://github.com/$REPO/releases/tag/$TAG"
  exit 0
fi

echo "[FAIL] GitHub CLI 'gh' is not installed. Run: sudo apt install gh && gh auth login" >&2
exit 1
