#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/sim_defaults.sh"

export PYTHONPATH="${PROJECT_ROOT}/src/simworld${PYTHONPATH:+:${PYTHONPATH}}"
exec "${ISAAC_PYTHON}" "${SCRIPT_DIR}/compose_demo_sensor_clip.py" "$@"
