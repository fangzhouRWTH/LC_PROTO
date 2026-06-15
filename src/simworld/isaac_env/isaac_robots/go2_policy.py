"""Unitree Go2 rough-terrain policy controller for Isaac Sim."""

from __future__ import annotations

import io
import pathlib
from typing import Optional

import numpy as np
import omni
import torch
from isaacsim.core.utils.rotations import quat_to_rot_matrix
from isaacsim.core.utils.types import ArticulationAction
from isaacsim.robot.policy.examples.controllers import PolicyController
from isaacsim.robot.policy.examples.controllers.config_loader import (
    get_physics_properties,
)
from .go2_config import (
    ACTION_DIM,
    OBS_DIM,
    resolve_go2_articulation_root_path,
    is_torchscript_policy,
    omniverse_readable_path,
    resolve_go2_usd_uri,
)
from .go2_rsl_actor import load_rsl_actor_checkpoint
from .go2_training_config import (
    Go2TrainingConfig,
    load_env_config_for_runtime,
    resolve_env_config_name,
    resolve_policy_checkpoint_name,
)


def _optional_isaac_assets_root() -> str | None:
    try:
        from isaacsim.storage.native import get_assets_root_path

        return get_assets_root_path()
    except RuntimeError as exc:
        print(f"[WARN] Isaac assets root unavailable, using local Go2 USD lookup: {exc}")
        return None


class Go2RoughTerrainPolicy(PolicyController):
    """Unitree Go2 locomotion policy exported from Isaac Lab / RSL-RL."""

    def __init__(
        self,
        prim_path: str,
        root_path: Optional[str] = None,
        name: str = "go2",
        usd_path: Optional[str] = None,
        position: Optional[np.ndarray] = None,
        orientation: Optional[np.ndarray] = None,
        policy_dir: str | pathlib.Path | None = None,
        policy_checkpoint: str | None = None,
        env_config: str | None = None,
    ) -> None:
        if usd_path is None:
            usd_path = resolve_go2_usd_uri(_optional_isaac_assets_root())
        from isaacsim.core.utils.prims import get_prim_at_path
        from isaacsim.core.utils.stage import add_reference_to_stage

        prim = get_prim_at_path(prim_path)
        if not prim.IsValid():
            add_reference_to_stage(usd_path, prim_path)
        if root_path is None:
            root_path = resolve_go2_articulation_root_path(prim_path)

        print(f"[INFO] Go2 USD reference: {usd_path}")
        print(f"[INFO] Go2 articulation root: {root_path}")

        super().__init__(name, prim_path, root_path, usd_path, position, orientation)

        checkpoint_name = policy_checkpoint or resolve_policy_checkpoint_name()
        env_name = env_config or resolve_env_config_name()
        self.training_config = Go2TrainingConfig.resolve(
            policy_dir=policy_dir,
            policy_checkpoint=checkpoint_name,
            env_config=env_name,
        )
        for line in self.training_config.summary_lines():
            print(f"[INFO] Go2 training config: {line}")

        self._policy_mode = "rsl"
        self.load_go2_policy(
            str(self.training_config.checkpoint_path),
            str(self.training_config.env_path),
        )

        self._action_scale = self.training_config.action_scale
        self._ang_vel_obs_scale = self.training_config.ang_vel_obs_scale
        self._joint_vel_obs_scale = self.training_config.joint_vel_obs_scale
        self._previous_action = np.zeros(ACTION_DIM, dtype=np.float32)
        self._policy_counter = 0
        if not hasattr(self, "action"):
            self.action = np.zeros(ACTION_DIM, dtype=np.float32)

    def load_go2_policy(self, policy_file_path: str, policy_env_path: str) -> None:
        self.policy_env_params = load_env_config_for_runtime(policy_env_path)
        self._decimation, self._dt, self.render_interval = get_physics_properties(
            self.policy_env_params
        )

        policy_path = pathlib.Path(policy_file_path)
        if is_torchscript_policy(policy_path):
            file_content = omni.client.read_file(
                omniverse_readable_path(policy_path)
            )[2]
            file = io.BytesIO(memoryview(file_content).tobytes())
            self.policy = torch.jit.load(file)
            self._policy_mode = "jit"
            print(f"[INFO] Loaded Go2 TorchScript policy: {policy_path}")
            return

        hidden_dims = self.training_config.actor_hidden_dims
        self.policy = load_rsl_actor_checkpoint(policy_path, hidden_dims=hidden_dims)
        self._policy_mode = "rsl"
        print(
            "[INFO] Loaded Go2 RSL-RL actor checkpoint: "
            f"{policy_path} hidden_dims={hidden_dims}"
        )

    def initialize(self, physics_sim_view=None) -> None:
        super().initialize(
            physics_sim_view=physics_sim_view,
            set_articulation_props=True,
        )
        self._apply_training_default_joint_pose()

    def _compute_action(self, obs: np.ndarray) -> np.ndarray:
        with torch.no_grad():
            obs_tensor = torch.from_numpy(obs).view(1, -1).float()
            action = self.policy(obs_tensor)
            return action.detach().view(-1).numpy()

    def _compute_observation(self, command: np.ndarray) -> np.ndarray:
        ang_vel_I = self.robot.get_angular_velocity()
        _, q_IB = self.robot.get_world_pose()

        R_IB = quat_to_rot_matrix(q_IB)
        R_BI = R_IB.transpose()
        ang_vel_b = np.matmul(R_BI, ang_vel_I)
        gravity_b = np.matmul(R_BI, np.array([0.0, 0.0, -1.0], dtype=np.float32))

        current_joint_pos = self.robot.get_joint_positions()
        current_joint_vel = self.robot.get_joint_velocities()
        default_pos = np.asarray(self.default_pos, dtype=np.float32)

        obs = np.zeros(OBS_DIM, dtype=np.float32)
        obs[0:3] = ang_vel_b * self._ang_vel_obs_scale
        obs[3:6] = gravity_b
        obs[6:9] = command
        obs[9:21] = current_joint_pos - default_pos
        obs[21:33] = current_joint_vel * self._joint_vel_obs_scale
        obs[33:45] = self._previous_action
        return obs

    def forward(self, dt: float, command: np.ndarray) -> None:
        del dt  # decimation is handled via policy_env_params.

        if self._policy_counter % self._decimation == 0:
            obs = self._compute_observation(command)
            self.action = self._compute_action(obs)
            self._previous_action = self.action.copy()

        default_pos = np.asarray(self.default_pos, dtype=np.float32)
        target_pos = default_pos + (self.action * self._action_scale)
        self.robot.apply_action(ArticulationAction(joint_positions=target_pos))
        self._policy_counter += 1

    def _apply_training_default_joint_pose(self) -> None:
        joint_names = list(self.robot.dof_names)
        target = np.asarray(self.default_pos, dtype=np.float32).copy()
        configured = self.training_config.default_joint_pos
        for index, joint_name in enumerate(joint_names):
            if joint_name in configured:
                target[index] = float(configured[joint_name])
        self.robot.set_joint_positions(target)
        zero_vel = np.zeros(len(joint_names), dtype=np.float32)
        self.robot.set_joint_velocities(zero_vel)
