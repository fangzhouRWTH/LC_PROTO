#!/usr/bin/env bash
# Back-compat wrapper for assets/blocks/test_go.usd Go2 smoke tests.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export ROBOT_TYPE="${ROBOT_TYPE:-go2}"
exec "${SCRIPT_DIR}/run_test_go.sh" "$@"
