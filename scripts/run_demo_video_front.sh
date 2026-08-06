#!/usr/bin/env bash
# Minimal, reproducible launcher for the front half of the demo video.
# This intentionally reuses the existing Tencent scene runtime instead of
# introducing a second simulation pipeline.
set -euo pipefail

# Isaac can otherwise buffer the final application logs when a short capture
# exits quickly, making a successful run look like a silent crash.
export PYTHONUNBUFFERED="${PYTHONUNBUFFERED:-1}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${PROJECT_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
source "${SCRIPT_DIR}/sim_path_helpers.sh"

SCENE_USD="${DEMO_VIDEO_SCENE_USD:-${PROJECT_ROOT}/assets/blocks/0/all.usdc}"
PLACEMENT_PLAN="${DEMO_VIDEO_PLACEMENT_PLAN:-${PROJECT_ROOT}/outputs/area_placement/all/placement_output.json}"
DYNAMIC_ROUTES_JSON="${DEMO_VIDEO_DYNAMIC_ROUTES_JSON:-${PROJECT_ROOT}/configs/demo_agents/generated/all/0_people_2_dynamic_routes.json}"
PEOPLE_SCENARIO="${DEMO_VIDEO_PEOPLE_SCENARIO:-people_2}"
WEATHER_PRESET="${DEMO_VIDEO_WEATHER:-sunny}"
DAYTIME_PRESET="${DEMO_VIDEO_DAYTIME:-noon}"

check_only=false
record_sensor_check=false
record_establishing_shot=false
record_robot_shot=false
forward_args=()
for arg in "$@"; do
  case "${arg}" in
    --check-only)
      check_only=true
      ;;
    --record-sensor-check)
      record_sensor_check=true
      ;;
    --record-establishing-shot)
      record_establishing_shot=true
      ;;
    --record-robot-shot)
      record_robot_shot=true
      ;;
    -h|--help)
      echo "Usage: scripts/run_demo_video_front.sh [--check-only] [--record-sensor-check|--record-establishing-shot|--record-robot-shot] [runtime args...]"
      echo
      echo "Environment overrides:"
      echo "  DEMO_VIDEO_SCENE_USD"
      echo "  DEMO_VIDEO_PLACEMENT_PLAN"
      echo "  DEMO_VIDEO_DYNAMIC_ROUTES_JSON"
      echo "  DEMO_VIDEO_PEOPLE_SCENARIO"
      echo "  DEMO_VIDEO_WEATHER"
      echo "  DEMO_VIDEO_DAYTIME"
      echo "  DEMO_VIDEO_SKY_EXPOSURE"
      echo "  DEMO_VIDEO_CAMERA_SHOT_TIMELINE"
      exit 0
      ;;
    *)
      forward_args+=("${arg}")
      ;;
  esac
done

recording_mode_count=0
for recording_mode in \
  "${record_sensor_check}" \
  "${record_establishing_shot}" \
  "${record_robot_shot}"
do
  if [[ "${recording_mode}" == "true" ]]; then
    recording_mode_count=$((recording_mode_count + 1))
  fi
done
if [[ "${recording_mode_count}" -gt 1 ]]; then
  echo "[ERROR] Select only one recording mode." >&2
  exit 2
fi

if [[ "${record_establishing_shot}" == "true" ]]; then
  ROBOT_TYPE_PRESET=none
elif [[ "${record_robot_shot}" == "true" ]]; then
  ROBOT_TYPE_PRESET=go2
else
  ROBOT_TYPE_PRESET="${DEMO_VIDEO_ROBOT_TYPE:-go2}"
fi

preflight_errors=0

require_file() {
  local label="$1"
  local path="$2"
  if [[ -f "${path}" ]]; then
    echo "[OK] ${label}: ${path}"
  else
    echo "[ERROR] ${label} not found: ${path}" >&2
    preflight_errors=$((preflight_errors + 1))
  fi
}

require_file "Scene USD" "${SCENE_USD}"
require_file "Placement plan" "${PLACEMENT_PLAN}"
require_file "Dynamic routes" "${DYNAMIC_ROUTES_JSON}"
if [[ "${record_establishing_shot}" == "true" ]]; then
  require_file \
    "Camera shot timeline" \
    "${DEMO_VIDEO_CAMERA_SHOT_TIMELINE:-${PROJECT_ROOT}/configs/demo_video/all_usdc_establishing_camera.json}"
fi
if [[ "${record_sensor_check}" == "true" ]]; then
  require_file \
    "Go2 sensor-check timeline" \
    "${ROBOT_COMMAND_TIMELINE_JSON:-${PROJECT_ROOT}/configs/demo_video/go2_sensor_check_commands.json}"
fi
if [[ "${record_robot_shot}" == "true" ]]; then
  require_file \
    "Go2 take timeline" \
    "${ROBOT_COMMAND_TIMELINE_JSON:-${PROJECT_ROOT}/configs/demo_video/go2_demo_take_commands.json}"
fi
if [[ "${ROBOT_TYPE_PRESET}" == "go2" ]]; then
  require_file "Go2 environment config" "${PROJECT_ROOT}/unitreego/env.yaml"
  require_file "Go2 policy checkpoint" "${PROJECT_ROOT}/unitreego/model_5300.pt"
fi

LOCAL_ISAAC_ASSET_ROOT="${LOCAL_ISAAC_ASSET_ROOT:-${HOME}/isaacsim_assets/Assets/Isaac/5.1}"
if [[ "${ROBOT_TYPE_PRESET}" == "go2" ]]; then
  if GO2_USD_RESOLVED="$(sim_resolve_go2_usd_path)"; then
    echo "[OK] Go2 USD: ${GO2_USD_RESOLVED}"
  else
    echo "[ERROR] Go2 USD not found. Set GO2_USD_PATH." >&2
    preflight_errors=$((preflight_errors + 1))
  fi
fi

if ISAAC_ASSET_ROOT_RESOLVED="$(sim_resolve_isaac_asset_root)"; then
  echo "[OK] Isaac asset root: ${ISAAC_ASSET_ROOT_RESOLVED}"
else
  echo "[ERROR] Isaac People asset root not found. Set ISAAC_ASSET_ROOT." >&2
  preflight_errors=$((preflight_errors + 1))
fi

if VEHICLE_ASSET_RESOLVED="$(sim_resolve_local_vehicle_asset_path)"; then
  echo "[OK] Vehicle asset: ${VEHICLE_ASSET_RESOLVED}"
else
  echo "[WARN] No local vehicle asset found; the existing launcher may use its remote fallback."
fi

if [[ "${preflight_errors}" -ne 0 ]]; then
  echo "[ERROR] Demo video preflight failed with ${preflight_errors} error(s)." >&2
  exit 2
fi

echo
echo "========== Demo Video Front Baseline =========="
echo "Scene:             ${SCENE_USD}"
echo "Robot:             ${ROBOT_TYPE_PRESET}"
echo "People scenario:   ${PEOPLE_SCENARIO}"
echo "Weather/daytime:   ${WEATHER_PRESET}/${DAYTIME_PRESET}"
echo "Sensor rig:        RGB/depth/normal camera + optional native RTX LiDAR"
echo "Placement plan:    ${PLACEMENT_PLAN}"
echo "Dynamic routes:    ${DYNAMIC_ROUTES_JSON}"
if [[ "${record_sensor_check}" == "true" ]]; then
  echo "Capture:           synchronized RGB/depth/normal + RTX LiDAR sensor check"
elif [[ "${record_establishing_shot}" == "true" ]]; then
  echo "Capture:           high-to-low establishing camera shot"
elif [[ "${record_robot_shot}" == "true" ]]; then
  echo "Capture:           five-second Go2 onboard motion shot"
fi
echo "================================================"

if [[ "${check_only}" == "true" ]]; then
  echo "[OK] Preflight only; Isaac Sim was not started."
  exit 0
fi

export SCENE_USD
if [[ "${ROBOT_TYPE_PRESET}" == "none" ]]; then
  export ENABLE_ROBOT=false
else
  export ENABLE_ROBOT=true
fi
export ROBOT_TYPE="${ROBOT_TYPE_PRESET}"
export ROBOT_NAME="${ROBOT_NAME:-${ROBOT_TYPE_PRESET}_demo_video}"
if [[ -n "${GO2_USD_RESOLVED:-}" ]]; then
  export GO2_USD_PATH="${GO2_USD_RESOLVED}"
fi
export UNITREEGO_DIR="${UNITREEGO_DIR:-${PROJECT_ROOT}/unitreego}"
export ISAAC_ASSET_ROOT="${ISAAC_ASSET_ROOT:-${ISAAC_ASSET_ROOT_RESOLVED}}"
export LOCAL_ISAAC_ASSET_ROOT
export DYNAMIC_ROUTES_JSON
export DEMO_PEOPLE_SCENARIO="${PEOPLE_SCENARIO}"
export DEMO_REGENERATE_ROUTES=false
export WEATHER="${WEATHER_PRESET}"
export DAYTIME="${DAYTIME_PRESET}"
export SKY_EXPOSURE="${SKY_EXPOSURE:-${DEMO_VIDEO_SKY_EXPOSURE:-2.0}}"
export SENSOR_PROFILE=multimodal
export ACTIVE_SENSOR=multimodal_view
export SENSOR_DIAGNOSTICS="${SENSOR_DIAGNOSTICS:-true}"
export SENSOR_DIAGNOSTICS_INTERVAL_S="${SENSOR_DIAGNOSTICS_INTERVAL_S:-2.0}"
export ENABLE_PATH_CAMERAS=false
export AUTO_PLAY=true
export AUTO_PLAY_MIN_FRAMES="${AUTO_PLAY_MIN_FRAMES:-300}"

if [[ "${record_sensor_check}" == "true" ]]; then
  export SENSOR_RECORD_OUTPUT_DIR="${SENSOR_RECORD_OUTPUT_DIR:-${PROJECT_ROOT}/outputs/demo_video/front_sensor_check}"
  export SENSOR_RECORD_FPS="${SENSOR_RECORD_FPS:-25}"
  export SENSOR_RECORD_MAX_FRAMES="${SENSOR_RECORD_MAX_FRAMES:-50}"
  export SENSOR_RECORD_START_TIME_S="${SENSOR_RECORD_START_TIME_S:-3.0}"
  export SENSOR_RECORD_LIDAR="${SENSOR_RECORD_LIDAR:-true}"
  export ROBOT_COMMAND_TIMELINE_JSON="${ROBOT_COMMAND_TIMELINE_JSON:-${PROJECT_ROOT}/configs/demo_video/go2_sensor_check_commands.json}"
  echo "[INFO] Sensor check output: ${SENSOR_RECORD_OUTPUT_DIR}"
  echo "[INFO] Sensor capture starts at simulation time: ${SENSOR_RECORD_START_TIME_S}s"
  echo "[INFO] Go2 command timeline: ${ROBOT_COMMAND_TIMELINE_JSON}"
fi

if [[ "${record_robot_shot}" == "true" ]]; then
  export SENSOR_RECORD_OUTPUT_DIR="${SENSOR_RECORD_OUTPUT_DIR:-${PROJECT_ROOT}/outputs/demo_video/front_robot_shot}"
  export SENSOR_RECORD_FPS="${SENSOR_RECORD_FPS:-25}"
  export SENSOR_RECORD_MAX_FRAMES="${SENSOR_RECORD_MAX_FRAMES:-125}"
  export SENSOR_RECORD_START_TIME_S="${SENSOR_RECORD_START_TIME_S:-3.0}"
  export SENSOR_RECORD_LIDAR="${SENSOR_RECORD_LIDAR:-false}"
  export ROBOT_COMMAND_TIMELINE_JSON="${ROBOT_COMMAND_TIMELINE_JSON:-${PROJECT_ROOT}/configs/demo_video/go2_demo_take_commands.json}"
  echo "[INFO] Robot shot output: ${SENSOR_RECORD_OUTPUT_DIR}"
  echo "[INFO] Go2 take timeline: ${ROBOT_COMMAND_TIMELINE_JSON}"
fi

if [[ "${record_establishing_shot}" == "true" ]]; then
  export ROBOT_COMMAND_TIMELINE_JSON=""
  export SENSOR_RECORD_OUTPUT_DIR="${SENSOR_RECORD_OUTPUT_DIR:-${PROJECT_ROOT}/outputs/demo_video/front_establishing_shot}"
  export SENSOR_RECORD_FPS="${SENSOR_RECORD_FPS:-25}"
  export SENSOR_RECORD_MAX_FRAMES="${SENSOR_RECORD_MAX_FRAMES:-125}"
  export SENSOR_RECORD_START_TIME_S="${SENSOR_RECORD_START_TIME_S:-0.5}"
  export SENSOR_RECORD_LIDAR="${SENSOR_RECORD_LIDAR:-false}"
  export CAMERA_SHOT_TIMELINE_JSON="${DEMO_VIDEO_CAMERA_SHOT_TIMELINE:-${PROJECT_ROOT}/configs/demo_video/all_usdc_establishing_camera.json}"
  echo "[INFO] Establishing shot output: ${SENSOR_RECORD_OUTPUT_DIR}"
  echo "[INFO] Camera shot timeline: ${CAMERA_SHOT_TIMELINE_JSON}"
fi

if [[ "${SENSOR_RECORD_LIDAR:-false}" == "true" ]]; then
  export ENABLE_MOTION_BVH="${ENABLE_MOTION_BVH:-true}"
else
  export ENABLE_MOTION_BVH="${ENABLE_MOTION_BVH:-false}"
fi

if [[ -n "${VEHICLE_ASSET_RESOLVED:-}" ]]; then
  export DYNAMIC_VEHICLE_ASSET_PATH="${DYNAMIC_VEHICLE_ASSET_PATH:-${VEHICLE_ASSET_RESOLVED}}"
fi

exec "${SCRIPT_DIR}/run_demo_tencent_dynamic_agents.sh" \
  --placement-plan-json "${PLACEMENT_PLAN}" \
  "${forward_args[@]}"
