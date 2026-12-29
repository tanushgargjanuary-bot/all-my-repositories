#!/usr/bin/env bash
set -Eeuo pipefail

# Pterodactyl cron command: bash /home/container/scripts/cron-maintenance.sh
#
# Safety: SERVER_ROOT and LOG_DIR are canonicalized before the containment check,
# so LOG_DIR="$SERVER_ROOT/../../etc" can no longer pass as an "inside" path
# (issue #44).
command -v realpath >/dev/null || { echo "realpath is required" >&2; exit 1; }

RAW_ROOT="${SERVER_ROOT:-/home/container}"
if [[ ! -d "$RAW_ROOT" ]]; then
  echo "Server root not found: $RAW_ROOT" >&2
  exit 1
fi
ROOT="$(realpath -e -- "$RAW_ROOT")"

RAW_LOG_DIR="${LOG_DIR:-$ROOT/logs}"
# -m: LOG_DIR may not exist yet on a fresh container; still resolve ".." segments.
LOG_DIR="$(realpath -m -- "$RAW_LOG_DIR")"

if [[ "$LOG_DIR" == "$ROOT" ]]; then
  echo "Refusing to treat SERVER_ROOT itself as LOG_DIR: $LOG_DIR" >&2
  exit 1
fi
case "$LOG_DIR/" in
  "$ROOT"/*) ;;
  *) echo "Refusing to operate outside SERVER_ROOT: $LOG_DIR" >&2; exit 1 ;;
esac

command -v flock >/dev/null || { echo "flock is required" >&2; exit 1; }
exec 9>"$ROOT/.cleanup.lock"
flock -n 9 || { echo "Maintenance already running."; exit 0; }

# Keep the active log. Purge very old logs before compression so gzip does not
# refresh their mtime and accidentally extend retention. Only log files are
# matched: this must never delete playerdata, configs or backups that happen to
# sit under LOG_DIR.
if [[ -d "$LOG_DIR" ]]; then
  find "$LOG_DIR" -type f \( -name '*.log' -o -name '*.log.gz' \) \
    ! -name 'latest.log' -mmin +7200 -print -delete
  find "$LOG_DIR" -type f -name '*.log' ! -name 'latest.log' -mmin +1440 -print0 |
    while IFS= read -r -d '' file; do
      gzip -f -- "$file"
    done
  find "$LOG_DIR" -mindepth 1 -type d -empty -exec rmdir -- {} +
fi

# Never prune backups from the routine cron job. Run backup-encrypted.sh during
# a clean shutdown; that script prunes only after a new encrypted backup exists.
echo "Log maintenance complete. Backup retention is handled by backup-encrypted.sh."
