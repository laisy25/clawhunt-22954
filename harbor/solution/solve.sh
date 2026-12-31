#!/bin/bash
# Reference solution entrypoint (Harbor oracle agent).
set -euo pipefail

SOLUTION_DIR="${SOLUTION_DIR:-/solution}"
APP_DIR="${APP_DIR:-/app}"

cp "$SOLUTION_DIR/src/raster.cpp" "$APP_DIR/src/raster.cpp"
cp "$SOLUTION_DIR/tests/test_optimized.py" "$APP_DIR/tests/test_optimized.py"
make -C "$APP_DIR" clean >/dev/null 2>&1 || true
make -C "$APP_DIR"

echo "SoftRaster reference solution applied to $APP_DIR"
