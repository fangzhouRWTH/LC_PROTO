#!/usr/bin/env bash
# Tencent simplified scene + fixed demo pedestrians + vehicle-line traffic.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${PROJECT_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
source "${SCRIPT_DIR}/sim_path_helpers.sh"

# Reuse the pedestrian demo defaults, then opt vehicles into the same dynamic plan.
# Prefer project-local scene/asset paths, with environment overrides for other machines.
LOCAL_ISAAC_ASSET_ROOT="${LOCAL_ISAAC_ASSET_ROOT:-${HOME}/isaacsim_assets/Assets/Isaac/5.1}"
sim_export_isaac_asset_root_if_available || true

export SCENE_USD="${SCENE_USD:-${PROJECT_ROOT}/assets/blocks/0/all.usdc}"

# Weather: sunny | rain | storm | overcast | foggy
export WEATHER="${WEATHER:-sunny}"
export DAYTIME="${DAYTIME:-day}"

# Robot deploy: ENABLE_ROBOT=true loads ROBOT_TYPE at placeholder_{go2,spot}_spawn_*.
export ENABLE_ROBOT="${ENABLE_ROBOT:-false}"
if [[ "${ENABLE_ROBOT}" == "true" ]]; then
  export ROBOT_TYPE="${ROBOT_TYPE:-go2}"
else
  export ROBOT_TYPE="none"
fi
export ROBOT_NAME="${ROBOT_NAME:-${ROBOT_TYPE}_demo}"

export DEMO_PEOPLE_SCENARIO="${DEMO_PEOPLE_SCENARIO:-people_1}"
# Optional overrides; unset DEMO_DYNAMIC_ROUTES_DIR is inferred from SCENE_USD basename.
# Legacy all.usdc cache uses prefix "0" -> configs/demo_agents/generated/all/0_people_*_dynamic_routes.json
export DEMO_DYNAMIC_ROUTES_PREFIX="${DEMO_DYNAMIC_ROUTES_PREFIX:-0}"
# DEMO_REGENERATE_ROUTES=true forces scripts/build_demo_dynamic_agent_presets.sh even when cache exists.
export DEMO_REGENERATE_ROUTES="${DEMO_REGENERATE_ROUTES:-false}"

sim_ensure_dynamic_agent_presets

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
