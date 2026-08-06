#!/usr/bin/env bash

SIM_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${PROJECT_ROOT:-$(cd "${SIM_SCRIPT_DIR}/.." && pwd)}"

find_isaac_python() {
  local candidate

  if [[ -n "${ISAACSIM_ROOT:-}" ]]; then
    candidate="${ISAACSIM_ROOT}/python.sh"
    if [[ -x "${candidate}" ]]; then
      printf '%s\n' "${candidate}"
      return 0
    fi
  fi

  for candidate in \
    "${HOME}/IsaacSim/_build/linux-x86_64/release/python.sh" \
    "${HOME}/isaacsim/_build/linux-x86_64/release/python.sh" \
    "${HOME}/Nvidia/isaacsim-git/isaacsim/_build/linux-x86_64/release/python.sh"
  do
    if [[ -x "${candidate}" ]]; then
      printf '%s\n' "${candidate}"
      return 0
    fi
  done

  shopt -s nullglob
  for candidate in "${HOME}"/.local/share/ov/pkg/isaac-sim-*/python.sh; do
    if [[ -x "${candidate}" ]]; then
      printf '%s\n' "${candidate}"
      shopt -u nullglob
      return 0
    fi
  done
  shopt -u nullglob

  return 1
}

ISAAC_PYTHON="${ISAAC_PYTHON:-$(find_isaac_python || true)}"
if [[ -z "${ISAAC_PYTHON}" || ! -x "${ISAAC_PYTHON}" ]]; then
  echo "[ERROR] Isaac Python launcher not found." >&2
  echo "        Set ISAAC_PYTHON=/path/to/isaacsim/python.sh or ISAACSIM_ROOT=/path/to/isaacsim." >&2
  exit 1
fi

# Leave these empty to use Python defaults from simworld.isaac_env.simulation.
SCENE_USD="${SCENE_USD:-}"
ROBOT_TYPE="${ROBOT_TYPE:-}"
ROBOT_NAME="${ROBOT_NAME:-}"
ROBOT_COMMAND_TIMELINE_JSON="${ROBOT_COMMAND_TIMELINE_JSON:-}"
CAMERA_SHOT_TIMELINE_JSON="${CAMERA_SHOT_TIMELINE_JSON:-}"
WARMUP_FRAMES="${WARMUP_FRAMES:-}"
CAMERA_PRIM_PATH="${CAMERA_PRIM_PATH:-}"
CHASE_CAMERA="${CHASE_CAMERA:-}"
AUTO_PLAY="${AUTO_PLAY:-}"
AUTO_PLAY_MIN_FRAMES="${AUTO_PLAY_MIN_FRAMES:-}"
SENSOR_PROFILE="${SENSOR_PROFILE:-}"
ACTIVE_SENSOR="${ACTIVE_SENSOR:-}"
ENABLE_DYNAMIC_AGENTS="${ENABLE_DYNAMIC_AGENTS:-}"
DYNAMIC_AGENT_BACKEND="${DYNAMIC_AGENT_BACKEND:-}"
DYNAMIC_MAX_PEDESTRIAN_ACTORS="${DYNAMIC_MAX_PEDESTRIAN_ACTORS:-}"
DYNAMIC_MAX_VEHICLE_ACTORS="${DYNAMIC_MAX_VEHICLE_ACTORS:-}"
DYNAMIC_PEDESTRIAN_SPEED_MPS="${DYNAMIC_PEDESTRIAN_SPEED_MPS:-}"
DYNAMIC_VEHICLE_SPEED_MPS="${DYNAMIC_VEHICLE_SPEED_MPS:-}"
DYNAMIC_VEHICLES_PER_LINE="${DYNAMIC_VEHICLES_PER_LINE:-}"
DYNAMIC_VEHICLE_SPAWN_INTERVAL_S="${DYNAMIC_VEHICLE_SPAWN_INTERVAL_S:-}"
DYNAMIC_SPAWN_TIME_S="${DYNAMIC_SPAWN_TIME_S:-}"
DYNAMIC_ROUTE_MODE="${DYNAMIC_ROUTE_MODE:-}"
DYNAMIC_ROUTES_JSON="${DYNAMIC_ROUTES_JSON:-}"
DYNAMIC_PLACEHOLDER_VISIBILITY="${DYNAMIC_PLACEHOLDER_VISIBILITY:-}"
DYNAMIC_PEDESTRIAN_VISUAL="${DYNAMIC_PEDESTRIAN_VISUAL:-}"
DYNAMIC_PEDESTRIAN_ASSET_PATH="${DYNAMIC_PEDESTRIAN_ASSET_PATH:-}"
DYNAMIC_PEDESTRIAN_ASSET_SCALE="${DYNAMIC_PEDESTRIAN_ASSET_SCALE:-}"
DYNAMIC_PEDESTRIAN_ANIMATION="${DYNAMIC_PEDESTRIAN_ANIMATION:-}"
DYNAMIC_PEDESTRIAN_ANIMATION_CLIP_PATH="${DYNAMIC_PEDESTRIAN_ANIMATION_CLIP_PATH:-}"
DYNAMIC_PEDESTRIAN_ANIMATION_TIME_SCALE="${DYNAMIC_PEDESTRIAN_ANIMATION_TIME_SCALE:-}"
DYNAMIC_VEHICLE_VISUAL="${DYNAMIC_VEHICLE_VISUAL:-}"
DYNAMIC_VEHICLE_ASSET_PATH="${DYNAMIC_VEHICLE_ASSET_PATH:-}"
DYNAMIC_VEHICLE_ASSET_SCALE="${DYNAMIC_VEHICLE_ASSET_SCALE:-}"
ENABLE_PATH_CAMERAS="${ENABLE_PATH_CAMERAS:-}"
PATH_CAMERA_SPEED_MPS="${PATH_CAMERA_SPEED_MPS:-}"
PATH_CAMERA_ROUTE_MODE="${PATH_CAMERA_ROUTE_MODE:-}"
PATH_CAMERA_INDEX="${PATH_CAMERA_INDEX:-}"
WEATHER="${WEATHER:-}"
DAYTIME="${DAYTIME:-}"
SKY_TEXTURE="${SKY_TEXTURE:-}"
SUN_INTENSITY="${SUN_INTENSITY:-}"
SKY_INTENSITY="${SKY_INTENSITY:-}"
SKY_EXPOSURE="${SKY_EXPOSURE:-}"
WEATHER_TIME_SCALE="${WEATHER_TIME_SCALE:-}"
WEATHER_START_TIME="${WEATHER_START_TIME:-}"
SENSOR_PROFILE="${SENSOR_PROFILE:-}"
ACTIVE_SENSOR="${ACTIVE_SENSOR:-}"
SENSOR_DIAGNOSTICS="${SENSOR_DIAGNOSTICS:-}"
SENSOR_DIAGNOSTICS_INTERVAL_S="${SENSOR_DIAGNOSTICS_INTERVAL_S:-}"
SENSOR_DEBUG_OUTPUT_DIR="${SENSOR_DEBUG_OUTPUT_DIR:-}"
SENSOR_DEBUG_INTERVAL_S="${SENSOR_DEBUG_INTERVAL_S:-}"
SENSOR_RECORD_OUTPUT_DIR="${SENSOR_RECORD_OUTPUT_DIR:-}"
SENSOR_RECORD_FPS="${SENSOR_RECORD_FPS:-}"
SENSOR_RECORD_MAX_FRAMES="${SENSOR_RECORD_MAX_FRAMES:-}"
SENSOR_RECORD_START_TIME_S="${SENSOR_RECORD_START_TIME_S:-}"
SENSOR_RECORD_LIDAR="${SENSOR_RECORD_LIDAR:-}"
ENABLE_MOTION_BVH="${ENABLE_MOTION_BVH:-false}"
LAYOUT_SEED="${LAYOUT_SEED:-}"

KIT_LOG_LEVEL="${KIT_LOG_LEVEL:-error}"
KIT_FILE_LOG_LEVEL="${KIT_FILE_LOG_LEVEL:-error}"
KIT_OUTPUT_STREAM_LEVEL="${KIT_OUTPUT_STREAM_LEVEL:-error}"
ISAAC_ASSET_ROOT="${ISAAC_ASSET_ROOT:-}"

append_sim_arg_if_set() {
  local flag="$1"
  local value="${2:-}"

  if [[ -n "${value}" ]]; then
    sim_args+=("${flag}" "${value}")
  fi
}

build_sim_args() {
  sim_args=()
  append_sim_arg_if_set "--scene-usd" "${SCENE_USD}"
  append_sim_arg_if_set "--robot-type" "${ROBOT_TYPE}"
  append_sim_arg_if_set "--robot-name" "${ROBOT_NAME}"
  append_sim_arg_if_set "--robot-command-timeline-json" "${ROBOT_COMMAND_TIMELINE_JSON}"
  append_sim_arg_if_set "--camera-shot-timeline-json" "${CAMERA_SHOT_TIMELINE_JSON}"
  append_sim_arg_if_set "--warmup-frames" "${WARMUP_FRAMES}"
  append_sim_arg_if_set "--camera-prim-path" "${CAMERA_PRIM_PATH}"
  append_sim_arg_if_set "--chase-camera" "${CHASE_CAMERA}"
  append_sim_arg_if_set "--auto-play" "${AUTO_PLAY}"
  append_sim_arg_if_set "--auto-play-min-frames" "${AUTO_PLAY_MIN_FRAMES}"
  append_sim_arg_if_set "--sensor-profile" "${SENSOR_PROFILE}"
  append_sim_arg_if_set "--active-sensor" "${ACTIVE_SENSOR}"
  append_sim_arg_if_set "--enable-dynamic-agents" "${ENABLE_DYNAMIC_AGENTS}"
  append_sim_arg_if_set "--dynamic-agent-backend" "${DYNAMIC_AGENT_BACKEND}"
  append_sim_arg_if_set "--dynamic-max-pedestrian-actors" "${DYNAMIC_MAX_PEDESTRIAN_ACTORS}"
  append_sim_arg_if_set "--dynamic-max-vehicle-actors" "${DYNAMIC_MAX_VEHICLE_ACTORS}"
  append_sim_arg_if_set "--dynamic-pedestrian-speed-mps" "${DYNAMIC_PEDESTRIAN_SPEED_MPS}"
  append_sim_arg_if_set "--dynamic-vehicle-speed-mps" "${DYNAMIC_VEHICLE_SPEED_MPS}"
  append_sim_arg_if_set "--dynamic-vehicles-per-line" "${DYNAMIC_VEHICLES_PER_LINE}"
  append_sim_arg_if_set "--dynamic-vehicle-spawn-interval-s" "${DYNAMIC_VEHICLE_SPAWN_INTERVAL_S}"
  append_sim_arg_if_set "--dynamic-spawn-time-s" "${DYNAMIC_SPAWN_TIME_S}"
  append_sim_arg_if_set "--dynamic-route-mode" "${DYNAMIC_ROUTE_MODE}"
  append_sim_arg_if_set "--dynamic-routes-json" "${DYNAMIC_ROUTES_JSON}"
  append_sim_arg_if_set "--dynamic-placeholder-visibility" "${DYNAMIC_PLACEHOLDER_VISIBILITY}"
  append_sim_arg_if_set "--dynamic-pedestrian-visual" "${DYNAMIC_PEDESTRIAN_VISUAL}"
  append_sim_arg_if_set "--dynamic-pedestrian-asset-path" "${DYNAMIC_PEDESTRIAN_ASSET_PATH}"
  append_sim_arg_if_set "--dynamic-pedestrian-asset-scale" "${DYNAMIC_PEDESTRIAN_ASSET_SCALE}"
  append_sim_arg_if_set "--dynamic-pedestrian-animation" "${DYNAMIC_PEDESTRIAN_ANIMATION}"
  append_sim_arg_if_set "--dynamic-pedestrian-animation-clip-path" "${DYNAMIC_PEDESTRIAN_ANIMATION_CLIP_PATH}"
  append_sim_arg_if_set "--dynamic-pedestrian-animation-time-scale" "${DYNAMIC_PEDESTRIAN_ANIMATION_TIME_SCALE}"
  append_sim_arg_if_set "--dynamic-vehicle-visual" "${DYNAMIC_VEHICLE_VISUAL}"
  append_sim_arg_if_set "--dynamic-vehicle-asset-path" "${DYNAMIC_VEHICLE_ASSET_PATH}"
  append_sim_arg_if_set "--dynamic-vehicle-asset-scale" "${DYNAMIC_VEHICLE_ASSET_SCALE}"
  append_sim_arg_if_set "--enable-path-cameras" "${ENABLE_PATH_CAMERAS}"
  append_sim_arg_if_set "--path-camera-speed-mps" "${PATH_CAMERA_SPEED_MPS}"
  append_sim_arg_if_set "--path-camera-route-mode" "${PATH_CAMERA_ROUTE_MODE}"
  append_sim_arg_if_set "--path-camera-index" "${PATH_CAMERA_INDEX}"
  append_sim_arg_if_set "--weather" "${WEATHER}"
  append_sim_arg_if_set "--daytime" "${DAYTIME}"
  append_sim_arg_if_set "--sky-texture" "${SKY_TEXTURE}"
  append_sim_arg_if_set "--sun-intensity" "${SUN_INTENSITY}"
  append_sim_arg_if_set "--sky-intensity" "${SKY_INTENSITY}"
  append_sim_arg_if_set "--sky-exposure" "${SKY_EXPOSURE}"
  append_sim_arg_if_set "--weather-time-scale" "${WEATHER_TIME_SCALE}"
  append_sim_arg_if_set "--weather-start-time" "${WEATHER_START_TIME}"
  append_sim_arg_if_set "--sensor-profile" "${SENSOR_PROFILE}"
  append_sim_arg_if_set "--active-sensor" "${ACTIVE_SENSOR}"
  append_sim_arg_if_set "--sensor-diagnostics" "${SENSOR_DIAGNOSTICS}"
  append_sim_arg_if_set "--sensor-diagnostics-interval-s" "${SENSOR_DIAGNOSTICS_INTERVAL_S}"
  append_sim_arg_if_set "--sensor-debug-output-dir" "${SENSOR_DEBUG_OUTPUT_DIR}"
  append_sim_arg_if_set "--sensor-debug-interval-s" "${SENSOR_DEBUG_INTERVAL_S}"
  append_sim_arg_if_set "--sensor-record-output-dir" "${SENSOR_RECORD_OUTPUT_DIR}"
  append_sim_arg_if_set "--sensor-record-fps" "${SENSOR_RECORD_FPS}"
  append_sim_arg_if_set "--sensor-record-max-frames" "${SENSOR_RECORD_MAX_FRAMES}"
  append_sim_arg_if_set "--sensor-record-start-time-s" "${SENSOR_RECORD_START_TIME_S}"
  append_sim_arg_if_set "--sensor-record-lidar" "${SENSOR_RECORD_LIDAR}"
  append_sim_arg_if_set "--layout-seed" "${LAYOUT_SEED}"
}

build_kit_log_args() {
  kit_log_args=(
    "--/log/level=${KIT_LOG_LEVEL}"
    "--/log/fileLogLevel=${KIT_FILE_LOG_LEVEL}"
    "--/log/outputStreamLevel=${KIT_OUTPUT_STREAM_LEVEL}"
  )

  if [[ -n "${ISAAC_ASSET_ROOT}" ]]; then
    kit_log_args+=(
      "--/persistent/isaac/asset_root/default=${ISAAC_ASSET_ROOT}"
      "--/persistent/isaac/asset_root/timeout=1.0"
      "--/exts/isaacsim.replicator.agent/asset_settings/use_isaac_sim_asset_root=true"
    )
  fi

  case "${ENABLE_MOTION_BVH,,}" in
    1|true|yes|on)
      kit_log_args+=(
        "--/renderer/raytracingMotion/enabled=true"
        "--/renderer/raytracingMotion/enableHydraEngineMasking=true"
        "--/renderer/raytracingMotion/enabledForHydraEngines=0,1,2,3,4"
      )
      ;;
  esac
}
