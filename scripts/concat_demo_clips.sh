#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/sim_defaults.sh"

exec "${ISAAC_PYTHON}" "${SCRIPT_DIR}/concat_demo_clips.py" "$@"
