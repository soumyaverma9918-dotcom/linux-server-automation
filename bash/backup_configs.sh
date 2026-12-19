#!/usr/bin/env bash
# backup_configs.sh - Archive configuration/data files with SHA-256 checksum and retention.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

SOURCE_DIR="${PROJECT_DIR}/config"
DEST_DIR="${PROJECT_DIR}/backups"
KEEP_BACKUPS=7
DRY_RUN=false

usage() {
  cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Create a timestamped .tar.gz backup archive of SOURCE_DIR inside DEST_DIR,
generate a SHA-256 checksum file, and keep only the latest KEEP_BACKUPS archives.

Options:
  --source DIR    Source directory to back up (default: ${SOURCE_DIR})
  --dest DIR      Destination directory for backups (default: ${DEST_DIR})
  --keep N        Number of latest backups to retain (default: ${KEEP_BACKUPS})
  --dry-run       Preview archive creation without writing files
  -h, --help      Show this help message and exit
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --source)  SOURCE_DIR="$2"; shift 2 ;;
    --dest)    DEST_DIR="$2"; shift 2 ;;
    --keep)    KEEP_BACKUPS="$2"; shift 2 ;;
    --dry-run) DRY_RUN=true; shift ;;
    -h|--help) usage; exit 0 ;;
    *)         echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ ! -d "${SOURCE_DIR}" ]]; then
  echo "Error: Source directory not found: ${SOURCE_DIR}" >&2
  exit 1
fi

TIMESTAMP="$(date -u +"%Y%m%d_%H%M%S")"
BASE_NAME="$(basename "${SOURCE_DIR}")"
ARCHIVE_PATH="${DEST_DIR}/${BASE_NAME}_backup_${TIMESTAMP}.tar.gz"
CHECKSUM_PATH="${ARCHIVE_PATH}.sha256"

echo "=== Config Backup ==="
echo "Source      : ${SOURCE_DIR}"
echo "Destination : ${DEST_DIR}"
echo "Archive     : ${ARCHIVE_PATH}"
echo "Retention   : keep latest ${KEEP_BACKUPS}"
echo "Dry run     : ${DRY_RUN}"

if [[ "${DRY_RUN}" == true ]]; then
  echo "[DRY-RUN] Would create archive: ${ARCHIVE_PATH}"
  echo "[DRY-RUN] Would prune backups older than latest ${KEEP_BACKUPS}"
  exit 0
fi

mkdir -p "${DEST_DIR}"
tar -czf "${ARCHIVE_PATH}" -C "$(dirname "${SOURCE_DIR}")" "${BASE_NAME}"
echo "Created archive : ${ARCHIVE_PATH}"

if command -v sha256sum >/dev/null 2>&1; then
  sha256sum "${ARCHIVE_PATH}" > "${CHECKSUM_PATH}"
  echo "Saved checksum  : ${CHECKSUM_PATH}"
fi

# Retain only the newest KEEP_BACKUPS archives.
mapfile -t archives < <(ls -1t "${DEST_DIR}/${BASE_NAME}_backup_"*.tar.gz 2>/dev/null || true)
if (( ${#archives[@]} > KEEP_BACKUPS )); then
  for old_archive in "${archives[@]:${KEEP_BACKUPS}}"; do
    rm -f "${old_archive}" "${old_archive}.sha256"
    echo "Pruned old backup: ${old_archive}"
  done
fi

echo "Backup completed successfully."
