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

sim_export_isaac_asset_root_if_available() {
  local resolved

  if resolved="$(sim_resolve_isaac_asset_root)"; then
    export ISAAC_ASSET_ROOT="${resolved}"
    return 0
  fi

  return 1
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
