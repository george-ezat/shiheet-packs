#!/usr/bin/env bash
# Automates validating, tagging, pushing, and uploading dist/<tag>/*.db.gz to GitHub Releases.
# Usage:
#   ./scripts/release.sh v1.0.0 "Shiheet Official Packs v1.0.0" "Initial release notes..."
set -euo pipefail

TAG="${1:-}"
TITLE="${2:-Shiheet Official Packs${TAG}}"
NOTES="${3:-Official Shiheet content packs release (${TAG}).}"
REPO="george-ezat/shiheet-packs"

if [[ -z "$TAG" ]]; then
  echo "Usage: $0 <tag> [title] [notes]" >&2
  echo "Example: $0 v1.0.0 \"Shiheet Official Packs v1.0.0\"" >&2
  exit 1
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_DIR="$ROOT/dist/$TAG"

if [[ ! -d "$DIST_DIR" ]] \vert{}\vert{} ! compgen -G "$DIST_DIR/*.db.gz" >/dev/null; then
  echo "[FAIL] No .db.gz files found in $DIST_DIR" >&2
  echo "Run: python3 scripts/publish_pack.py --all --tag $TAG" >&2
  exit 1
fi

echo "==> Validating packs & catalog.json..."
python3 "$ROOT/scripts/validate_packs.py"

# Ensure tag exists locally and push main + tag
if ! git -C "$ROOT" rev-parse "$TAG" >/dev/null 2>&1; then
  echo "==> Creating annotated git tag $TAG..."
  git -C "$ROOT" tag -a "$TAG" -m "$TITLE"
fi
echo "==> Pushing main and $TAG to origin..."
git -C "$ROOT" push origin main "$TAG"

if command -v gh >/dev/null 2>&1; then
  if gh release view "$TAG" --repo "$REPO" >/dev/null 2>&1; then
    echo "==> Release $TAG exists; uploading/replacing assets..."
    gh release upload "$TAG" "$DIST_DIR"/*.db.gz --clobber --repo "$REPO"
  else
    echo "==> Creating GitHub Release $TAG via gh CLI..."
    gh release create "$TAG" "$DIST_DIR"/*.db.gz \
      --repo "$REPO" \
      --title "$TITLE" \
      --notes "$NOTES"
  fi
  echo "==> Done: https://github.com/$REPO/releases/tag/$TAG"
  exit 0
fi

# Fallback: pure curl + GitHub REST API (requires GITHUB_TOKEN env var)
if [[ -z "${GITHUB_TOKEN:-}" ]]; then
  echo "[FAIL] Neither 'gh' CLI nor GITHUB_TOKEN is available." >&2
  echo "Install gh once:  sudo apt install gh && gh auth login" >&2
  echo "Or export GITHUB_TOKEN=<personal_access_token> and re-run." >&2
  exit 1
fi

echo "==> Creating GitHub Release $TAG via REST API..."
RESP=$(curl -sS -X POST \
  -H "Authorization: Bearer $GITHUB_TOKEN" \
  -H "Accept: application/vnd.github+json" \
  "https://api.github.com/repos/$REPO/releases" \
  -d "{\"tag_name\":\"$TAG\",\"name\":\"$TITLE\",\"body\":\"$NOTES\"}")

UPLOAD_URL=$(python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("upload_url","").split("{")[0])' <<<"$RESP")
if [[ -z "$UPLOAD_URL" ]]; then
  echo "[FAIL] Could not create release. Response: $RESP" >&2
  exit 1
fi

for f in "$DIST_DIR"/*.db.gz; do
  fname="$(basename "$f")"
  echo "==> Uploading $fname..."
  curl -sS -f -X POST \
    -H "Authorization: Bearer $GITHUB_TOKEN" \
    -H "Content-Type: application/gzip" \
    --data-binary @"$f" \
    "${UPLOAD_URL}?name=${fname}" >/dev/null
done

echo "==> Done: https://github.com/$REPO/releases/tag/$TAG"
