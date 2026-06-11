#!/usr/bin/env bash
# Tencent simplified scene + area_placement_methods + Isaac People pedestrians.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${PROJECT_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
source "${SCRIPT_DIR}/sim_path_helpers.sh"

# Isaac People assets are searched below ISAAC_ASSET_ROOT/Isaac/People.
LOCAL_ISAAC_ASSET_ROOT="${LOCAL_ISAAC_ASSET_ROOT:-${HOME}/isaacsim_assets/Assets/Isaac/5.1}"
sim_export_isaac_asset_root_if_available || true

DEFAULT_SCENE_USD="${PROJECT_ROOT}/assets/blocks/0/all.usdc"
DEMO_PEOPLE_SCENARIO="${DEMO_PEOPLE_SCENARIO:-people_3}"
DEMO_DYNAMIC_ROUTES_DIR="${DEMO_DYNAMIC_ROUTES_DIR:-${PROJECT_ROOT}/configs/demo_agents/generated/all}"
DEMO_DYNAMIC_ROUTES_PREFIX="${DEMO_DYNAMIC_ROUTES_PREFIX:-0}"
DEFAULT_DYNAMIC_ROUTES_JSON="${DEMO_DYNAMIC_ROUTES_DIR}/${DEMO_DYNAMIC_ROUTES_PREFIX}_${DEMO_PEOPLE_SCENARIO}_dynamic_routes.json"
export DYNAMIC_ROUTES_JSON="${DYNAMIC_ROUTES_JSON:-${DEFAULT_DYNAMIC_ROUTES_JSON}}"
DEMO_PEOPLE_USE_STATIC_PLAN="${DEMO_PEOPLE_USE_STATIC_PLAN:-false}"
DEMO_PEOPLE_PRESET_DIR="${DEMO_PEOPLE_PRESET_DIR:-${PROJECT_ROOT}/configs/demo_people/generated}"
DEMO_PEOPLE_PLACEMENT_PLAN="${DEMO_PEOPLE_PLACEMENT_PLAN:-}"

export SCENE_USD="${SCENE_USD:-${DEFAULT_SCENE_USD}}"

# Weather (passed through to run_sim.sh / main.py).
export WEATHER="${WEATHER:-sunny}"
export DAYTIME="${DAYTIME:-day}"

# Robot deploy: inherited from run_demo_tencent_dynamic_agents.sh when set; standalone default off.
export ENABLE_ROBOT="${ENABLE_ROBOT:-false}"
if [[ "${ENABLE_ROBOT}" == "true" ]]; then
  export ROBOT_TYPE="${ROBOT_TYPE:-go2}"
else
  export ROBOT_TYPE="none"
fi
export ROBOT_NAME="${ROBOT_NAME:-${ROBOT_TYPE}_demo}"
if [[ "${ROBOT_TYPE}" == "go2" ]]; then
  if GO2_USD_RESOLVED="$(sim_resolve_go2_usd_path)"; then
    export GO2_USD_PATH="${GO2_USD_RESOLVED}"
    echo "[INFO] Go2 USD: ${GO2_USD_PATH}"
  else
    echo "[ERROR] Unitree Go2 USD not found." >&2
    echo "        Set GO2_USD_PATH=/path/to/go2.usd or ENABLE_ROBOT=false." >&2
    echo "        Searched under LOCAL_ISAAC_ASSET_ROOT=${LOCAL_ISAAC_ASSET_ROOT:-unset}" >&2
    exit 2
  fi
fi

export SENSOR_PROFILE="${SENSOR_PROFILE:-none}"
export AUTO_PLAY="${AUTO_PLAY:-true}"
# Keep the Kit window alive for N frames; does not re-start play after the user stops.
export AUTO_PLAY_MIN_FRAMES="${AUTO_PLAY_MIN_FRAMES:-2400}"
export ENABLE_DYNAMIC_AGENTS="${ENABLE_DYNAMIC_AGENTS:-true}"
export DYNAMIC_AGENT_BACKEND="${DYNAMIC_AGENT_BACKEND:-isaac_people_sumo}"
export DYNAMIC_ROUTE_MODE="${DYNAMIC_ROUTE_MODE:-once}"
export DYNAMIC_PEDESTRIAN_SPEED_MPS="${DYNAMIC_PEDESTRIAN_SPEED_MPS:-0.8}"
export DYNAMIC_MAX_PEDESTRIAN_ACTORS="${DYNAMIC_MAX_PEDESTRIAN_ACTORS:-40}"
export DYNAMIC_MAX_VEHICLE_ACTORS="${DYNAMIC_MAX_VEHICLE_ACTORS:-0}"
export DYNAMIC_ISAAC_PEOPLE_CONTROL="${DYNAMIC_ISAAC_PEOPLE_CONTROL:-route}"
export DYNAMIC_ISAAC_PEOPLE_NAVMESH="${DYNAMIC_ISAAC_PEOPLE_NAVMESH:-false}"
export DYNAMIC_ISAAC_PEOPLE_YAW_OFFSET_DEG="${DYNAMIC_ISAAC_PEOPLE_YAW_OFFSET_DEG:-90}"
export DYNAMIC_ISAAC_PEOPLE_DEBUG="${DYNAMIC_ISAAC_PEOPLE_DEBUG:-false}"
export DYNAMIC_ISAAC_PEOPLE_IGNORE_SPAWN_TIME="${DYNAMIC_ISAAC_PEOPLE_IGNORE_SPAWN_TIME:-true}"

LAYOUT_OUTPUT_DIR="${LAYOUT_OUTPUT_DIR:-${PROJECT_ROOT}/outputs/area_placement/all}"
USE_DUMMY_PUBLIC_SPACE_ASSETS="${USE_DUMMY_PUBLIC_SPACE_ASSETS:-false}"
PUBLIC_SPACE_ASSET_NAME_MAP="$(sim_resolve_public_space_asset_name_map || true)"

args=(
  --layout-backend area_placement_methods
  --layout-output-dir "${LAYOUT_OUTPUT_DIR}"
  --use-dummy-public-space-assets "${USE_DUMMY_PUBLIC_SPACE_ASSETS}"
  --skip-legacy-placeholder-areas true
)

if [[ "${DEMO_PEOPLE_USE_STATIC_PLAN}" == "true" ]]; then
  if [[ -z "${DEMO_PEOPLE_PLACEMENT_PLAN}" ]]; then
    DEMO_PEOPLE_PLACEMENT_PLAN="${DEMO_PEOPLE_PRESET_DIR}/tencent_${DEMO_PEOPLE_SCENARIO}_placement_plan.json"
  fi
  if [[ -f "${DEMO_PEOPLE_PLACEMENT_PLAN}" ]]; then
    args+=(--placement-plan-json "${DEMO_PEOPLE_PLACEMENT_PLAN}")
    echo "[INFO] Legacy demo static placement plan: ${DEMO_PEOPLE_PLACEMENT_PLAN}"
  else
    echo "[ERROR] Demo people preset plan not found: ${DEMO_PEOPLE_PLACEMENT_PLAN}" >&2
    exit 2
  fi
elif [[ -n "${DYNAMIC_ROUTES_JSON}" ]]; then
  if [[ -f "${DYNAMIC_ROUTES_JSON}" ]]; then
    echo "[INFO] Dynamic routes JSON: ${DYNAMIC_ROUTES_JSON}"
  else
    echo "[ERROR] Dynamic routes JSON not found: ${DYNAMIC_ROUTES_JSON}" >&2
    echo "        Generate it first with:" >&2
    echo "        scripts/build_demo_dynamic_agent_presets.sh --scene-usd \"${SCENE_USD}\" --output-dir \"${DEMO_DYNAMIC_ROUTES_DIR}\" --preset-prefix \"${DEMO_DYNAMIC_ROUTES_PREFIX}\" --skip-html" >&2
    echo "        or set DYNAMIC_ROUTES_JSON to a scene-specific dynamic-only routes file." >&2
    exit 2
  fi
fi

if [[ -n "${PUBLIC_SPACE_ASSET_NAME_MAP}" && -f "${PUBLIC_SPACE_ASSET_NAME_MAP}" ]]; then
  args+=(--public-space-asset-name-map "${PUBLIC_SPACE_ASSET_NAME_MAP}")
  echo "[INFO] Public-space asset map: ${PUBLIC_SPACE_ASSET_NAME_MAP}"
elif [[ "${USE_DUMMY_PUBLIC_SPACE_ASSETS}" != "true" ]]; then
  echo "[WARN] Public-space asset map not found." >&2
  echo "       Expected: ${PROJECT_ROOT}/assets/lcstd_assets_library/static/asset_name_map.json" >&2
  echo "       Set PUBLIC_SPACE_ASSET_NAME_MAP=... or USE_DUMMY_PUBLIC_SPACE_ASSETS=true." >&2
fi

exec "${PROJECT_ROOT}/scripts/run_sim.sh" "${args[@]}" "$@"
