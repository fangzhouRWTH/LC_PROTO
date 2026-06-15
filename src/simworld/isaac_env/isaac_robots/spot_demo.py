from __future__ import annotations

import os
from pathlib import Path
from typing import Any

try:
    import numpy as np
except Exception:  # pragma: no cover - non-Isaac unit-test environment
    np = None

DEFAULT_SPOT_USD_SUFFIX = "Isaac/Robots/BostonDynamics/spot/spot.usd"
DEFAULT_SPOT_POLICY_SUFFIX = "Isaac/Samples/Policies/Spot_Policies/spot_policy.pt"
DEFAULT_SPOT_POLICY_ENV_SUFFIX = "Isaac/Samples/Policies/Spot_Policies/spot_env.yaml"
DEFAULT_SPOT_SPAWN_Z = 0.8


def _env_path(name: str) -> str:
    return str(os.environ.get(name, "")).strip()


def _candidate_asset_roots() -> list[Path]:
    roots: list[Path] = []
    for raw in (
        _env_path("ISAAC_ASSET_ROOT"),
        _env_path("LOCAL_ISAAC_ASSET_ROOT"),
        _env_path("ISAACSIM_ROOT"),
        str(Path.home() / "isaacsim_assets/Assets/Isaac/5.1"),
    ):
        if not raw:
            continue
        candidate = Path(raw).expanduser()
        if candidate not in roots:
            roots.append(candidate)
    return roots


def _resolve_under_roots(suffix: str, explicit: str) -> Path | None:
    if explicit:
        path = Path(explicit).expanduser()
        if path.is_file():
            return path.resolve()
        return None

    for root in _candidate_asset_roots():
        candidate = root / suffix
        if candidate.is_file():
            return candidate.resolve()
        nested = root / "Isaac" / Path(suffix).relative_to("Isaac")
        if nested.is_file():
            return nested.resolve()
    return None


def resolve_spot_asset_paths() -> tuple[Path, Path, Path]:
    """Return explicit local Spot asset paths when SPOT_* overrides are set."""
    usd_path = _resolve_under_roots(DEFAULT_SPOT_USD_SUFFIX, _env_path("SPOT_USD_PATH"))
    policy_path = _resolve_under_roots(
        DEFAULT_SPOT_POLICY_SUFFIX,
        _env_path("SPOT_POLICY_PATH"),
    )
    policy_env_path = _resolve_under_roots(
        DEFAULT_SPOT_POLICY_ENV_SUFFIX,
        _env_path("SPOT_POLICY_ENV"),
    )

    missing: list[str] = []
    if usd_path is None:
        missing.append("spot.usd")
    if policy_path is None:
        missing.append("spot_policy.pt")
    if policy_env_path is None:
        missing.append("spot_env.yaml")

    if missing:
        roots = ", ".join(str(root) for root in _candidate_asset_roots()) or "(none)"
        raise FileNotFoundError(
            "Spot assets are missing: "
            + ", ".join(missing)
            + ". Install Isaac asset pack "
            f"'{DEFAULT_SPOT_USD_SUFFIX}' and "
            f"'{Path(DEFAULT_SPOT_POLICY_SUFFIX).parent}' under ISAAC_ASSET_ROOT, "
            "or set SPOT_USD_PATH / SPOT_POLICY_PATH / SPOT_POLICY_ENV. "
            f"Searched roots: {roots}"
        )

    return usd_path, policy_path, policy_env_path


def resolve_spot_spawn_position(
    position,
    *,
    base_height_m: float = DEFAULT_SPOT_SPAWN_Z,
) -> Any:
    if np is None:
        spawn = [float(value) for value in position]
        if len(spawn) < 3:
            spawn = [0.0, 0.0, float(base_height_m)]
        else:
            spawn = spawn[:3]
            if abs(float(spawn[2])) < 1e-4:
                spawn[2] = float(base_height_m)
    else:
        spawn = np.asarray(position, dtype=np.float64).reshape(-1)
        if spawn.size < 3:
            spawn = np.array([0.0, 0.0, base_height_m], dtype=np.float64)
        else:
            spawn = spawn[:3].copy()
            if abs(float(spawn[2])) < 1e-4:
                spawn[2] = float(base_height_m)
    offset = _env_path("SPOT_SPAWN_Z_OFFSET")
    if offset:
        try:
            spawn[2] += float(offset)
        except ValueError:
            pass
    return spawn


def _spot_uses_explicit_asset_paths() -> bool:
    return any(
        _env_path(name)
        for name in ("SPOT_USD_PATH", "SPOT_POLICY_PATH", "SPOT_POLICY_ENV")
    )


def _build_spot_policy(
    *,
    prim_path: str,
    name: str,
    position: Any,
    usd_path: Path,
    policy_path: Path,
    policy_env_path: Path,
) -> Any:
    from isaacsim.robot.policy.examples.controllers import PolicyController
    from isaacsim.robot.policy.examples.robots.spot import SpotFlatTerrainPolicy

    class _LcSpotFlatTerrainPolicy(SpotFlatTerrainPolicy):
        def __init__(self) -> None:
            PolicyController.__init__(
                self,
                name,
                prim_path,
                None,
                str(usd_path),
                position,
                None,
            )
            self.load_policy(str(policy_path), str(policy_env_path))
            self._action_scale = 0.2
            self._previous_action = np.zeros(12)
            self._policy_counter = 0

    return _LcSpotFlatTerrainPolicy()


def _create_spot_policy(*, prim_path: str, name: str, position: Any) -> Any:
    if _spot_uses_explicit_asset_paths():
        usd_path, policy_path, policy_env_path = resolve_spot_asset_paths()
        return _build_spot_policy(
            prim_path=prim_path,
            name=name,
            position=position,
            usd_path=usd_path,
            policy_path=policy_path,
            policy_env_path=policy_env_path,
        )

    from ..isaac_adaptor import isaac_context as iscctx

    policy_examples = iscctx.get_isaac_context().robot_policy_examples
    return policy_examples.SpotFlatTerrainPolicy(
        prim_path=prim_path,
        name=name,
        position=position,
    )


class SpotDemo:
    def __init__(self, name):
        self.name = name
        self.spot_prim_path = "/World/Spot_" + name
        self.root_prim_path = self.spot_prim_path
        self.initialized = False
        self.need_reinit = True
        self.command_cache = (
            np.zeros(3, dtype=np.float32) if np is not None else [0.0, 0.0, 0.0]
        )
        self.spot = None
        self._spawn_error: str | None = None
        self._spawn_position: Any = None

    def spawn(self, position):
        self._spawn_position = resolve_spot_spawn_position(position)
        self.spot = None
        self.initialized = False
        self.need_reinit = True
        self._spawn_error = None
        print(
            "[INFO] Spot spawn staged: "
            f"prim={self.spot_prim_path} position={self._spawn_position}"
        )
        print("[INFO] Spot policy load runs after Play via Isaac asset root.")

    def initialize(self):
        self.initialize_spot()

    def initialize_spot(self):
        if self._spawn_position is None:
            self.mark_reinit_required()
            if self._spawn_error:
                print(f"[ERROR] Spot initialize skipped: {self._spawn_error}")
            return

        if self.spot is None:
            try:
                self.spot = _create_spot_policy(
                    prim_path=self.spot_prim_path,
                    name=self.name,
                    position=self._spawn_position,
                )
            except Exception as exc:
                self._spawn_error = f"{type(exc).__name__}: {exc}"
                self.mark_reinit_required()
                print(f"[ERROR] Spot policy load failed: {self._spawn_error}")
                return

        try:
            self.spot.initialize()
            self.initialized = True
            self.need_reinit = False
            print("[INFO] Spot initialized.")
        except Exception as exc:
            self.mark_reinit_required()
            print(f"[ERROR] Spot initialize failed: {type(exc).__name__}: {exc}")

    def mark_reinit_required(self):
        self.initialized = False
        self.need_reinit = True

    def reset(self):
        if self.spot is not None and hasattr(self.spot, "reset"):
            self.spot.reset()

    def forward(self, stepsize):
        if not self.initialized or self.spot is None:
            return

        try:
            self.spot.forward(stepsize, self.command_cache)
        except Exception:
            self.mark_reinit_required()
            raise

    def step(self, command):
        if np is None:
            raise RuntimeError("Spot step requires numpy in the Isaac runtime.")
        command = np.asarray(command, dtype=np.float32).reshape(-1)
        if command.size != 3:
            raise ValueError(
                f"Spot command must have 3 values, got shape {command.shape}"
            )

        self.command_cache = command.copy()
