#!/usr/bin/env bash
# Tencent simplified scene + fixed demo pedestrians + vehicle-line traffic.
# ENABLE_SCENE_PLACEMENT=false skips static and dynamic asset placement (robot unchanged).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${PROJECT_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
source "${SCRIPT_DIR}/sim_path_helpers.sh"

# Reuse the pedestrian demo defaults, then opt vehicles into the same dynamic plan.
# Prefer project-local scene/asset paths, with environment overrides for other machines.
LOCAL_ISAAC_ASSET_ROOT="${LOCAL_ISAAC_ASSET_ROOT:-${HOME}/isaacsim_assets/Assets/Isaac/5.1}"
sim_export_isaac_asset_root_if_available || true

export SCENE_USD="${SCENE_USD:-${PROJECT_ROOT}/assets/blocks/0/all.usdc}"

# ENABLE_SCENE_PLACEMENT=false: load scene USD only (no static/dynamic asset spawn).
# Robot deploy is unchanged and still uses placeholder_*_spawn_* when ENABLE_ROBOT=true.
export ENABLE_SCENE_PLACEMENT="${ENABLE_SCENE_PLACEMENT:-true}"
if [[ "${ENABLE_SCENE_PLACEMENT}" != "true" ]]; then
  export ENABLE_DYNAMIC_AGENTS=false
  export ENABLE_PUBLIC_SPACE_PLACEMENT=false
  unset DYNAMIC_ROUTES_JSON
  echo "[INFO] Scene asset placement disabled (ENABLE_SCENE_PLACEMENT=false)."
  echo "[INFO] Robot spawn still follows ENABLE_ROBOT / scene spawn placeholders."
fi

# Weather: sunny | rain | storm | overcast | foggy
export WEATHER="${WEATHER:-sunny}"
export DAYTIME="${DAYTIME:-noon}"

# Robot deploy: ENABLE_ROBOT=true loads ROBOT_TYPE at scene spawn placeholders.
# Optional ROBOT_TYPE values include spot, go2, fake_drone, crazyflie, drone, quadcopter.
export ENABLE_ROBOT="${ENABLE_ROBOT:-false}"
if [[ "${ENABLE_ROBOT}" == "true" ]]; then
  export ROBOT_TYPE="${ROBOT_TYPE:-spot}"
else
  export ROBOT_TYPE="none"
fi
export ROBOT_NAME="${ROBOT_NAME:-${ROBOT_TYPE}_demo}"

if [[ "${ENABLE_ROBOT}" == "true" ]] && sim_is_drone_robot_type "${ROBOT_TYPE}"; then
  if DRONE_USD_RESOLVED="$(sim_resolve_drone_usd_path)"; then
    export CRAZYFLIE_USD_PATH="${DRONE_USD_RESOLVED}"
    export CRAZYFLIE_MASS="${CRAZYFLIE_MASS:-0.028}"
    echo "[INFO] Drone USD: ${CRAZYFLIE_USD_PATH}"
  else
    echo "[ERROR] Drone USD not found." >&2
    echo "        Expected ${PROJECT_ROOT}/assets/robots/cf2x/cf2x.usd or set CRAZYFLIE_USD_PATH." >&2
    exit 2
  fi
  export CRAZYFLIE_ALLOW_REMOTE_USD="${CRAZYFLIE_ALLOW_REMOTE_USD:-false}"
  export CRAZYFLIE_REFERENCE_SUBPATH="${CRAZYFLIE_REFERENCE_SUBPATH:-cf2x}"
  export CRAZYFLIE_BODY_SUBPATH="${CRAZYFLIE_BODY_SUBPATH:-body}"
  export SENSOR_PROFILE="${SENSOR_PROFILE:-follow_camera}"
  export CHASE_CAMERA="${CHASE_CAMERA:-true}"
  export ENABLE_PATH_CAMERAS="${ENABLE_PATH_CAMERAS:-false}"
  echo "[INFO] Drone controls: W/S forward/back, A/D strafe, Z/X up/down, Q/E yaw, Space hover-hold."
  echo "[INFO] Drone follow camera: SENSOR_PROFILE=${SENSOR_PROFILE}, CHASE_CAMERA=${CHASE_CAMERA}."
elif [[ "${ENABLE_ROBOT}" == "true" && "${ROBOT_TYPE}" == "go2" ]]; then
  if GO2_USD_RESOLVED="$(sim_resolve_go2_usd_path)"; then
    export GO2_USD_PATH="${GO2_USD_RESOLVED}"
    echo "[INFO] Go2 USD: ${GO2_USD_PATH}"
    export UNITREEGO_DIR="${UNITREEGO_DIR:-${PROJECT_ROOT}/unitreego}"
    echo "[INFO] Unitree Go2 training assets: ${UNITREEGO_DIR}"
  else
    echo "[ERROR] Unitree Go2 USD not found." >&2
    echo "        Set GO2_USD_PATH=/path/to/go2.usd or ENABLE_ROBOT=false." >&2
    exit 2
  fi
fi

export DEMO_PEOPLE_SCENARIO="${DEMO_PEOPLE_SCENARIO:-people_2}"
# Optional overrides; unset DEMO_DYNAMIC_ROUTES_DIR is inferred from SCENE_USD basename.
# Legacy all.usdc cache uses prefix "0" -> configs/demo_agents/generated/all/0_people_*_dynamic_routes.json
export DEMO_DYNAMIC_ROUTES_PREFIX="${DEMO_DYNAMIC_ROUTES_PREFIX:-0}"
# DEMO_REGENERATE_ROUTES=true forces scripts/build_demo_dynamic_agent_presets.sh even when cache exists.
export DEMO_REGENERATE_ROUTES="${DEMO_REGENERATE_ROUTES:-false}"

if [[ "${ENABLE_SCENE_PLACEMENT}" == "true" ]]; then
  sim_ensure_dynamic_agent_presets
fi

case "${DEMO_PEOPLE_SCENARIO}" in
  people_1)
    default_vehicle_actors=1
    default_vehicles_per_line=1
    default_vehicle_speed_mps=7.5
    default_vehicle_spawn_interval_s=8.0
    ;;
  people_2)
    default_vehicle_actors=2
    default_vehicles_per_line=1
    default_vehicle_speed_mps=8.0
    default_vehicle_spawn_interval_s=7.0
    ;;
  people_3)
    default_vehicle_actors=4
    default_vehicles_per_line=2
    default_vehicle_speed_mps=9.0
    default_vehicle_spawn_interval_s=5.5
    ;;
  people_4)
    default_vehicle_actors=5
    default_vehicles_per_line=2
    default_vehicle_speed_mps=9.5
    default_vehicle_spawn_interval_s=4.5
    ;;
  people_5)
    default_vehicle_actors=6
    default_vehicles_per_line=3
    default_vehicle_speed_mps=9.5
    default_vehicle_spawn_interval_s=4.0
    ;;
  people_6)
    default_vehicle_actors=8
    default_vehicles_per_line=4
    default_vehicle_speed_mps=10.0
    default_vehicle_spawn_interval_s=3.5
    ;;
  *)
    default_vehicle_actors=6
    default_vehicles_per_line=3
    default_vehicle_speed_mps=9.0
    default_vehicle_spawn_interval_s=4.0
    ;;
esac

export DYNAMIC_MAX_VEHICLE_ACTORS="${DYNAMIC_MAX_VEHICLE_ACTORS:-${default_vehicle_actors}}"
export DYNAMIC_VEHICLES_PER_LINE="${DYNAMIC_VEHICLES_PER_LINE:-${default_vehicles_per_line}}"
export DYNAMIC_VEHICLE_SPEED_MPS="${DYNAMIC_VEHICLE_SPEED_MPS:-${default_vehicle_speed_mps}}"
export DYNAMIC_VEHICLE_SPAWN_INTERVAL_S="${DYNAMIC_VEHICLE_SPAWN_INTERVAL_S:-${default_vehicle_spawn_interval_s}}"
export DYNAMIC_VEHICLE_VISUAL="${DYNAMIC_VEHICLE_VISUAL:-asset}"

if [[ -z "${DYNAMIC_VEHICLE_ASSET_PATH:-}" ]]; then
  if DYNAMIC_VEHICLE_ASSET_PATH="$(sim_resolve_local_vehicle_asset_path)"; then
    export DYNAMIC_VEHICLE_ASSET_PATH
  else
    export DYNAMIC_VEHICLE_ASSET_PATH="$(sim_remote_isaac_vehicle_asset_path)"
    echo "[WARN] Local demo vehicle asset not found below:" >&2
    echo "       ${PROJECT_ROOT}/assets/lcstd_assets_library/dynamic/vehicle" >&2
    echo "       Falling back to the official Isaac remote vehicle USD; first load requires network." >&2
  fi
fi

exec "${PROJECT_ROOT}/scripts/run_demo_tencent_dynamic_people.sh" "$@"
