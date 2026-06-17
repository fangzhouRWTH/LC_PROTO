"""Isaac Sim runtime controller for Crazyflie-style PID quadcopter flight."""

from __future__ import annotations

import numpy as np

from .crazyflie_config import (
    CrazyflieFlightConfig,
    load_flight_config,
    resolve_quadcopter_articulation_root_path,
)
from .crazyflie_pid import CrazyfliePidController


def _is_transient_physics_error(exc: BaseException) -> bool:
    text = str(exc)
    return (
        "needs to created before wrapping it as view" in text
        or "invalidated" in text.lower()
        or "can't find articulations" in text.lower()
        or "getvelocities" in text.lower()
    )


def _read_prim_mass(prim_path: str, fallback: float) -> float:
    try:
        from pxr import UsdPhysics

        from isaacsim.core.utils.prims import get_prim_at_path

        prim = get_prim_at_path(prim_path)
        if not prim.IsValid():
            return float(fallback)
        mass_api = UsdPhysics.MassAPI(prim)
        if not mass_api:
            mass_api = UsdPhysics.MassAPI.Apply(prim)
        mass = mass_api.GetMassAttr().Get()
        if mass is None or float(mass) <= 0.0:
            return float(fallback)
        return float(mass)
    except Exception:
        return float(fallback)


class CrazyfliePidFlightController:
    """Applies PID accelerations to the quadcopter chassis via external wrench."""

    def __init__(
        self,
        mount_prim_path: str,
        name: str,
        position: np.ndarray,
        config: CrazyflieFlightConfig | None = None,
    ) -> None:
        self.mount_prim_path = mount_prim_path
        self.prim_path = resolve_quadcopter_articulation_root_path(mount_prim_path)
        self.name = name
        self.position = np.asarray(position, dtype=np.float32).reshape(3)
        self.config = config or load_flight_config()
        self.pid = CrazyfliePidController(self.config)
        self._command = np.zeros(4, dtype=np.float32)
        self._body = None
        self._initialized = False
        self._robot_mass = float(self.config.robot_mass)

    def invalidate(self) -> None:
        self._initialized = False
        self._body = None

    def initialize(self, physics_sim_view=None) -> None:
        from isaacsim.core.prims import SingleRigidPrim
        from isaacsim.core.utils.rotations import quat_to_euler_angles

        self.invalidate()
        self._body = SingleRigidPrim(
            prim_path=self.prim_path,
            name=self.name,
        )
        self._body.initialize(physics_sim_view=physics_sim_view)

        target_mass = float(self.config.robot_mass)
        measured_mass = float(self._body.get_mass())
        try:
            self._body.set_mass(target_mass)
        except Exception as exc:
            print(f"[WARN] Crazyflie set_mass failed; using measured mass if available: {exc}")
        measured_mass = float(self._body.get_mass())
        if measured_mass > 1.0e-6:
            self._robot_mass = measured_mass
        else:
            usd_mass = _read_prim_mass(self.prim_path, target_mass)
            self._robot_mass = usd_mass if usd_mass > 1.0e-6 else target_mass

        position, orientation = self._body.get_world_pose()
        _, _, yaw = quat_to_euler_angles(np.asarray(orientation, dtype=np.float64))
        self.pid.reset_targets(np.asarray(position, dtype=np.float64), float(yaw))
        self._initialized = True
        hover_thrust = self._robot_mass * self.config.gravity * self.config.thrust_scale
        print(
            "[INFO] Crazyflie PID controller initialized: "
            f"mount={self.mount_prim_path} body={self.prim_path} "
            f"mass={self._robot_mass:.4f} kg target_mass={target_mass:.4f} kg "
            f"hover_thrust={hover_thrust:.4f} N thrust_scale={self.config.thrust_scale:.2f}"
        )
        if self._robot_mass > target_mass * 1.5:
            print(
                "[WARN] Crazyflie simulated mass is much larger than CRAZYFLIE_MASS. "
                "Try CRAZYFLIE_THRUST_SCALE="
                f"{self._robot_mass / max(target_mass, 1.0e-6):.1f} or fix the USD body mass."
            )

    @property
    def initialized(self) -> bool:
        return self._initialized

    def set_command(self, command: np.ndarray) -> None:
        command = np.asarray(command, dtype=np.float32).reshape(-1)
        if command.size == 3:
            command = np.array(
                [command[0], command[1], 0.0, command[2]],
                dtype=np.float32,
            )
        elif command.size != 4:
            raise ValueError(f"Crazyflie command must have 3 or 4 values, got {command.size}")
        self._command = command.copy()

    def forward(self, dt: float) -> None:
        if not self._initialized or self._body is None:
            return

        from isaacsim.core.utils.rotations import quat_to_euler_angles

        position, orientation = self._body.get_world_pose()
        root_pos = np.asarray(position, dtype=np.float64)
        root_quat = np.asarray(orientation, dtype=np.float64)
        root_lin_vel = np.asarray(self._body.get_linear_velocity(), dtype=np.float64)
        ang_vel = np.asarray(self._body.get_angular_velocity(), dtype=np.float64)

        roll, pitch, yaw = quat_to_euler_angles(root_quat)
        cmd_body = np.array(
            [
                float(self._command[0]),
                float(self._command[1]),
                float(self._command[2]),
            ],
            dtype=np.float64,
        )
        yaw_rate_cmd = float(self._command[3])
        actions = self.pid.compute_actions(
            root_pos,
            root_lin_vel,
            float(yaw),
            cmd_body,
            yaw_rate_cmd,
            float(dt),
        )

        thrust_scale = float(self.config.thrust_scale)
        force = np.zeros((1, 3), dtype=np.float32)
        force[0, :2] = thrust_scale * self._robot_mass * actions[:2]
        force[0, 2] = (
            thrust_scale
            * self._robot_mass
            * (self.config.gravity + float(actions[2]))
        )

        level_torque = np.array(
            [
                -self.config.att_kp * roll - self.config.att_kd * ang_vel[0],
                -self.config.att_kp * pitch - self.config.att_kd * ang_vel[1],
            ],
            dtype=np.float64,
        )
        level_torque = np.clip(level_torque, -1.0, 1.0)
        torque = np.zeros((1, 3), dtype=np.float32)
        torque[0, :2] = self.config.moment_scale * level_torque
        torque[0, 2] = self.config.yaw_moment_scale * float(np.clip(actions[3], -1.0, 1.0))

        self._apply_body_wrench(force, torque)

    def apply_yaw_lock_after_physics(self) -> None:
        """Match src/Drone: lock virtual yaw after the physics step integrates thrust."""
        if not self._initialized or self._body is None or self.config.physical_yaw:
            return

        from isaacsim.core.utils.rotations import quat_to_euler_angles

        position, orientation = self._body.get_world_pose()
        root_pos = np.asarray(position, dtype=np.float64)
        root_lin_vel = np.asarray(self._body.get_linear_velocity(), dtype=np.float64)
        self._lock_physical_yaw_to_command(root_pos, root_lin_vel)

    def _apply_body_wrench(self, force: np.ndarray, torque: np.ndarray) -> None:
        if self._body is None:
            return
        self._body._rigid_prim_view.apply_forces_and_torques_at_pos(
            force,
            torque,
            is_global=True,
        )

    def _lock_physical_yaw_to_command(
        self,
        root_pos: np.ndarray,
        root_lin_vel: np.ndarray,
    ) -> None:
        from isaacsim.core.utils.rotations import euler_angles_to_quat

        command_yaw = float(self.pid.state.command_yaw_w)
        orientation = euler_angles_to_quat(np.array([0.0, 0.0, command_yaw], dtype=np.float64))
        self._body.set_world_pose(root_pos.astype(np.float32), orientation.astype(np.float32))
        self._body.set_linear_velocity(np.asarray(root_lin_vel, dtype=np.float32))
        self._body.set_angular_velocity(np.zeros(3, dtype=np.float32))

    def reset(self) -> None:
        if not self._initialized or self._body is None:
            return
        from isaacsim.core.utils.rotations import quat_to_euler_angles

        position, orientation = self._body.get_world_pose()
        _, _, yaw = quat_to_euler_angles(np.asarray(orientation, dtype=np.float64))
        self.pid.reset_targets(np.asarray(position, dtype=np.float64), float(yaw))

    def hold_current_pose(self) -> None:
        if not self._initialized or self._body is None:
            return
        from isaacsim.core.utils.rotations import quat_to_euler_angles

        position, orientation = self._body.get_world_pose()
        _, _, yaw = quat_to_euler_angles(np.asarray(orientation, dtype=np.float64))
        self.pid.hold_current_pose(np.asarray(position, dtype=np.float64), float(yaw))
        self._command.fill(0.0)


is_transient_physics_error = _is_transient_physics_error
