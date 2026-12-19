#!/usr/bin/env bash
# setup_cron.sh - Preview or install cron jobs for automated server maintenance.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
MODE="print"
MARKER="# linux-server-automation"

usage() {
  cat <<EOF
Usage: $(basename "$0") [--print | --install]

Generate crontab entries for:
  - Server health check every 15 minutes
  - Daily log cleanup at 02:00
  - Daily config backup at 03:00

Options:
  --print      Print the crontab entries without modifying cron (default)
  --install    Install the entries into the current user's crontab (Linux)
  -h, --help   Show this help message and exit
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --print)   MODE="print"; shift ;;
    --install) MODE="install"; shift ;;
    -h|--help) usage; exit 0 ;;
    *)         echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

CRON_ENTRIES="$(cat <<EOF
${MARKER} (start)
*/15 * * * * ${PROJECT_DIR}/bash/run_health_check.sh >> ${PROJECT_DIR}/reports/cron_health.log 2>&1
0 2 * * * ${PROJECT_DIR}/bash/cleanup_logs.sh --dir /var/log --compress-days 7 --delete-days 30 >> ${PROJECT_DIR}/reports/cron_cleanup.log 2>&1
0 3 * * * ${PROJECT_DIR}/bash/backup_configs.sh --source ${PROJECT_DIR}/config --dest ${PROJECT_DIR}/backups --keep 7 >> ${PROJECT_DIR}/reports/cron_backup.log 2>&1
${MARKER} (end)
EOF
)"

if [[ "${MODE}" == "print" ]]; then
  echo "Suggested crontab entries:"
  echo
  echo "${CRON_ENTRIES}"
  echo
  echo "To install on Linux, run: bash ${SCRIPT_DIR}/setup_cron.sh --install"
  exit 0
fi

if ! command -v crontab >/dev/null 2>&1; then
  echo "Error: 'crontab' command not found. Run this on a Linux server with cron installed." >&2
  exit 1
fi

EXISTING="$(crontab -l 2>/dev/null || true)"
# Remove any previously installed block before appending the refreshed block.
CLEANED="$(printf "%s\n" "${EXISTING}" | sed "/${MARKER} (start)/,/${MARKER} (end)/d")"

{
  [[ -n "${CLEANED}" ]] && printf "%s\n" "${CLEANED}"
  printf "%s\n" "${CRON_ENTRIES}"
} | crontab -

echo "Cron jobs installed successfully. Verify with: crontab -l"
