#!/usr/bin/env bash
# Fake kinematic cf2x drone in SimWorld (default: assets/robots/cf2x/cf2x.usd).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${PROJECT_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
DEFAULT_CF2X_USD="${PROJECT_ROOT}/assets/robots/cf2x/cf2x.usd"
DEFAULT_REMOTE_QUADCOPTER_USD=(
  "https://omniverse-content-production.s3-us-west-2.amazonaws.com/"
  "Assets/Isaac/5.1/Isaac/Robots/IsaacSim/Quadcopter/quadcopter.usd"
)

resolve_drone_usd_path() {
  local candidate
  for candidate in \
    "${CRAZYFLIE_USD_PATH:-}" \
    "${CF2X_USD_PATH:-}" \
    "${QUADCOPTER_USD_PATH:-}" \
    "${DEFAULT_CF2X_USD}" \
    "${HOME}/.cache/lc01/isaac_assets/Isaac/5.1/Isaac/Robots/IsaacSim/Quadcopter/quadcopter.usd"
  do
    if [[ -n "${candidate}" && -f "${candidate}" ]]; then
      printf '%s\n' "${candidate}"
      return 0
    fi
  done
  return 1
}

export CRAZYFLIE_PROPELLER_SPIN_RATE_RAD_S="${CRAZYFLIE_PROPELLER_SPIN_RATE_RAD_S:-12}"
export SCENE_USD="${SCENE_USD:-${PROJECT_ROOT}/assets/blocks/test_go.usd}"
export ROBOT_TYPE="${ROBOT_TYPE:-fake_drone}"
export ROBOT_NAME="${ROBOT_NAME:-${ROBOT_TYPE}_demo}"
export ENABLE_ROBOT="${ENABLE_ROBOT:-true}"
export SENSOR_PROFILE="${SENSOR_PROFILE:-follow_camera}"
export CHASE_CAMERA="${CHASE_CAMERA:-true}"
export WEATHER="${WEATHER:-sunny}"
export DAYTIME="${DAYTIME:-day}"
export WARMUP_FRAMES="${WARMUP_FRAMES:-30}"
export AUTO_PLAY="${AUTO_PLAY:-true}"
export AUTO_PLAY_MIN_FRAMES="${AUTO_PLAY_MIN_FRAMES:-600}"
export ENABLE_SCENE_PLACEMENT="${ENABLE_SCENE_PLACEMENT:-false}"
export ENABLE_DYNAMIC_AGENTS="${ENABLE_DYNAMIC_AGENTS:-false}"
export ENABLE_PATH_CAMERAS="${ENABLE_PATH_CAMERAS:-false}"
export CRAZYFLIE_ALLOW_REMOTE_USD="${CRAZYFLIE_ALLOW_REMOTE_USD:-false}"
export CRAZYFLIE_REFERENCE_SUBPATH="${CRAZYFLIE_REFERENCE_SUBPATH:-cf2x}"
export CRAZYFLIE_BODY_SUBPATH="${CRAZYFLIE_BODY_SUBPATH:-body}"

DRONE_USD_RESOLVED="$(resolve_drone_usd_path || true)"
if [[ -n "${DRONE_USD_RESOLVED}" ]]; then
  export CRAZYFLIE_USD_PATH="${DRONE_USD_RESOLVED}"
  export CRAZYFLIE_MASS="${CRAZYFLIE_MASS:-0.028}"
  echo "[INFO] Drone USD (local): ${CRAZYFLIE_USD_PATH}"
else
  export CRAZYFLIE_ALLOW_REMOTE_USD="${CRAZYFLIE_ALLOW_REMOTE_USD:-true}"
  export CRAZYFLIE_USD_REMOTE_URL="${CRAZYFLIE_USD_REMOTE_URL:-${DEFAULT_REMOTE_QUADCOPTER_USD[0]}${DEFAULT_REMOTE_QUADCOPTER_USD[1]}}"
  export CRAZYFLIE_REFERENCE_SUBPATH="${CRAZYFLIE_REFERENCE_SUBPATH:-quadcopter}"
  export CRAZYFLIE_BODY_SUBPATH="${CRAZYFLIE_BODY_SUBPATH:-chassis}"
  export CRAZYFLIE_MASS="${CRAZYFLIE_MASS:-1.0}"
  echo "[WARN] Local cf2x USD not found at ${DEFAULT_CF2X_USD}."
  echo "[INFO] Falling back to Omniverse quadcopter.usd:"
  echo "       ${CRAZYFLIE_USD_REMOTE_URL}"
fi
echo "[INFO] Fake drone controls: W/S forward/back, A/D strafe, Z/X up/down, Q/E yaw, Space hover-hold."
echo "[INFO] Fake drone altitude is unbounded by default; set FAKE_DRONE_MAX_HEIGHT to cap it."
echo "[INFO] Propeller spin rate: CRAZYFLIE_PROPELLER_SPIN_RATE_RAD_S=${CRAZYFLIE_PROPELLER_SPIN_RATE_RAD_S} (render-frame updates)."
echo "[INFO] Follow camera enabled by default via SENSOR_PROFILE=${SENSOR_PROFILE}."

exec "${PROJECT_ROOT}/scripts/run_sim.sh" \
  --skip-legacy-placeholder-areas true \
  --layout-backend legacy \
  "$@"
