#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEFAULT_ISAACLAB_PATH="${REPO_ROOT}/IsaacLab"
ISAACLAB_PATH="${ISAACLAB_PATH:-${DEFAULT_ISAACLAB_PATH}}"

if [[ ! -x "${ISAACLAB_PATH}/isaaclab.sh" && -x "${DEFAULT_ISAACLAB_PATH}/isaaclab.sh" ]]; then
    echo "Ignoring invalid ISAACLAB_PATH=${ISAACLAB_PATH}; using ${DEFAULT_ISAACLAB_PATH}." >&2
    ISAACLAB_PATH="${DEFAULT_ISAACLAB_PATH}"
fi

if [[ ! -x "${ISAACLAB_PATH}/isaaclab.sh" ]]; then
    echo "Unable to find official Isaac Lab at ${ISAACLAB_PATH}." >&2
    echo "Set ISAACLAB_PATH to your Isaac Lab root or install it under ${REPO_ROOT}/IsaacLab." >&2
    exit 2
fi

ISAACLAB_TERM="${TERM:-xterm}"
if [[ "${ISAACLAB_TERM}" == "dumb" ]]; then
    ISAACLAB_TERM="xterm"
fi

ISAACSIM_CUSPARSELT_LIB="${ISAACLAB_PATH}/_isaac_sim/exts/omni.isaac.ml_archive/pip_prebundle/cusparselt/lib"
ISAACSIM_CUFILE_LIB="${ISAACLAB_PATH}/_isaac_sim/exts/omni.isaac.ml_archive/pip_prebundle/nvidia/cufile/lib"
ISAACLAB_LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}"
if [[ -d "${ISAACSIM_CUFILE_LIB}" ]]; then
    ISAACLAB_LD_LIBRARY_PATH="${ISAACSIM_CUFILE_LIB}:${ISAACLAB_LD_LIBRARY_PATH}"
fi
if [[ -d "${ISAACSIM_CUSPARSELT_LIB}" ]]; then
    ISAACLAB_LD_LIBRARY_PATH="${ISAACSIM_CUSPARSELT_LIB}:${ISAACLAB_LD_LIBRARY_PATH}"
fi

cd "${ISAACLAB_PATH}"
env -u CONDA_PREFIX -u CONDA_DEFAULT_ENV -u CONDA_SHLVL \
    ISAACLAB_PATH="${ISAACLAB_PATH}" \
    TERM="${ISAACLAB_TERM}" \
    LD_LIBRARY_PATH="${ISAACLAB_LD_LIBRARY_PATH}" \
    PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
    PYTHONPATH="${REPO_ROOT}/source/datagen_go2:${PYTHONPATH:-}" \
    PIP_CACHE_DIR="${PIP_CACHE_DIR:-/tmp/pip-cache}" \
    ./isaaclab.sh -p "${REPO_ROOT}/Drone/
    _pid_keyboard.py" "$@"
