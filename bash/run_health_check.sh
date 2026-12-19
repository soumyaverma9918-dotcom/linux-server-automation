#!/usr/bin/env bash
# run_health_check.sh - Run server_health.py, save timestamped reports, and prune old ones.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
PYTHON_SCRIPT="${PROJECT_DIR}/python/server_health.py"
CONFIG_FILE="${PROJECT_DIR}/config/thresholds.json"
REPORT_DIR="${PROJECT_DIR}/reports"
KEEP_REPORTS=20
LOG_FILE=""
EXTRA_ARGS=()

usage() {
  cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Run the Python server health monitor, save text and JSON reports,
and retain only the most recent reports.

Options:
  --report-dir DIR   Directory for saved reports (default: ${REPORT_DIR})
  --config FILE      Path to thresholds JSON config (default: ${CONFIG_FILE})
  --log-file FILE    Scan a specific log file (passed to server_health.py)
  --keep N           Number of latest report pairs to keep (default: ${KEEP_REPORTS})
  -h, --help         Show this help message and exit
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --report-dir) REPORT_DIR="$2"; shift 2 ;;
    --config)     CONFIG_FILE="$2"; shift 2 ;;
    --log-file)   LOG_FILE="$2"; shift 2 ;;
    --keep)       KEEP_REPORTS="$2"; shift 2 ;;
    -h|--help)    usage; exit 0 ;;
    *)            echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

# Pick a working Python 3 interpreter (skipping the Windows Microsoft Store stub).
detect_python() {
  for candidate in python3 py python; do
    if command -v "${candidate}" >/dev/null 2>&1 && "${candidate}" --version >/dev/null 2>&1; then
      echo "${candidate}"
      return 0
    fi
  done
  echo "Error: Python 3 is not installed or not in PATH." >&2
  exit 1
}

PYTHON_BIN="$(detect_python)"
mkdir -p "${REPORT_DIR}"

if [[ -n "${CONFIG_FILE}" && -f "${CONFIG_FILE}" ]]; then
  EXTRA_ARGS+=(--config "${CONFIG_FILE}")
fi
if [[ -n "${LOG_FILE}" ]]; then
  EXTRA_ARGS+=(--log-file "${LOG_FILE}")
fi

TIMESTAMP="$(date -u +"%Y%m%d_%H%M%S")"
TXT_REPORT="${REPORT_DIR}/health_${TIMESTAMP}.txt"
JSON_REPORT="${REPORT_DIR}/health_${TIMESTAMP}.json"

# Capture monitoring exit code without aborting set -e (0=OK, 1=WARNING, 2=CRITICAL).
set +e
"${PYTHON_BIN}" "${PYTHON_SCRIPT}" "${EXTRA_ARGS[@]}" --output "${TXT_REPORT}"
HEALTH_EXIT=$?
"${PYTHON_BIN}" "${PYTHON_SCRIPT}" "${EXTRA_ARGS[@]}" --json --output "${JSON_REPORT}" >/dev/null
set -e

echo "Saved text report : ${TXT_REPORT}"
echo "Saved JSON report : ${JSON_REPORT}"

case "${HEALTH_EXIT}" in
  0) echo "Overall status    : OK" ;;
  1) echo "Overall status    : WARNING (review recommended)" ;;
  2) echo "Overall status    : CRITICAL (immediate attention required)" ;;
  *) echo "Overall status    : UNKNOWN (exit code ${HEALTH_EXIT})" ;;
esac

# Prune older reports beyond KEEP_REPORTS per extension.
prune_reports() {
  local pattern="$1"
  mapfile -t files < <(ls -1t "${REPORT_DIR}"/${pattern} 2>/dev/null || true)
  if (( ${#files[@]} > KEEP_REPORTS )); then
    for old_file in "${files[@]:${KEEP_REPORTS}}"; do
      rm -f "${old_file}"
      echo "Pruned old report : ${old_file}"
    done
  fi
}

prune_reports "health_*.txt"
prune_reports "health_*.json"

exit "${HEALTH_EXIT}"
