"""Crazyflie / quadcopter flight defaults and asset resolution (Isaac-free)."""

from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass
from urllib.parse import urlparse

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[4]
DEFAULT_CF2X_USD_REL = pathlib.Path("assets/robots/cf2x/cf2x.usd")
DEFAULT_QUADCOPTER_USD_SUFFIX = "Isaac/Robots/IsaacSim/Quadcopter/quadcopter.usd"
DEFAULT_QUADCOPTER_BODY_SUBPATH = "body"
DEFAULT_QUADCOPTER_REFERENCE_SUBPATH = "cf2x"
# Legacy Isaac quadcopter.usd layout (override via CRAZYFLIE_*_SUBPATH if needed).
LEGACY_QUADCOPTER_BODY_SUBPATH = "chassis"
LEGACY_QUADCOPTER_REFERENCE_SUBPATH = "quadcopter"
DEFAULT_QUADCOPTER_USD_REMOTE_URL = (
    "https://omniverse-content-production.s3-us-west-2.amazonaws.com/"
    "Assets/Isaac/5.1/Isaac/Robots/IsaacSim/Quadcopter/quadcopter.usd"
)
DEFAULT_SPAWN_Z = 1.0
DEFAULT_GRAVITY = 9.81
DEFAULT_ROBOT_MASS = 0.028
# Isaac Sim quadcopter.usd is much heavier than cf2x; match thrust to the control body.
LEGACY_QUADCOPTER_ROBOT_MASS = 1.0

RAW_KEYBOARD_ROBOT_TYPES = frozenset(
    {
        "crazyflie",
        "crazyflie_pid",
        "quadcopter",
        "drone",
        "fake_drone",
        "pid_drone",
    }
)


class QuadcopterUsdNotFoundError(FileNotFoundError):
    """Raised when no local quadcopter USD can be resolved."""


def uses_raw_keyboard_command(robot_type: str) -> bool:
    return str(robot_type).strip().lower() in RAW_KEYBOARD_ROBOT_TYPES


def _strip_uri_prefix(path: str) -> str:
    return path.replace("file://", "").strip()


def _is_remote_usd_uri(path: str) -> bool:
    text = str(path).strip()
    if not text:
        return False
    if text.startswith(("omniverse://", "http://", "https://", "s3://")):
        return True
    parsed = urlparse(text)
    return parsed.scheme in {"http", "https", "s3", "omniverse"}


def _remote_quadcopter_usd_url() -> str:
    override = os.environ.get("CRAZYFLIE_USD_REMOTE_URL", "").strip()
    if override:
        return override
    return DEFAULT_QUADCOPTER_USD_REMOTE_URL


def _quadcopter_cache_dir() -> pathlib.Path:
    override = os.environ.get("CRAZYFLIE_USD_CACHE_DIR", "").strip()
    if override:
        return pathlib.Path(_strip_uri_prefix(override)).expanduser()
    return (
        pathlib.Path.home()
        / ".cache"
        / "lc01"
        / "isaac_assets"
        / "Isaac"
        / "5.1"
        / "Isaac"
        / "Robots"
        / "IsaacSim"
        / "Quadcopter"
    )


def prefetch_quadcopter_usd_to_cache(remote_url: str | None = None) -> pathlib.Path | None:
    """Best-effort download of quadcopter.usd into a local cache directory."""
    url = remote_url or _remote_quadcopter_usd_url()
    cache_dir = _quadcopter_cache_dir()
    cache_dir.mkdir(parents=True, exist_ok=True)
    dest = cache_dir / "quadcopter.usd"
    if dest.is_file() and dest.stat().st_size > 0:
        return dest.resolve()

    try:
        import urllib.request

        print(f"[INFO] Downloading quadcopter USD to cache: {url}")
        urllib.request.urlretrieve(url, dest)  # noqa: S310
        if dest.is_file() and dest.stat().st_size > 0:
            return dest.resolve()
    except Exception as exc:
        print(f"[WARN] Quadcopter USD prefetch failed: {exc}")
        if dest.is_file():
            dest.unlink(missing_ok=True)
    return None


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return float(default)
    return float(raw)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return bool(default)
    normalized = str(raw).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return bool(default)


@dataclass(frozen=True)
class CrazyflieFlightConfig:
    hover_height: float = 1.0
    min_height: float = 0.2
    max_height: float = 4.0
    target_bound: float = 4.0
    forward_speed: float = 4.0
    strafe_speed: float = 2.5
    vertical_speed: float = 3.5
    yaw_rate: float = 6.0
    xy_kp: float = 0.9
    xy_kd: float = 2.4
    xy_acc_limit: float = 1.8
    z_kp: float = 1.1
    z_ki: float = 0.0
    z_kd: float = 3.0
    z_acc_limit: float = 3.0
    att_kp: float = 4.0
    att_kd: float = 0.35
    yaw_kp: float = 1.0
    yaw_kd: float = 1.2
    moment_scale: float = 0.05
    yaw_moment_scale: float = 1.0e-4
    physical_yaw: bool = False
    command_tau: float = 0.18
    robot_mass: float = DEFAULT_ROBOT_MASS
    gravity: float = DEFAULT_GRAVITY
    thrust_scale: float = 1.0


def load_flight_config() -> CrazyflieFlightConfig:
    return CrazyflieFlightConfig(
        hover_height=_env_float("CRAZYFLIE_HOVER_HEIGHT", 1.0),
        min_height=_env_float("CRAZYFLIE_MIN_HEIGHT", 0.2),
        max_height=_env_float("CRAZYFLIE_MAX_HEIGHT", 4.0),
        target_bound=_env_float("CRAZYFLIE_TARGET_BOUND", 4.0),
        forward_speed=_env_float("CRAZYFLIE_FORWARD_SPEED", 6.0),
        strafe_speed=_env_float("CRAZYFLIE_STRAFE_SPEED", 4.5),
        vertical_speed=_env_float("CRAZYFLIE_VERTICAL_SPEED", 3.5),
        yaw_rate=_env_float("CRAZYFLIE_YAW_RATE", 6.0),
        xy_kp=_env_float("CRAZYFLIE_XY_KP", 0.9),
        xy_kd=_env_float("CRAZYFLIE_XY_KD", 2.4),
        xy_acc_limit=_env_float("CRAZYFLIE_XY_ACC_LIMIT", 1.8),
        z_kp=_env_float("CRAZYFLIE_Z_KP", 1.1),
        z_ki=_env_float("CRAZYFLIE_Z_KI", 0.0),
        z_kd=_env_float("CRAZYFLIE_Z_KD", 3.0),
        z_acc_limit=_env_float("CRAZYFLIE_Z_ACC_LIMIT", 3.0),
        att_kp=_env_float("CRAZYFLIE_ATT_KP", 4.0),
        att_kd=_env_float("CRAZYFLIE_ATT_KD", 0.35),
        yaw_kp=_env_float("CRAZYFLIE_YAW_KP", 1.0),
        yaw_kd=_env_float("CRAZYFLIE_YAW_KD", 1.2),
        moment_scale=_env_float("CRAZYFLIE_MOMENT_SCALE", 0.05),
        yaw_moment_scale=_env_float("CRAZYFLIE_YAW_MOMENT_SCALE", 1.0e-4),
        physical_yaw=_env_bool("CRAZYFLIE_PHYSICAL_YAW", False),
        command_tau=_env_float("CRAZYFLIE_COMMAND_TAU", 0.18),
        robot_mass=_env_float("CRAZYFLIE_MASS", default_robot_mass_for_asset()),
        gravity=_env_float("CRAZYFLIE_GRAVITY", DEFAULT_GRAVITY),
        thrust_scale=_env_float("CRAZYFLIE_THRUST_SCALE", 1.0),
    )


def default_robot_mass_for_asset() -> float:
    """Pick a sane default thrust mass for the configured USD layout."""
    body = quadcopter_body_subpath().strip().lower()
    ref = quadcopter_reference_subpath().strip().lower()
    if body == LEGACY_QUADCOPTER_BODY_SUBPATH or ref == LEGACY_QUADCOPTER_REFERENCE_SUBPATH:
        return LEGACY_QUADCOPTER_ROBOT_MASS
    return DEFAULT_ROBOT_MASS


def default_cf2x_usd_path() -> pathlib.Path:
    override = os.environ.get("CF2X_USD_PATH", "").strip()
    if override:
        return pathlib.Path(_strip_uri_prefix(override)).expanduser().resolve()
    return (PROJECT_ROOT / DEFAULT_CF2X_USD_REL).resolve()


def quadcopter_reference_subpath() -> str:
    override = os.environ.get("CRAZYFLIE_REFERENCE_SUBPATH", "").strip()
    if override:
        return override
    return DEFAULT_QUADCOPTER_REFERENCE_SUBPATH


def quadcopter_body_subpath() -> str:
    override = os.environ.get("CRAZYFLIE_BODY_SUBPATH", "").strip()
    if override:
        return override
    return DEFAULT_QUADCOPTER_BODY_SUBPATH


def local_quadcopter_usd_candidates(assets_root_path: str | None = None) -> tuple[pathlib.Path, ...]:
    candidates: list[pathlib.Path] = [default_cf2x_usd_path()]

    for env_name in ("CRAZYFLIE_USD_PATH", "QUADCOPTER_USD_PATH", "CF2X_USD_PATH"):
        override = os.environ.get(env_name, "").strip()
        if override and not _is_remote_usd_uri(override):
            candidates.append(pathlib.Path(_strip_uri_prefix(override)))

    cache_file = _quadcopter_cache_dir() / "quadcopter.usd"
    candidates.append(cache_file)

    for env_name in ("LOCAL_ISAAC_ASSET_ROOT", "ISAAC_ASSET_ROOT"):
        asset_root = os.environ.get(env_name, "").strip()
        if not asset_root:
            continue
        root = pathlib.Path(_strip_uri_prefix(asset_root))
        candidates.append(root / DEFAULT_QUADCOPTER_USD_SUFFIX)

    if assets_root_path:
        root_text = _strip_uri_prefix(assets_root_path)
        if not root_text.startswith(("omniverse:", "http://", "https://")):
            candidates.append(pathlib.Path(root_text) / DEFAULT_QUADCOPTER_USD_SUFFIX)

    candidates.append(
        pathlib.Path.home()
        / "isaacsim_assets/Assets/Isaac/5.1"
        / DEFAULT_QUADCOPTER_USD_SUFFIX
    )
    return tuple(candidates)


def resolve_local_quadcopter_usd_path(assets_root_path: str | None = None) -> pathlib.Path:
    seen: set[pathlib.Path] = set()
    for candidate in local_quadcopter_usd_candidates(assets_root_path):
        resolved = candidate.expanduser().resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_file():
            return resolved
    raise QuadcopterUsdNotFoundError(
        "Quadcopter USD not found locally. Install assets/robots/cf2x/cf2x.usd, "
        "set CRAZYFLIE_USD_PATH / CF2X_USD_PATH / QUADCOPTER_USD_PATH, "
        "or enable CRAZYFLIE_ALLOW_REMOTE_USD=true to load from Omniverse S3 on demand."
    )


def resolve_quadcopter_usd_uri(assets_root_path: str | None = None) -> str:
    """Resolve quadcopter USD for spawn: local file first, then remote Omniverse URL."""
    for env_name in ("CRAZYFLIE_USD_PATH", "QUADCOPTER_USD_PATH"):
        override = os.environ.get(env_name, "").strip()
        if not override:
            continue
        if _is_remote_usd_uri(override):
            print(f"[INFO] Using configured remote quadcopter USD: {override}")
            return override
        local_path = pathlib.Path(_strip_uri_prefix(override)).expanduser().resolve()
        if local_path.is_file():
            return local_path.as_uri()

    try:
        return resolve_local_quadcopter_usd_path(assets_root_path).as_uri()
    except QuadcopterUsdNotFoundError:
        if not _env_bool("CRAZYFLIE_ALLOW_REMOTE_USD", True):
            raise

        remote = _remote_quadcopter_usd_url()
        if _env_bool("CRAZYFLIE_PREFETCH_USD", False):
            cached = prefetch_quadcopter_usd_to_cache(remote)
            if cached is not None:
                print(f"[INFO] Using prefetched quadcopter USD: {cached}")
                return cached.as_uri()

        print(
            "[INFO] Local quadcopter USD not found; Isaac will fetch on load: "
            f"{remote}"
        )
        return remote


def quadcopter_reference_prim_path(mount_prim_path: str) -> str:
    return f"{mount_prim_path.rstrip('/')}/{quadcopter_reference_subpath()}"


def quadcopter_articulation_root_path(mount_prim_path: str) -> str:
    return (
        f"{quadcopter_reference_prim_path(mount_prim_path).rstrip('/')}/"
        f"{quadcopter_body_subpath()}"
    )


def resolve_quadcopter_articulation_root_path(mount_prim_path: str) -> str:
    """Return articulation / control body under the referenced drone asset."""
    mount = mount_prim_path.rstrip("/")
    ref_path = quadcopter_reference_prim_path(mount)
    body_name = quadcopter_body_subpath()
    candidates = (
        quadcopter_articulation_root_path(mount),
        f"{ref_path}/{LEGACY_QUADCOPTER_BODY_SUBPATH}",
        f"{mount}/{body_name}",
        f"{mount}/{LEGACY_QUADCOPTER_BODY_SUBPATH}",
        f"{mount}/{quadcopter_reference_subpath()}",
        f"{mount}/{LEGACY_QUADCOPTER_REFERENCE_SUBPATH}/{body_name}",
        f"{mount}/{LEGACY_QUADCOPTER_REFERENCE_SUBPATH}/{LEGACY_QUADCOPTER_BODY_SUBPATH}",
        ref_path,
        mount,
    )
    try:
        from isaacsim.core.utils.prims import get_prim_at_path
        from pxr import UsdPhysics

        seen: set[str] = set()
        for candidate in candidates:
            if candidate in seen:
                continue
            seen.add(candidate)
            prim = get_prim_at_path(candidate)
            if prim.IsValid() and prim.HasAPI(UsdPhysics.ArticulationRootAPI):
                return candidate

        ref_prim = get_prim_at_path(quadcopter_reference_prim_path(mount))
        if ref_prim.IsValid():
            for child in ref_prim.GetChildren():
                if child.HasAPI(UsdPhysics.ArticulationRootAPI):
                    return str(child.GetPath())

        mount_prim = get_prim_at_path(mount)
        if mount_prim.IsValid():
            for child in mount_prim.GetChildren():
                if child.HasAPI(UsdPhysics.ArticulationRootAPI):
                    return str(child.GetPath())
    except Exception:
        pass
    return quadcopter_articulation_root_path(mount)


def resolve_spawn_position(position, *, base_height_m: float = DEFAULT_SPAWN_Z):
    import numpy as np

    spawn = np.asarray(position, dtype=np.float64).reshape(-1)
    if spawn.size < 3:
        spawn = np.array([0.0, 0.0, base_height_m], dtype=np.float64)
    else:
        spawn = spawn[:3].copy()
        if abs(float(spawn[2])) < 1e-4:
            spawn[2] = float(base_height_m)

    offset = os.environ.get("CRAZYFLIE_SPAWN_Z_OFFSET", "").strip()
    if offset:
        try:
            spawn[2] += float(offset)
        except ValueError:
            pass
    return spawn.astype(np.float32)
