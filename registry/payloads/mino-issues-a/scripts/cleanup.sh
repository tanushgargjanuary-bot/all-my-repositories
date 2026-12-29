#!/usr/bin/env bash
set -Eeuo pipefail

# Canonicalize paths before doing anything destructive (issue #44). A relative or
# ".."-laden SERVER_ROOT must not be able to point this script at /etc.
command -v realpath >/dev/null || { echo "realpath is required" >&2; exit 1; }
RAW_ROOT="${SERVER_ROOT:-$(pwd)}"
[[ -d "$RAW_ROOT" ]] || { echo "Server root not found: $RAW_ROOT" >&2; exit 1; }
ROOT="$(realpath -e -- "$RAW_ROOT")"
LOG_DIR="$(realpath -m -- "$ROOT/logs")"
KEEP_DAYS="${LOG_KEEP_DAYS:-3}"
LOCK_FILE="$ROOT/.cleanup.lock"

case "$LOG_DIR/" in
  "$ROOT"/*) ;;
  *) echo "Refusing to operate outside SERVER_ROOT: $LOG_DIR" >&2; exit 1 ;;
esac
[[ "$KEEP_DAYS" =~ ^[0-9]+$ ]] || { echo "LOG_KEEP_DAYS must be a whole number: $KEEP_DAYS" >&2; exit 1; }

command -v flock >/dev/null || { echo "flock is required" >&2; exit 1; }
exec 9>"$LOCK_FILE"
flock -n 9 || { echo "Cleanup already running"; exit 0; }

# Only rotated logs are eligible. latest.log is the live file being written by the
# server, and plain .txt files are not ours to delete (issue #44).
if [[ -d "$LOG_DIR" ]]; then
  find "$LOG_DIR" -type f \( -name '*.log' -o -name '*.log.gz' \) \
    ! -name 'latest.log' -mtime "+$KEEP_DAYS" -print -delete
fi

# Never delete playerdata or AuthMe accounts here.
# Run gzip/VACUUM only after a verified shutdown and a successful backup.
if [[ "${SERVER_STOPPED:-false}" == "true" && -f "$ROOT/server.log" ]]; then
  gzip -f "$ROOT/server.log"
fi
echo "Cleanup complete. SQLite maintenance is a separate offline, backed-up operation."
