#!/usr/bin/env bash
# cleanup_logs.sh - Compress old .log files and delete expired archives.

set -euo pipefail

LOG_DIR="/var/log"
COMPRESS_DAYS=7
DELETE_DAYS=30
DRY_RUN=false

usage() {
  cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Compress .log files older than COMPRESS_DAYS with gzip and delete
.gz archives older than DELETE_DAYS.

Options:
  --dir DIR            Target log directory (default: ${LOG_DIR})
  --compress-days N    Compress .log files older than N days (default: ${COMPRESS_DAYS})
  --delete-days N      Delete .gz archives older than N days (default: ${DELETE_DAYS})
  --dry-run            Preview actions without modifying any files
  -h, --help           Show this help message and exit
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dir)           LOG_DIR="$2"; shift 2 ;;
    --compress-days) COMPRESS_DAYS="$2"; shift 2 ;;
    --delete-days)   DELETE_DAYS="$2"; shift 2 ;;
    --dry-run)       DRY_RUN=true; shift ;;
    -h|--help)       usage; exit 0 ;;
    *)               echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ ! -d "${LOG_DIR}" ]]; then
  echo "Error: Directory not found: ${LOG_DIR}" >&2
  exit 1
fi

echo "=== Log Cleanup ==="
echo "Directory     : ${LOG_DIR}"
echo "Compress after: ${COMPRESS_DAYS} days"
echo "Delete after  : ${DELETE_DAYS} days"
echo "Dry run       : ${DRY_RUN}"

COMPRESSED_COUNT=0
DELETED_COUNT=0

# Compress old plain-text log files.
while IFS= read -r -d '' file; do
  if [[ "${DRY_RUN}" == true ]]; then
    echo "[DRY-RUN] Would compress: ${file}"
  else
    gzip -f "${file}"
    echo "Compressed: ${file} -> ${file}.gz"
  fi
  COMPRESSED_COUNT=$((COMPRESSED_COUNT + 1))
done < <(find "${LOG_DIR}" -type f -name "*.log" -mtime "+${COMPRESS_DAYS}" -print0 2>/dev/null || true)

# Delete expired compressed archives.
while IFS= read -r -d '' archive; do
  if [[ "${DRY_RUN}" == true ]]; then
    echo "[DRY-RUN] Would delete: ${archive}"
  else
    rm -f "${archive}"
    echo "Deleted: ${archive}"
  fi
  DELETED_COUNT=$((DELETED_COUNT + 1))
done < <(find "${LOG_DIR}" -type f -name "*.gz" -mtime "+${DELETE_DAYS}" -print0 2>/dev/null || true)

echo "Summary: ${COMPRESSED_COUNT} file(s) compressed, ${DELETED_COUNT} archive(s) deleted."
