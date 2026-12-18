#!/usr/bin/env bash
# Build Alfred.app, the small program launchd starts so that Full Disk Access
# can be given to Alfred alone and not to Python (decision 0171).
#
#   bash scripts/build_launcher.sh                build <home>/app/Alfred.app
#   bash scripts/build_launcher.sh --out DIR      build DIR/Alfred.app
#
# Building changes nothing about how Alfred runs. To use it, install the
# supervisor with it: bash scripts/install_supervisor.sh --launcher --yes
#
# Build it once. macOS ties Full Disk Access to this exact build, so building
# again means switching the access off and on again in System Settings.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
# the home: ESTATE_HOME, else ~/.estate, or ~/.alfred while the data still lives
# under the old name (the same rule as install_supervisor.sh and estate/config.py)
DEFAULT_HOME="$HOME/.estate"
if [ ! -f "$HOME/.estate/state.db" ] && [ -f "$HOME/.alfred/state.db" ]; then
  DEFAULT_HOME="$HOME/.alfred"
fi
OUT="${ESTATE_HOME:-$DEFAULT_HOME}/app"
if [ "${1:-}" = "--out" ]; then OUT="${2:?--out needs a folder}"; fi
APP="$OUT/Alfred.app"

command -v clang >/dev/null || { echo "No clang: install Apple's command line tools (xcode-select --install)." >&2; exit 1; }
mkdir -p "$APP/Contents/MacOS"
clang -O2 -Wall -Wextra -o "$APP/Contents/MacOS/Alfred" "$REPO/scripts/launcher/alfred_launcher.c"
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleIdentifier</key>
    <string>com.alfred.launcher</string>
    <key>CFBundleName</key>
    <string>Alfred</string>
    <key>CFBundleExecutable</key>
    <string>Alfred</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>1.0</string>
    <key>LSUIElement</key>
    <true/>
</dict>
</plist>
PLIST
# Signed for this Mac only, with no certificate: enough for macOS to know the program again.
codesign --force --sign - "$APP" >/dev/null 2>&1 || echo "Not signed (codesign failed); macOS may ask again for access." >&2
echo "Built $APP"
