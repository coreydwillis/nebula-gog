#!/bin/sh
# CI-only Developer ID import. No certificate material is written into out/.
set -eu
: "${RUNNER_TEMP:?Required runner temp directory}"
: "${MACOS_CERTIFICATE_P12_BASE64:?Missing Developer ID certificate}"
: "${MACOS_CERTIFICATE_PASSWORD:?Missing P12 password}"
: "${MACOS_SIGNING_IDENTITY:?Missing Developer ID identity}"
: "${APPLE_ID:?Missing notarization Apple ID}"
: "${APPLE_TEAM_ID:?Missing Apple team ID}"
: "${APPLE_APP_SPECIFIC_PASSWORD:?Missing notarization password}"
case "$MACOS_SIGNING_IDENTITY" in
    'Developer ID Application: '*) ;;
    *) echo 'A Developer ID Application identity is required.' >&2; exit 1 ;;
esac
task_dir=$(mktemp -d "$RUNNER_TEMP/nebula-signing.XXXXXX")
keychain="$task_dir/signing.keychain-db"
cleanup() {
    security delete-keychain "$keychain" >/dev/null 2>&1 || true
    rm -rf "$task_dir"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
umask 077
printf '%s' "$MACOS_CERTIFICATE_P12_BASE64" | /usr/bin/base64 --decode > "$task_dir/developer-id.p12"
keychain_password=$(openssl rand -hex 32)
security create-keychain -p "$keychain_password" "$keychain"
security set-keychain-settings -lut 21600 "$keychain"
security unlock-keychain -p "$keychain_password" "$keychain"
security import "$task_dir/developer-id.p12" -k "$keychain" -P "$MACOS_CERTIFICATE_PASSWORD" -T /usr/bin/codesign -T /usr/bin/security
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$keychain_password" "$keychain" >/dev/null
export MACOS_KEYCHAIN_PATH="$keychain"
export MACOS_SIGNING_ENABLED=true
exec_dir=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
sh "$exec_dir/build.sh"
