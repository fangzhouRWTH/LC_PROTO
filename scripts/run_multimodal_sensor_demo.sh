#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${PROJECT_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"

export SCENE_USD="${SCENE_USD:-${PROJECT_ROOT}/assets/sensor_test/multimodal_sensor_test.usda}"
export ROBOT_TYPE="${ROBOT_TYPE:-none}"
export ROBOT_NAME="${ROBOT_NAME:-sensor_demo}"
export AUTO_PLAY="${AUTO_PLAY:-true}"
export AUTO_PLAY_MIN_FRAMES="${AUTO_PLAY_MIN_FRAMES:-600}"
export ENABLE_DYNAMIC_AGENTS="${ENABLE_DYNAMIC_AGENTS:-false}"
export ENABLE_PATH_CAMERAS="${ENABLE_PATH_CAMERAS:-false}"
export WEATHER="${WEATHER:-sunny}"
export SENSOR_PROFILE="${SENSOR_PROFILE:-multimodal_demo}"
export ACTIVE_SENSOR="${ACTIVE_SENSOR:-multimodal_view}"
export SENSOR_DIAGNOSTICS="${SENSOR_DIAGNOSTICS:-true}"
export SENSOR_DIAGNOSTICS_INTERVAL_S="${SENSOR_DIAGNOSTICS_INTERVAL_S:-1.0}"
export SENSOR_DEBUG_OUTPUT_DIR="${SENSOR_DEBUG_OUTPUT_DIR:-${PROJECT_ROOT}/outputs/sensor_test}"
export SENSOR_DEBUG_INTERVAL_S="${SENSOR_DEBUG_INTERVAL_S:-1.0}"
if [[ "${SENSOR_RECORD_LIDAR:-false}" == "true" ]]; then
  export ENABLE_MOTION_BVH="${ENABLE_MOTION_BVH:-true}"
  LIDAR_STATUS="background capture enabled"
else
  export ENABLE_MOTION_BVH="${ENABLE_MOTION_BVH:-false}"
  LIDAR_STATUS="available; set SENSOR_RECORD_LIDAR=true to capture"
fi

echo "[INFO] Multimodal sensor test scene: ${SCENE_USD}"
echo "[INFO] Preview output: ${SENSOR_DEBUG_OUTPUT_DIR}"
echo "[INFO] Sensors: synchronized camera modalities + native RTX LiDAR (${LIDAR_STATUS})"
echo "[INFO] Mosaic layout: RGB | Depth / Normals | Semantic / Point cloud | Info"

exec "${SCRIPT_DIR}/run_sim.sh" "$@"
