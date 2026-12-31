#!/bin/bash
# Harbor verifier entrypoint for ClawHunt #22954 (SoftRaster).
set -euo pipefail

TESTS_DIR="${TESTS_DIR:-/tests}"
APP_DIR="${APP_DIR:-/app}"
LOG_DIR="${VERIFIER_LOG_DIR:-/logs/verifier}"
VERIFIER="$TESTS_DIR/verifier/run_verifier.py"
mkdir -p "$LOG_DIR"

export PYTHONDONTWRITEBYTECODE=1
export PYTHONIOENCODING=utf-8

echo "network_interfaces: $(ls /sys/class/net 2>/dev/null | tr '\n' ' ')"
echo "cpus: $(nproc)"

if [ ! -f "$VERIFIER" ]; then
  echo "verifier not found at $VERIFIER; writing reward 0" >&2
  echo 0 > "$LOG_DIR/reward.txt"
  exit 0
fi

set +e
python3 "$VERIFIER" --submission "$APP_DIR" --out "$LOG_DIR/rubric.json" --reward-dir "$LOG_DIR"
status=$?
set -e

if [ "$status" -ne 0 ] || [ ! -f "$LOG_DIR/reward.txt" ]; then
  echo "verifier did not complete cleanly (status=$status); writing reward 0" >&2
  echo 0 > "$LOG_DIR/reward.txt"
fi

echo "[clawhunt-22954] reward: $(cat "$LOG_DIR/reward.txt")"
