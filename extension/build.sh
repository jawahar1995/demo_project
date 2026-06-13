#!/usr/bin/env bash
# Greenlight Recorder — Web Store packaging script.
#
# Usage:
#   bash /app/extension/build.sh
#
# Outputs:
#   /app/extension/dist/greenlight-recorder-<version>.zip
#
# Validates manifest, prints zip size + manifest version + a one-liner
# Web-Store submission checklist.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIST="$HERE/dist"
MANIFEST="$HERE/manifest.json"

if [[ ! -f "$MANIFEST" ]]; then
  echo "❌ manifest.json not found at $MANIFEST" >&2
  exit 1
fi

# 1) Validate manifest with jq (or python json fallback)
if command -v jq >/dev/null 2>&1; then
  if ! jq empty "$MANIFEST" >/dev/null 2>&1; then
    echo "❌ manifest.json is not valid JSON (jq)" >&2
    exit 1
  fi
  VERSION="$(jq -r .version "$MANIFEST")"
  NAME="$(jq -r .name "$MANIFEST")"
  DESC="$(jq -r .description "$MANIFEST")"
else
  VERSION="$(python3 -c 'import json,sys;print(json.load(open("'$MANIFEST'"))["version"])')"
  NAME="$(python3 -c 'import json,sys;print(json.load(open("'$MANIFEST'"))["name"])')"
  DESC="$(python3 -c 'import json,sys;print(json.load(open("'$MANIFEST'"))["description"])')"
fi

DESC_LEN="${#DESC}"
if (( DESC_LEN > 132 )); then
  echo "❌ manifest description too long ($DESC_LEN chars, Web Store cap is 132)" >&2
  exit 1
fi

# 2) Sanity check icons + entrypoints
for f in icons/icon16.png icons/icon48.png icons/icon128.png \
         background.js content.js popup.html popup.js manifest.json; do
  if [[ ! -f "$HERE/$f" ]]; then
    echo "❌ missing required file: $f" >&2
    exit 1
  fi
done

# 3) Build zip
mkdir -p "$DIST"
ZIP="$DIST/greenlight-recorder-${VERSION}.zip"
rm -f "$ZIP"

cd "$HERE"
# Exclude README, SUBMISSION docs, the build script itself, dist dir,
# the icon generator, and any pyc / git metadata.
zip -r "$ZIP" . \
  -x "README.md" \
  -x "SUBMISSION.md" \
  -x "build.sh" \
  -x "dist/*" \
  -x "icons/_generate.py" \
  -x "*.pyc" \
  -x ".git*" \
  -x "*.DS_Store" >/dev/null

SIZE_KB=$(( ($(stat -c%s "$ZIP" 2>/dev/null || stat -f%z "$ZIP")) / 1024 ))

# 4) Report
cat <<EOF
✅ Built ${ZIP}
   name        : ${NAME}
   version     : ${VERSION}
   description : ${DESC} (${DESC_LEN}/132 chars)
   size        : ${SIZE_KB} KB

Submission checklist (see SUBMISSION.md for the long form):
  [ ] Privacy policy URL  : https://<your-greenlight-host>/privacy
  [ ] Listing screenshots : 1280×800 PNG × 5
  [ ] Category            : Developer Tools
  [ ] Single-purpose      : Record browser sessions and ship them to a Greenlight backend.
  [ ] Permissions         : justified per item in SUBMISSION.md
  [ ]  Test account        : <set via ADMIN_EMAIL/ADMIN_PASSWORD in backend/.env>
  [ ] Submit zip          : ${ZIP}
EOF
