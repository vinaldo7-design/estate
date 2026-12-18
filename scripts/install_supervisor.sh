#!/usr/bin/env bash
# Install the restart supervisor as a launchd agent (decision 0072).
#
# This changes your Mac's settings: it adds a LaunchAgent that starts at log-in
# and keeps the dashboard running. Nothing runs this script for you. Stop any
# dashboard you started by hand first: the supervisor starts its own.
#
#   bash scripts/install_supervisor.sh            show what it would do, change nothing
#   bash scripts/install_supervisor.sh --yes      install and load it
#   bash scripts/install_supervisor.sh --remove   unload and delete it
#   bash scripts/install_supervisor.sh --launcher --yes
#                                                 the same, started through Alfred.app, so
#                                                 Full Disk Access goes to Alfred and not to
#                                                 Python (decision 0171; build it first with
#                                                 bash scripts/build_launcher.sh)
#
# To ask for a restart once it runs:  echo "why" > ~/.estate/run/restart-request
set -euo pipefail

LABEL="com.estate.supervisor"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
# ~/.estate, or ~/.alfred while the data still lives under the old name
# (the same rule as estate/config.py resolve_home).
DEFAULT_HOME="$HOME/.estate"
if [ ! -f "$HOME/.estate/state.db" ] && [ -f "$HOME/.alfred/state.db" ]; then
  DEFAULT_HOME="$HOME/.alfred"
fi
HOME_DIR="${ESTATE_HOME:-$DEFAULT_HOME}"
PYTHON="$REPO/.venv/bin/python"
TARGET="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"
LAUNCHER=""
if [ "${1:-}" = "--launcher" ]; then
  LAUNCHER="$HOME_DIR/app/Alfred.app/Contents/MacOS/Alfred"
  shift
fi

case "${1:-}" in
  --remove)
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
    rm -f "$TARGET"
    echo "Removed $TARGET. The dashboard it ran has stopped."
    exit 0 ;;
  --yes) ;;
  "")
    echo "Would write $TARGET"
    echo "  python: $PYTHON"
    echo "  repo:   $REPO"
    echo "  home:   $HOME_DIR"
    [ -z "$LAUNCHER" ] || echo "  started through: $LAUNCHER"
    echo "and load it into $DOMAIN. Run again with --yes to do it."
    exit 0 ;;
  *) echo "Unknown option: $1" >&2; exit 2 ;;
esac

[ -x "$PYTHON" ] || { echo "No $PYTHON: run 'make install' first." >&2; exit 1; }
# checked before anything is written, so a missing app leaves the installed agent as it was
if [ -n "$LAUNCHER" ] && [ ! -x "$LAUNCHER" ]; then
  echo "No $LAUNCHER: run 'bash scripts/build_launcher.sh' first." >&2; exit 1
fi
mkdir -p "$HOME_DIR/logs" "$HOME_DIR/run" "$(dirname "$TARGET")"
sed -e "s#__PYTHON__#$PYTHON#g" -e "s#__REPO__#$REPO#g" -e "s#__HOME__#$HOME_DIR#g" \
  "$REPO/scripts/launchd/$LABEL.plist" > "$TARGET"
[ -z "$LAUNCHER" ] || plutil -insert ProgramArguments.0 -string "$LAUNCHER" "$TARGET"
plutil -lint "$TARGET"
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$TARGET"
echo "Loaded $LABEL. Its log: $HOME_DIR/logs/supervisor.jsonl"
