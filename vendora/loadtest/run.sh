#!/usr/bin/env bash
# Convenience wrapper around the k6 suite.
#
#   ./loadtest/run.sh                 # smoke against localhost:8000
#   ./loadtest/run.sh rps             # capacity ramp
#   SCENARIO=vu ./loadtest/run.sh     # virtual-user ramp
#
# Any k6 environment variable can be passed through the environment.
set -euo pipefail

cd "$(dirname "$0")/.."   # repo root (vendora/)

SCENARIO="${1:-${SCENARIO:-smoke}}"
export SCENARIO

SUMMARY_DIR="${SUMMARY_DIR:-loadtest/results}"
export SUMMARY_DIR
mkdir -p "$SUMMARY_DIR"

if ! command -v k6 >/dev/null 2>&1; then
  echo "k6 not found. Install it (see loadtest/README.md) or run via Docker:" >&2
  echo "  docker run --rm -i --network host -v \"\$PWD:/src\" -w /src grafana/k6 run loadtest/k6/loadtest.js" >&2
  exit 1
fi

echo "[loadtest] scenario : $SCENARIO"
echo "[loadtest] target   : ${TARGET_URL:-http://localhost:8000}"
echo "[loadtest] reports  : $SUMMARY_DIR/"
echo

k6 run --quiet loadtest/k6/loadtest.js
