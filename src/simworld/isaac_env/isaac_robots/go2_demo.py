from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Any

import yaml

try:
    import numpy as np
except Exception:  # pragma: no cover - non-Isaac unit-test environment
    np = None


PROJECT_ROOT = Path(__file__).resolve().parents[4]
UNITREEGO_DIR = PROJECT_ROOT / "unitreego"
DEFAULT_ENV_CONFIG = UNITREEGO_DIR / "env.yaml"
DEFAULT_AGENT_CONFIG = UNITREEGO_DIR / "agent.yaml"
DEFAULT_CHECKPOINT = UNITREEGO_DIR / "model_5300.pt"
DEFAULT_GO2_USD = (
    "https://omniverse-content-production.s3-us-west-2.amazonaws.com/"
    "Assets/Isaac/5.1/Isaac/IsaacLab/Robots/Unitree/Go2/go2.usd"
)
GO2_JOINT_NAMES = (
    "FL_hip_joint",
    "RL_hip_joint",
    "FR_hip_joint",
    "RR_hip_joint",
    "FL_thigh_joint",
    "RL_thigh_joint",
    "FR_thigh_joint",
    "RR_thigh_joint",
    "FL_calf_joint",
    "RL_calf_joint",
    "FR_calf_joint",
    "RR_calf_joint",
)
DEFAULT_GO2_JOINT_POSITIONS = {
    "FL_hip_joint": 0.1,
    "RL_hip_joint": 0.1,
    "FR_hip_joint": -0.1,
    "RR_hip_joint": -0.1,
    "FL_thigh_joint": 0.8,
    "RL_thigh_joint": 1.0,
    "FR_thigh_joint": 0.8,
    "RR_thigh_joint": 1.0,
    "FL_calf_joint": -1.5,
    "RL_calf_joint": -1.5,
    "FR_calf_joint": -1.5,
    "RR_calf_joint": -1.5,
}


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None or str(value).strip() == "":
        return bool(default)
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return bool(default)


def _env_float(name: str, default: float) -> float:
    value = os.environ.get(name)
    if value is None or str(value).strip() == "":
        return float(default)
    try:
        return float(value)
    except ValueError:
        return float(default)


def _float_from_config(raw: Any, default: float) -> float:
    if raw is None:
        return float(default)
    try:
        return float(raw)
    except (TypeError, ValueError):
        return float(default)


def _int_from_config(raw: Any, default: int) -> int:
    if raw is None:
        return int(default)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(default)


def _resolve_path_env(name: str, default: Path) -> Path:
    return Path(os.environ.get(name, str(default))).expanduser()


def _zeros(size: int):
    if np is None:
        return [0.0 for _ in range(size)]
    return np.zeros(size, dtype=np.float32)


def _float_vector(values: Any):
    if np is None:
        return [float(value) for value in values]
    return np.asarray(values, dtype=np.float32).reshape(-1)


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.expanduser().open(encoding="utf-8") as handle:
        data = yaml.unsafe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"YAML root must be a mapping: {path}")
    return data


def _nested_dict(data: dict[str, Any], *keys: str) -> dict[str, Any]:
    current: Any = data
    for key in keys:
        if not isinstance(current, dict):
            return {}
        current = current.get(key)
    return current if isinstance(current, dict) else {}


def _position_from_config(
    raw: Any,
    default: tuple[float, float, float],
) -> tuple[float, float, float]:
    if not isinstance(raw, (list, tuple)) or len(raw) < 3:
        return default
    return (float(raw[0]), float(raw[1]), float(raw[2]))


def _range_from_config(raw: Any, default: tuple[float, float]) -> tuple[float, float]:
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        return default
    try:
        return (float(raw[0]), float(raw[1]))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Go2TrainingArtifacts:
    env_config_path: Path
    agent_config_path: Path
    checkpoint_path: Path
    asset_usd: str
    joint_names: tuple[str, ...]
    default_joint_positions: dict[str, float]
    base_height_m: float
    action_scale: float
    actuator_stiffness: float
    actuator_damping: float
    effort_limit: float
    velocity_limit: float
    command_ranges: tuple[
        tuple[float, float],
        tuple[float, float],
        tuple[float, float],
    ]
    policy_period_s: float
    actor_hidden_dims: tuple[int, ...]
    policy_input_dim: int = 45
    action_dim: int = 12

    @classmethod
    def from_env(cls) -> "Go2TrainingArtifacts":
        env_config_path = _resolve_path_env("GO2_ENV_CONFIG", DEFAULT_ENV_CONFIG)
        agent_config_path = _resolve_path_env("GO2_AGENT_CONFIG", DEFAULT_AGENT_CONFIG)
        checkpoint_path = _resolve_path_env("GO2_CHECKPOINT", DEFAULT_CHECKPOINT)

        env_cfg = _load_yaml(env_config_path) if env_config_path.exists() else {}
        agent_cfg = _load_yaml(agent_config_path) if agent_config_path.exists() else {}

        sim_cfg = _nested_dict(env_cfg, "sim")
        robot_cfg = _nested_dict(env_cfg, "scene", "robot")
        spawn_cfg = _nested_dict(robot_cfg, "spawn")
        init_state = _nested_dict(robot_cfg, "init_state")
        actuator_cfg = _nested_dict(robot_cfg, "actuators", "base_legs")
        action_cfg = _nested_dict(env_cfg, "actions", "joint_pos")
        command_ranges_cfg = _nested_dict(env_cfg, "commands", "base_velocity", "ranges")
        policy_cfg = _nested_dict(agent_cfg, "policy")

        default_positions = dict(DEFAULT_GO2_JOINT_POSITIONS)
        raw_joint_pos = init_state.get("joint_pos")
        if isinstance(raw_joint_pos, dict):
            default_positions.update(
                {
                    str(key): float(value)
                    for key, value in raw_joint_pos.items()
                    if str(key) in GO2_JOINT_NAMES
                }
            )

        init_pos = _position_from_config(
            init_state.get("pos"),
            (0.0, 0.0, 0.4),
        )
        hidden_dims = policy_cfg.get("actor_hidden_dims", (512, 256, 128))
        if not isinstance(hidden_dims, (list, tuple)):
            hidden_dims = (512, 256, 128)

        action_scale_default = float(action_cfg.get("scale") or 0.25)
        command_ranges = (
            _range_from_config(command_ranges_cfg.get("lin_vel_x"), (-1.0, 1.0)),
            _range_from_config(command_ranges_cfg.get("lin_vel_y"), (-0.4, 0.4)),
            _range_from_config(command_ranges_cfg.get("ang_vel_z"), (-1.0, 1.0)),
        )
        policy_period_default = max(
            0.0,
            _float_from_config(sim_cfg.get("dt"), 0.005)
            * max(1, _int_from_config(env_cfg.get("decimation"), 4)),
        )

        return cls(
            env_config_path=env_config_path,
            agent_config_path=agent_config_path,
            checkpoint_path=checkpoint_path,
            asset_usd=str(
                os.environ.get("GO2_ASSET_USD")
                or spawn_cfg.get("usd_path")
                or DEFAULT_GO2_USD
            ),
            joint_names=GO2_JOINT_NAMES,
            default_joint_positions=default_positions,
            base_height_m=float(init_pos[2]),
            action_scale=_env_float("GO2_ACTION_SCALE", action_scale_default),
            actuator_stiffness=_env_float(
                "GO2_ACTUATOR_STIFFNESS",
                _float_from_config(actuator_cfg.get("stiffness"), 25.0),
            ),
            actuator_damping=_env_float(
                "GO2_ACTUATOR_DAMPING",
                _float_from_config(actuator_cfg.get("damping"), 0.5),
            ),
            effort_limit=_env_float(
                "GO2_EFFORT_LIMIT",
                _float_from_config(
                    actuator_cfg.get("saturation_effort"),
                    _float_from_config(actuator_cfg.get("effort_limit"), 23.5),
                ),
            ),
            velocity_limit=_env_float(
                "GO2_VELOCITY_LIMIT",
                _float_from_config(actuator_cfg.get("velocity_limit"), 30.0),
            ),
            command_ranges=command_ranges,
            policy_period_s=_env_float("GO2_POLICY_PERIOD_S", policy_period_default),
            actor_hidden_dims=tuple(int(value) for value in hidden_dims),
        )

    @property
    def default_joint_vector(self):
        values = [float(self.default_joint_positions[name]) for name in self.joint_names]
        if np is None:
            return values
        return np.asarray(values, dtype=np.float32)


def resolve_go2_spawn_position(
    position: Any,
    *,
    base_height_m: float = 0.4,
) -> Any:
    if np is None:
        spawn_position = [float(value) for value in position]
        if len(spawn_position) != 3:
            raise ValueError(
                f"Go2 spawn position must have 3 values, got {len(spawn_position)}"
            )
    else:
        spawn_position = np.asarray(position, dtype=np.float32).reshape(-1)
        if spawn_position.size != 3:
            raise ValueError(
                f"Go2 spawn position must have 3 values, got shape {spawn_position.shape}"
            )
    explicit_offset = os.environ.get("GO2_SPAWN_Z_OFFSET")
    if explicit_offset is not None and str(explicit_offset).strip() != "":
        spawn_position[2] += float(explicit_offset)
    elif abs(float(spawn_position[2])) < 0.05:
        spawn_position[2] = float(base_height_m)
    return spawn_position


class Go2RslRlPolicy:
    def __init__(self, artifacts: Go2TrainingArtifacts):
        self.artifacts = artifacts
        self.enabled = _env_bool("GO2_ENABLE_POLICY", True)
        self.device = os.environ.get("GO2_POLICY_DEVICE", "cpu")
        self.model = None
        self.torch = None
        self.loaded = False
        self.load_error = ""

    def load(self) -> bool:
        if not self.enabled:
            self.load_error = "disabled by GO2_ENABLE_POLICY"
            return False
        if self.loaded:
            return True
        try:
            import torch
            import torch.nn as nn
        except Exception as exc:
            self.load_error = f"torch unavailable: {exc}"
            return False

        checkpoint_path = self.artifacts.checkpoint_path
        if not checkpoint_path.exists():
            self.load_error = f"checkpoint not found: {checkpoint_path}"
            return False

        checkpoint = torch.load(checkpoint_path, map_location="cpu")
        state_dict = checkpoint.get("model_state_dict", checkpoint)
        if not isinstance(state_dict, dict):
            self.load_error = f"checkpoint missing model_state_dict: {checkpoint_path}"
            return False

        actor0 = state_dict.get("actor.0.weight")
        actor_out = state_dict.get("actor.6.weight")
        if actor0 is None or actor_out is None:
            self.load_error = "checkpoint does not look like an RSL-RL ActorCritic"
            return False

        obs_dim = int(actor0.shape[1])
        action_dim = int(actor_out.shape[0])
        hidden_dims = (
            int(state_dict["actor.0.weight"].shape[0]),
            int(state_dict["actor.2.weight"].shape[0]),
            int(state_dict["actor.4.weight"].shape[0]),
        )

        class _Actor(nn.Module):
            def __init__(self):
                super().__init__()
                layers: list[nn.Module] = []
                last_dim = obs_dim
                for hidden_dim in hidden_dims:
                    layers.append(nn.Linear(last_dim, hidden_dim))
                    layers.append(nn.ELU())
                    last_dim = hidden_dim
                layers.append(nn.Linear(last_dim, action_dim))
                self.actor = nn.Sequential(*layers)

            def forward(self, obs):
                return self.actor(obs)

        if self.device.startswith("cuda") and not torch.cuda.is_available():
            self.device = "cpu"

        model = _Actor().to(self.device)
        model.load_state_dict(state_dict, strict=False)
        model.eval()

        self.model = model
        self.torch = torch
        self.loaded = True
        return True

    def infer(self, observation: np.ndarray) -> np.ndarray:
        if not self.loaded and not self.load():
            return np.zeros(self.artifacts.action_dim, dtype=np.float32)
        obs = np.asarray(observation, dtype=np.float32).reshape(1, -1)
        with self.torch.no_grad():
            tensor = self.torch.as_tensor(obs, dtype=self.torch.float32, device=self.device)
            action = self.model(tensor).detach().cpu().numpy().reshape(-1)
        return action.astype(np.float32)


def _load_single_articulation_class():
    try:
        from isaacsim.core.prims import SingleArticulation

        return SingleArticulation
    except Exception:
        from omni.isaac.core.articulations import Articulation

        return Articulation


def _load_articulation_action_class():
    try:
        from isaacsim.core.utils.types import ArticulationAction

        return ArticulationAction
    except Exception:
        from omni.isaac.core.utils.types import ArticulationAction

        return ArticulationAction


class Go2Demo:
    def __init__(self, name: str):
        self.name = name
        self.go2_prim_path = "/World/Go2_" + name
        self.root_prim_path = self.go2_prim_path
        self.initialized = False
        self.need_reinit = True
        self.artifacts = Go2TrainingArtifacts.from_env()
        self.command_cache = _zeros(3)
        self.last_action = _zeros(self.artifacts.action_dim)
        self.articulation = None
        self.dof_indices: list[int] = []
        self.policy = Go2RslRlPolicy(self.artifacts)
        self._policy_warning_printed = False
        self._policy_time_accumulator = self.artifacts.policy_period_s
        self._has_policy_action = False

    def spawn(self, position):
        from ..isaac_adaptor import isaac_context as iscctx

        context = iscctx.get_isaac_context()
        stage = context.omni_usd.get_context().get_stage()
        if stage is None:
            raise RuntimeError("Cannot spawn Go2 without an open USD stage.")

        spawn_position = resolve_go2_spawn_position(
            position,
            base_height_m=self.artifacts.base_height_m,
        )
        context.add_reference_to_stage(self.artifacts.asset_usd, self.go2_prim_path)
        for _ in range(2):
            context.update()

        prim = stage.GetPrimAtPath(self.go2_prim_path)
        if not prim.IsValid():
            raise RuntimeError(
                f"Go2 root prim was not created: {self.go2_prim_path}. "
                "Check GO2_ASSET_USD or the Isaac asset root/network."
            )

        SingleArticulation = _load_single_articulation_class()
        self.articulation = SingleArticulation(
            prim_path=self.go2_prim_path,
            name=self.name,
            position=spawn_position,
        )
        print(
            "[INFO] Go2 asset referenced: "
            f"prim={self.go2_prim_path} asset={self.artifacts.asset_usd}"
        )
        self.initialize()

    def initialize(self):
        if self.articulation is None:
            self.mark_reinit_required()
            return

        try:
            self.articulation.initialize()
            self._sync_dof_indices()
            self._apply_actuator_parameters()
            self._apply_default_joint_pose()
            self._hold_default_pose_target()
            self._policy_time_accumulator = self.artifacts.policy_period_s
            self._has_policy_action = False
            self.initialized = True
            self.need_reinit = False
            if self.policy.load():
                print(
                    "[INFO] Go2 policy checkpoint loaded: "
                    f"{self.artifacts.checkpoint_path} "
                    f"period={self.artifacts.policy_period_s:.4f}s"
                )
            else:
                print(f"[WARN] Go2 policy not active: {self.policy.load_error}")
            print("[INFO] Go2 initialized.")
        except Exception as exc:
            self.mark_reinit_required()
            print(f"[ERROR] Go2 initialize failed: {type(exc).__name__}: {exc}")

    def mark_reinit_required(self):
        self.initialized = False
        self.need_reinit = True

    def reset(self):
        if self.articulation is not None and hasattr(self.articulation, "reset"):
            self.articulation.reset()

    def forward(self, stepsize):
        if not self.initialized or self.articulation is None:
            return
        if not self.policy.loaded:
            if self.policy.load():
                print(
                    "[INFO] Go2 policy checkpoint loaded: "
                    f"{self.artifacts.checkpoint_path} "
                    f"period={self.artifacts.policy_period_s:.4f}s"
                )
            else:
                if not self._policy_warning_printed:
                    self._policy_warning_printed = True
                    print(f"[WARN] Go2 policy not active: {self.policy.load_error}")
                self._hold_default_pose_target()
                return

        try:
            self._policy_time_accumulator += max(0.0, float(stepsize or 0.0))
            if (
                not self._has_policy_action
                or self.artifacts.policy_period_s <= 0.0
                or self._policy_time_accumulator + 1e-9 >= self.artifacts.policy_period_s
            ):
                observation = self._build_policy_observation()
                action = self.policy.infer(observation)
                self.last_action = np.clip(action, -100.0, 100.0)
                self._has_policy_action = True
                if self.artifacts.policy_period_s > 0.0:
                    self._policy_time_accumulator %= self.artifacts.policy_period_s
                else:
                    self._policy_time_accumulator = 0.0
            self._apply_joint_position_action(self.last_action)
        except Exception:
            self.mark_reinit_required()
            raise

    def step(self, command):
        command = _float_vector(command)
        if len(command) != 3:
            raise ValueError(
                f"Go2 command must have 3 values, got {len(command)}"
            )
        if np is not None:
            command_ranges = np.asarray(self.artifacts.command_ranges, dtype=np.float32)
            command = np.clip(command, command_ranges[:, 0], command_ranges[:, 1])
        else:
            command = [
                min(max(float(value), low), high)
                for value, (low, high) in zip(command, self.artifacts.command_ranges)
            ]
        self.command_cache = command.copy() if hasattr(command, "copy") else list(command)

    def _sync_dof_indices(self) -> None:
        self.dof_indices = []
        for joint_name in self.artifacts.joint_names:
            try:
                self.dof_indices.append(int(self.articulation.get_dof_index(joint_name)))
            except Exception:
                self.dof_indices.append(len(self.dof_indices))

    def _apply_default_joint_pose(self) -> None:
        default_positions = self._full_joint_vector_from_go2_order(
            self.artifacts.default_joint_vector,
            fallback_current=True,
        )
        try:
            self.articulation.set_joint_positions(default_positions)
            if hasattr(self.articulation, "set_joints_default_state"):
                self.articulation.set_joints_default_state(positions=default_positions)
        except Exception as exc:
            print(f"[WARN] Failed to apply Go2 default joint pose: {exc}")

    def _apply_actuator_parameters(self) -> None:
        if np is None or not self.dof_indices:
            return

        joint_indices = np.asarray(self.dof_indices, dtype=np.int32)
        stiffnesses = np.full(
            (1, len(joint_indices)),
            self.artifacts.actuator_stiffness,
            dtype=np.float32,
        )
        dampings = np.full(
            (1, len(joint_indices)),
            self.artifacts.actuator_damping,
            dtype=np.float32,
        )
        max_efforts = np.full(
            (1, len(joint_indices)),
            self.artifacts.effort_limit,
            dtype=np.float32,
        )

        applied = False
        view = getattr(self.articulation, "_articulation_view", None)
        if view is not None:
            try:
                view.set_gains(
                    kps=stiffnesses,
                    kds=dampings,
                    joint_indices=joint_indices,
                    save_to_usd=True,
                )
                view.set_gains(
                    kps=stiffnesses,
                    kds=dampings,
                    joint_indices=joint_indices,
                    save_to_usd=False,
                )
                view.set_max_efforts(values=max_efforts, joint_indices=joint_indices)
                self._try_apply_velocity_limit(view, joint_indices)
                applied = True
            except Exception as exc:
                print(
                    "[WARN] Failed to apply Go2 actuator parameters through "
                    f"articulation view: {exc}"
                )

        if not applied:
            controller = getattr(self.articulation, "_articulation_controller", None)
            if controller is not None:
                try:
                    controller.set_gains(
                        kps=self._full_joint_vector_from_go2_order(
                            np.full(
                                len(joint_indices),
                                self.artifacts.actuator_stiffness,
                                dtype=np.float32,
                            ),
                            fallback_current=False,
                        ),
                        kds=self._full_joint_vector_from_go2_order(
                            np.full(
                                len(joint_indices),
                                self.artifacts.actuator_damping,
                                dtype=np.float32,
                            ),
                            fallback_current=False,
                        ),
                        save_to_usd=True,
                    )
                    controller.set_max_efforts(
                        self._full_joint_vector_from_go2_order(
                            np.full(
                                len(joint_indices),
                                self.artifacts.effort_limit,
                                dtype=np.float32,
                            ),
                            fallback_current=False,
                        )
                    )
                    applied = True
                except Exception as exc:
                    print(
                        "[WARN] Failed to apply Go2 actuator parameters through "
                        f"controller: {exc}"
                    )

        if applied:
            print(
                "[INFO] Go2 actuator parameters loaded: "
                f"stiffness={self.artifacts.actuator_stiffness} "
                f"damping={self.artifacts.actuator_damping} "
                f"effort_limit={self.artifacts.effort_limit} "
                f"velocity_limit={self.artifacts.velocity_limit}"
            )

    def _try_apply_velocity_limit(self, view, joint_indices: np.ndarray) -> None:
        physics_view = getattr(view, "_physics_view", None)
        if physics_view is None or not hasattr(physics_view, "get_dof_max_velocities"):
            return
        if not hasattr(physics_view, "set_dof_max_velocities"):
            return
        try:
            max_velocities = physics_view.get_dof_max_velocities()
            max_velocities[0, joint_indices] = float(self.artifacts.velocity_limit)
            physics_view.set_dof_max_velocities(max_velocities, np.asarray([0], dtype=np.int32))
        except Exception as exc:
            print(f"[WARN] Failed to apply Go2 velocity limit: {exc}")

    def _hold_default_pose_target(self) -> None:
        if np is None:
            return
        try:
            self._apply_joint_position_action(np.zeros(self.artifacts.action_dim, dtype=np.float32))
        except Exception as exc:
            print(f"[WARN] Failed to apply Go2 hold target: {exc}")

    def _build_policy_observation(self) -> np.ndarray:
        base_ang_vel = self._safe_array_call("get_angular_velocity", 3, scale=0.2)
        projected_gravity = self._projected_gravity()
        joint_pos = self._go2_order_joint_positions()
        joint_vel = self._go2_order_joint_velocities() * 0.05
        joint_pos_rel = joint_pos - self.artifacts.default_joint_vector
        return np.concatenate(
            [
                base_ang_vel,
                projected_gravity,
                self.command_cache,
                joint_pos_rel,
                joint_vel,
                self.last_action,
            ]
        ).astype(np.float32)

    def _safe_array_call(self, method_name: str, size: int, *, scale: float = 1.0) -> np.ndarray:
        try:
            value = getattr(self.articulation, method_name)()
            array = np.asarray(value, dtype=np.float32).reshape(-1)
            if array.size >= size:
                return array[:size] * float(scale)
        except Exception:
            pass
        return np.zeros(size, dtype=np.float32)

    def _projected_gravity(self) -> np.ndarray:
        try:
            _, orientation = self.articulation.get_world_pose()
            quat = np.asarray(orientation, dtype=np.float32).reshape(-1)
            if quat.size >= 4:
                return _quat_rotate_inverse(
                    quat[:4],
                    np.asarray([0.0, 0.0, -1.0], dtype=np.float32),
                )
        except Exception:
            pass
        return np.asarray([0.0, 0.0, -1.0], dtype=np.float32)

    def _go2_order_joint_positions(self) -> np.ndarray:
        return self._go2_order_joint_values(
            "get_joint_positions",
            self.artifacts.default_joint_vector,
        )

    def _go2_order_joint_velocities(self) -> np.ndarray:
        return self._go2_order_joint_values(
            "get_joint_velocities",
            np.zeros(self.artifacts.action_dim, dtype=np.float32),
        )

    def _go2_order_joint_values(self, method_name: str, fallback: np.ndarray) -> np.ndarray:
        try:
            raw = np.asarray(
                getattr(self.articulation, method_name)(),
                dtype=np.float32,
            ).reshape(-1)
            values = np.asarray(fallback, dtype=np.float32).copy()
            for output_index, dof_index in enumerate(self.dof_indices):
                if 0 <= dof_index < raw.size:
                    values[output_index] = raw[dof_index]
            return values
        except Exception:
            return np.asarray(fallback, dtype=np.float32).copy()

    def _apply_joint_position_action(self, action: np.ndarray) -> None:
        go2_targets = self.artifacts.default_joint_vector + (
            self.artifacts.action_scale * np.asarray(action, dtype=np.float32)
        )
        full_targets = self._full_joint_vector_from_go2_order(
            go2_targets,
            fallback_current=True,
        )
        ArticulationAction = _load_articulation_action_class()
        self.articulation.apply_action(ArticulationAction(joint_positions=full_targets))

    def _full_joint_vector_from_go2_order(
        self,
        go2_values: np.ndarray,
        *,
        fallback_current: bool,
    ) -> np.ndarray:
        try:
            current = np.asarray(
                self.articulation.get_joint_positions(),
                dtype=np.float32,
            ).reshape(-1)
        except Exception:
            current = np.asarray([], dtype=np.float32)

        num_dof = int(getattr(self.articulation, "num_dof", 0) or current.size or len(go2_values))
        if fallback_current and current.size == num_dof:
            full = current.copy()
        else:
            full = np.zeros(num_dof, dtype=np.float32)

        for source_index, dof_index in enumerate(self.dof_indices or range(len(go2_values))):
            if 0 <= dof_index < full.size:
                full[dof_index] = float(go2_values[source_index])
        return full


def _quat_rotate_inverse(quat_wxyz: np.ndarray, vec: np.ndarray) -> np.ndarray:
    quat = np.asarray(quat_wxyz, dtype=np.float32)
    vector = np.asarray(vec, dtype=np.float32)
    w, x, y, z = quat
    q_vec = np.asarray([x, y, z], dtype=np.float32)
    uv = np.cross(q_vec, vector)
    uuv = np.cross(q_vec, uv)
    rotated = vector - 2.0 * (w * uv - uuv)
    return rotated.astype(np.float32)
