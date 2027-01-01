#!/bin/sh
# Submit a ZIP or DMG and staple its ticket to the associated app or disk image.
set -eu
: "${APPLE_ID:?Missing notarization Apple ID}"
: "${APPLE_TEAM_ID:?Missing Apple team ID}"
: "${APPLE_APP_SPECIFIC_PASSWORD:?Missing notarization password}"
artifact=${1:?Required submission file}
target=${2:?Required staple target}
result=$(mktemp)
trap 'rm -f "$result"' EXIT
trap 'exit 1' HUP INT TERM
xcrun notarytool submit "$artifact" --apple-id "$APPLE_ID" --team-id "$APPLE_TEAM_ID" \
    --password "$APPLE_APP_SPECIFIC_PASSWORD" --wait --timeout 30m --output-format json > "$result"
python3 - "$result" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as stream:
    result = json.load(stream)
if result.get("status") != "Accepted":
    raise SystemExit("Apple notarization was not accepted. Inspect the submission log in your Apple account.")
PY
xcrun stapler staple "$target"
xcrun stapler validate "$target"
