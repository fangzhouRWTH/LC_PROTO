#!/usr/bin/env bash

# Shared path resolution helpers for local demo launch scripts.

sim_strip_file_uri() {
  printf '%s\n' "${1#file://}"
}

sim_normalize_isaac_asset_root_candidate() {
  local candidate
  candidate="$(sim_strip_file_uri "${1:-}")"

  if [[ -z "${candidate}" ]]; then
    return 1
  fi

  if [[ -d "${candidate}/Isaac/People" ]]; then
    printf '%s\n' "${candidate}"
    return 0
  fi

  if [[ -d "${candidate}/People" ]]; then
    # ENV_VAL may point one level deeper, at .../Assets/Isaac/5.1/Isaac.
    dirname "${candidate}"
    return 0
  fi

  return 1
}

sim_resolve_isaac_asset_root() {
  local candidate
  local resolved

  for candidate in \
    "${ISAAC_ASSET_ROOT:-}" \
    "${LOCAL_ISAAC_ASSET_ROOT:-}" \
    "${HOME}/isaacsim_assets/Assets/Isaac/5.1"
  do
    if resolved="$(sim_normalize_isaac_asset_root_candidate "${candidate}")"; then
      printf '%s\n' "${resolved}"
      return 0
    fi
  done

  return 1
}

sim_export_isaac_people_asset_root_if_available() {
  local resolved

  if resolved="$(sim_resolve_isaac_asset_root)"; then
    export ISAAC_PEOPLE_ASSET_ROOT="${resolved}"
    return 0
  fi

  return 1
}

sim_export_isaac_asset_root_if_available() {
  sim_export_isaac_people_asset_root_if_available
}

sim_resolve_public_space_asset_name_map() {
  local candidate

  for candidate in \
    "${PUBLIC_SPACE_ASSET_NAME_MAP:-}" \
    "${PROJECT_ROOT}/assets/lcstd_assets_library/static/asset_name_map.json" \
    "${PROJECT_ROOT}/assets/lcstd_assets_library./lcstd_assets_library/static/asset_name_map.json"
  do
    candidate="$(sim_strip_file_uri "${candidate}")"
    if [[ -n "${candidate}" && -f "${candidate}" ]]; then
      printf '%s\n' "${candidate}"
      return 0
    fi
  done

  return 1
}

sim_resolve_local_vehicle_asset_path() {
  local candidate

  for candidate in \
    "${DYNAMIC_VEHICLE_ASSET_PATH:-}" \
    "${PROJECT_ROOT}/assets/lcstd_assets_library/dynamic/vehicle/asset_vehicles_universal_standardsedan_01.usd" \
    "${PROJECT_ROOT}/assets/lcstd_assets_library/dynamic/vehicle" \
    "${HOME}/LeapsCora/local_assets/dynamic_vehicles/lc_proto_sedan_vehicle_zup.usda" \
    "${HOME}/LeapsCora/local_assets/dynamic_vehicles/isaac_vehicle_4w/main.usda"
  do
    candidate="$(sim_strip_file_uri "${candidate}")"
    if [[ -n "${candidate}" && ( -f "${candidate}" || -d "${candidate}" ) ]]; then
      printf '%s\n' "${candidate}"
      return 0
    fi
  done

  return 1
}

sim_remote_isaac_vehicle_asset_path() {
  printf '%s\n' "https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/5.1/Isaac/Environments/Outdoor/Rivermark/dsready_content/nv_core/common_tools/validation/golden_assets/vehicle/4w/main.usda"
}

sim_resolve_spot_usd_path() {
  local candidate root

  for candidate in \
    "${SPOT_USD_PATH:-}" \
    "${ISAAC_ASSET_ROOT:-}/Isaac/Robots/BostonDynamics/spot/spot.usd" \
    "${LOCAL_ISAAC_ASSET_ROOT:-}/Isaac/Robots/BostonDynamics/spot/spot.usd" \
    "${HOME}/isaacsim_assets/Assets/Isaac/5.1/Isaac/Robots/BostonDynamics/spot/spot.usd"
  do
    candidate="$(sim_strip_file_uri "${candidate}")"
    if [[ -n "${candidate}" && -f "${candidate}" ]]; then
      printf '%s\n' "${candidate}"
      return 0
    fi
  done

  return 1
}

sim_resolve_spot_policy_path() {
  local candidate

  for candidate in \
    "${SPOT_POLICY_PATH:-}" \
    "${ISAAC_ASSET_ROOT:-}/Isaac/Samples/Policies/Spot_Policies/spot_policy.pt" \
    "${LOCAL_ISAAC_ASSET_ROOT:-}/Isaac/Samples/Policies/Spot_Policies/spot_policy.pt" \
    "${HOME}/isaacsim_assets/Assets/Isaac/5.1/Isaac/Samples/Policies/Spot_Policies/spot_policy.pt"
  do
    candidate="$(sim_strip_file_uri "${candidate}")"
    if [[ -n "${candidate}" && -f "${candidate}" ]]; then
      printf '%s\n' "${candidate}"
      return 0
    fi
  done

  return 1
}

sim_resolve_spot_policy_env_path() {
  local candidate

  for candidate in \
    "${SPOT_POLICY_ENV:-}" \
    "${ISAAC_ASSET_ROOT:-}/Isaac/Samples/Policies/Spot_Policies/spot_env.yaml" \
    "${LOCAL_ISAAC_ASSET_ROOT:-}/Isaac/Samples/Policies/Spot_Policies/spot_env.yaml" \
    "${HOME}/isaacsim_assets/Assets/Isaac/5.1/Isaac/Samples/Policies/Spot_Policies/spot_env.yaml"
  do
    candidate="$(sim_strip_file_uri "${candidate}")"
    if [[ -n "${candidate}" && -f "${candidate}" ]]; then
      printf '%s\n' "${candidate}"
      return 0
    fi
  done

  return 1
}

sim_ensure_spot_assets() {
  echo "[INFO] Spot uses Isaac Sim default asset root at runtime (get_assets_root_path)." >&2
  echo "       Optional local overrides: SPOT_USD_PATH / SPOT_POLICY_PATH / SPOT_POLICY_ENV." >&2
  return 0
}

sim_is_drone_robot_type() {
  case "${1:-}" in
    crazyflie|drone|fake_drone|quadcopter|crazyflie_pid|pid_drone)
      return 0
      ;;
    *)
      return 1
      ;;
  esac
}

sim_resolve_drone_usd_path() {
  local candidate

  for candidate in \
    "${CRAZYFLIE_USD_PATH:-}" \
    "${CF2X_USD_PATH:-}" \
    "${QUADCOPTER_USD_PATH:-}" \
    "${PROJECT_ROOT:-}/assets/robots/cf2x/cf2x.usd" \
    "${HOME}/.cache/lc01/isaac_assets/Isaac/5.1/Isaac/Robots/IsaacSim/Quadcopter/quadcopter.usd"
  do
    candidate="$(sim_strip_file_uri "${candidate}")"
    if [[ -n "${candidate}" && -f "${candidate}" ]]; then
      printf '%s\n' "${candidate}"
      return 0
    fi
  done

  return 1
}

sim_resolve_go2_usd_path() {
  local candidate

  for candidate in \
    "${GO2_USD_PATH:-}" \
    "${LOCAL_ISAAC_ASSET_ROOT:-}/Isaac/IsaacLab/Robots/Unitree/Go2/go2.usd" \
    "${LOCAL_ISAAC_ASSET_ROOT:-}/Isaac/Robots/Unitree/Go2/go2.usd" \
    "${HOME}/isaacsim_assets/Assets/Isaac/5.1/Isaac/IsaacLab/Robots/Unitree/Go2/go2.usd" \
    "${HOME}/isaacsim_assets/Assets/Isaac/5.1/Isaac/Robots/Unitree/Go2/go2.usd"
  do
    candidate="$(sim_strip_file_uri "${candidate}")"
    if [[ -n "${candidate}" && -f "${candidate}" ]]; then
      printf '%s\n' "${candidate}"
      return 0
    fi
  done

  return 1
}

sim_scene_slug_from_usd() {
  local scene_usd scene_stem
  scene_usd="$(sim_strip_file_uri "$1")"
  scene_stem="$(basename "${scene_usd}")"
  scene_stem="${scene_stem%.*}"
  printf '%s\n' "$(printf '%s' "${scene_stem}" | tr -c 'A-Za-z0-9_' '_')"
}

sim_resolve_scene_usd_path() {
  local input="$1"
  local dir base

  input="$(sim_strip_file_uri "${input}")"
  if [[ -z "${input}" ]]; then
    return 1
  fi
  if [[ "${input}" != /* ]]; then
    input="${PROJECT_ROOT}/${input}"
  fi
  dir="$(cd "$(dirname "${input}")" && pwd)"
  base="$(basename "${input}")"
  printf '%s\n' "${dir}/${base}"
}

sim_dynamic_routes_json_path() {
  local routes_dir="$1"
  local prefix="$2"
  local scenario="$3"
  printf '%s\n' "${routes_dir}/${prefix}_${scenario}_dynamic_routes.json"
}

sim_dynamic_agent_presets_ready() {
  local routes_json="$1"
  [[ -n "${routes_json}" && -f "${routes_json}" ]]
}

sim_ensure_dynamic_agent_presets() {
  local scene_usd scenario regenerate routes_json scene_slug

  if [[ -z "${PROJECT_ROOT:-}" ]]; then
    echo "[ERROR] sim_ensure_dynamic_agent_presets requires PROJECT_ROOT." >&2
    return 2
  fi

  scenario="${DEMO_PEOPLE_SCENARIO:-people_3}"
  regenerate="${DEMO_REGENERATE_ROUTES:-false}"

  scene_usd="$(sim_resolve_scene_usd_path "${SCENE_USD:-}")" || {
    echo "[ERROR] Missing SCENE_USD for dynamic route preset resolution." >&2
    return 2
  }
  if [[ ! -f "${scene_usd}" ]]; then
    echo "[ERROR] Scene USD not found: ${scene_usd}" >&2
    return 2
  fi
  export SCENE_USD="${scene_usd}"

  scene_slug="$(sim_scene_slug_from_usd "${scene_usd}")"
  if [[ -z "${DEMO_DYNAMIC_ROUTES_DIR:-}" ]]; then
    export DEMO_DYNAMIC_ROUTES_DIR="${PROJECT_ROOT}/configs/demo_agents/generated/${scene_slug}"
  fi
  if [[ -z "${DEMO_DYNAMIC_ROUTES_PREFIX:-}" ]]; then
    export DEMO_DYNAMIC_ROUTES_PREFIX="${scene_slug}"
  fi
  if [[ -z "${LAYOUT_OUTPUT_DIR:-}" ]]; then
    export LAYOUT_OUTPUT_DIR="${PROJECT_ROOT}/outputs/area_placement/${scene_slug}"
  fi

  routes_json="$(sim_dynamic_routes_json_path \
    "${DEMO_DYNAMIC_ROUTES_DIR}" \
    "${DEMO_DYNAMIC_ROUTES_PREFIX}" \
    "${scenario}")"
  export DYNAMIC_ROUTES_JSON="${DYNAMIC_ROUTES_JSON:-${routes_json}}"

  if [[ "${regenerate}" == "true" ]]; then
    echo "[INFO] Regenerating dynamic agent presets (DEMO_REGENERATE_ROUTES=true)."
  elif sim_dynamic_agent_presets_ready "${DYNAMIC_ROUTES_JSON}"; then
    echo "[INFO] Reusing cached dynamic routes: ${DYNAMIC_ROUTES_JSON}"
    return 0
  else
    echo "[INFO] Dynamic routes cache miss for ${scenario}; generating presets."
    echo "       Scene: ${scene_usd}"
    echo "       Output: ${DEMO_DYNAMIC_ROUTES_DIR}"
    echo "       Prefix: ${DEMO_DYNAMIC_ROUTES_PREFIX}"
  fi

  "${PROJECT_ROOT}/scripts/build_demo_dynamic_agent_presets.sh" \
    --scene-usd "${scene_usd}" \
    --output-dir "${DEMO_DYNAMIC_ROUTES_DIR}" \
    --preset-prefix "${DEMO_DYNAMIC_ROUTES_PREFIX}" \
    --skip-html

  if ! sim_dynamic_agent_presets_ready "${DYNAMIC_ROUTES_JSON}"; then
    echo "[ERROR] Dynamic routes JSON still missing after preset build: ${DYNAMIC_ROUTES_JSON}" >&2
    return 2
  fi
}
