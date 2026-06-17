"""Numpy PID flight controller ported from src/Drone/crazyflie_pid_keyboard.py."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .crazyflie_config import CrazyflieFlightConfig


@dataclass
class PidGains:
    kp: float
    ki: float
    kd: float
    integral_limit: float = 0.0
    output_limit: float | None = None


class NumpyPid:
    """Small PID helper for single-quadcopter simworld control."""

    def __init__(self, gains: PidGains, dim: int):
        self.gains = gains
        self.integral = np.zeros(dim, dtype=np.float64)

    def reset(self) -> None:
        self.integral.fill(0.0)

    def update(self, error: np.ndarray, error_rate: np.ndarray, dt: float) -> np.ndarray:
        if self.gains.ki != 0.0:
            self.integral += error * dt
            if self.gains.integral_limit > 0.0:
                np.clip(
                    self.integral,
                    -self.gains.integral_limit,
                    self.gains.integral_limit,
                    out=self.integral,
                )
        output = (
            self.gains.kp * error
            + self.gains.ki * self.integral
            + self.gains.kd * error_rate
        )
        if self.gains.output_limit is not None:
            limit = float(self.gains.output_limit)
            np.clip(output, -limit, limit, out=output)
        return output


def wrap_to_pi(angle: float) -> float:
    return float((angle + np.pi) % (2.0 * np.pi) - np.pi)


def world_xy_to_yaw_body(vec_w: np.ndarray, yaw: float) -> np.ndarray:
    cos_yaw = np.cos(yaw)
    sin_yaw = np.sin(yaw)
    return np.array(
        [
            vec_w[0] * cos_yaw + vec_w[1] * sin_yaw,
            -vec_w[0] * sin_yaw + vec_w[1] * cos_yaw,
        ],
        dtype=np.float64,
    )


def yaw_body_xy_to_world(vec_b: np.ndarray, yaw: float) -> np.ndarray:
    cos_yaw = np.cos(yaw)
    sin_yaw = np.sin(yaw)
    return np.array(
        [
            vec_b[0] * cos_yaw - vec_b[1] * sin_yaw,
            vec_b[0] * sin_yaw + vec_b[1] * cos_yaw,
        ],
        dtype=np.float64,
    )


def clamp_vector_norm(vec: np.ndarray, limit: float) -> np.ndarray:
    if limit <= 0.0:
        return vec
    norm = max(float(np.linalg.norm(vec)), 1.0e-6)
    scale = min(limit / norm, 1.0)
    return vec * scale


@dataclass
class CrazyfliePidState:
    target_pos_w: np.ndarray
    home_pos_w: np.ndarray
    target_yaw_w: float
    command_yaw_w: float
    prev_yaw_w: float
    filtered_cmd_body: np.ndarray
    planar_velocity_mode: bool
    vertical_velocity_mode: bool
    yaw_velocity_mode: bool


class CrazyfliePidController:
    """Maps velocity commands to world-frame accelerations and yaw action."""

    def __init__(self, config: CrazyflieFlightConfig | None = None):
        self.cfg = config or CrazyflieFlightConfig()
        self.xy_vel_pid = NumpyPid(
            PidGains(self.cfg.xy_kd, 0.0, 0.0, output_limit=self.cfg.xy_acc_limit),
            2,
        )
        self.z_vel_pid = NumpyPid(
            PidGains(
                self.cfg.z_kd,
                self.cfg.z_ki,
                0.0,
                integral_limit=0.4,
                output_limit=self.cfg.z_acc_limit,
            ),
            1,
        )
        self.state = CrazyfliePidState(
            target_pos_w=np.zeros(3, dtype=np.float64),
            home_pos_w=np.zeros(3, dtype=np.float64),
            target_yaw_w=0.0,
            command_yaw_w=0.0,
            prev_yaw_w=0.0,
            filtered_cmd_body=np.zeros(3, dtype=np.float64),
            planar_velocity_mode=False,
            vertical_velocity_mode=False,
            yaw_velocity_mode=False,
        )

    def reset_targets(self, root_pos: np.ndarray, yaw: float) -> None:
        root_pos = np.asarray(root_pos, dtype=np.float64).reshape(3)
        self.state.home_pos_w[:] = root_pos
        self.state.target_pos_w[:] = root_pos
        self.state.target_pos_w[2] = np.clip(
            float(self.cfg.hover_height),
            self.cfg.min_height,
            self.cfg.max_height,
        )
        self.state.target_yaw_w = float(yaw)
        self.state.command_yaw_w = float(yaw)
        self.state.prev_yaw_w = float(yaw)
        self.state.filtered_cmd_body.fill(0.0)
        self.state.planar_velocity_mode = False
        self.state.vertical_velocity_mode = False
        self.state.yaw_velocity_mode = False
        self.xy_vel_pid.reset()
        self.z_vel_pid.reset()

    def hold_current_pose(self, root_pos: np.ndarray, yaw: float) -> None:
        root_pos = np.asarray(root_pos, dtype=np.float64).reshape(3)
        self.state.target_pos_w[:] = root_pos
        self.state.target_pos_w[2] = np.clip(
            root_pos[2],
            self.cfg.min_height,
            self.cfg.max_height,
        )
        self.state.target_yaw_w = float(yaw)
        self.state.command_yaw_w = float(yaw)
        self.state.prev_yaw_w = float(yaw)
        self.state.filtered_cmd_body.fill(0.0)
        self.state.planar_velocity_mode = False
        self.state.vertical_velocity_mode = False
        self.state.yaw_velocity_mode = False
        self.xy_vel_pid.reset()
        self.z_vel_pid.reset()

    def _smooth_command(self, raw_cmd_body: np.ndarray, dt: float) -> np.ndarray:
        if self.cfg.command_tau <= 0.0:
            self.state.filtered_cmd_body[:] = raw_cmd_body
            return self.state.filtered_cmd_body
        alpha = min(1.0, dt / (self.cfg.command_tau + dt))
        self.state.filtered_cmd_body += alpha * (raw_cmd_body - self.state.filtered_cmd_body)
        return self.state.filtered_cmd_body

    def _update_targets(
        self,
        root_pos: np.ndarray,
        cmd_body: np.ndarray,
        yaw_rate_cmd: float,
        dt: float,
    ) -> tuple[np.ndarray, float]:
        cmd_body = self._smooth_command(cmd_body, dt)
        self.state.command_yaw_w = wrap_to_pi(self.state.command_yaw_w + yaw_rate_cmd * dt)

        cmd_world = np.zeros(3, dtype=np.float64)
        cmd_world[:2] = yaw_body_xy_to_world(cmd_body[:2], self.state.command_yaw_w)
        cmd_world[2] = cmd_body[2]

        planar_active = float(np.linalg.norm(cmd_body[:2])) > 1.0e-3
        vertical_active = abs(float(cmd_body[2])) > 1.0e-3

        if planar_active != self.state.planar_velocity_mode:
            self.state.target_pos_w[:2] = root_pos[:2]
            self.xy_vel_pid.reset()
        if vertical_active != self.state.vertical_velocity_mode:
            self.state.target_pos_w[2] = np.clip(
                root_pos[2],
                self.cfg.min_height,
                self.cfg.max_height,
            )
            self.z_vel_pid.reset()
        self.state.planar_velocity_mode = planar_active
        self.state.vertical_velocity_mode = vertical_active

        if planar_active:
            self.state.target_pos_w[:2] = root_pos[:2] + cmd_world[:2] * 0.5
        if vertical_active:
            z_target = root_pos[2] + cmd_body[2] * 0.5
            self.state.target_pos_w[2] = np.clip(
                z_target,
                self.cfg.min_height,
                self.cfg.max_height,
            )

        return cmd_body, yaw_rate_cmd

    def compute_actions(
        self,
        root_pos: np.ndarray,
        root_lin_vel_w: np.ndarray,
        yaw: float,
        cmd_body: np.ndarray,
        yaw_rate_cmd: float,
        dt: float,
    ) -> np.ndarray:
        root_pos = np.asarray(root_pos, dtype=np.float64).reshape(3)
        root_lin_vel_w = np.asarray(root_lin_vel_w, dtype=np.float64).reshape(3)
        cmd_body = np.asarray(cmd_body, dtype=np.float64).reshape(3)

        target_vel_body, yaw_rate_cmd = self._update_targets(
            root_pos,
            cmd_body,
            float(yaw_rate_cmd),
            dt,
        )

        yaw_rate = wrap_to_pi(yaw - self.state.prev_yaw_w) / max(dt, 1.0e-6)
        self.state.prev_yaw_w = float(yaw)

        actual_vel_body_xy = world_xy_to_yaw_body(root_lin_vel_w[:2], self.state.command_yaw_w)
        hold_error_body_xy = world_xy_to_yaw_body(
            self.state.target_pos_w[:2] - root_pos[:2],
            self.state.command_yaw_w,
        )
        hold_vel_body_xy = clamp_vector_norm(
            self.cfg.xy_kp * hold_error_body_xy,
            max(self.cfg.forward_speed, self.cfg.strafe_speed, 0.1),
        )
        if self.state.planar_velocity_mode:
            desired_vel_body_xy = target_vel_body[:2]
        else:
            desired_vel_body_xy = hold_vel_body_xy
        vel_error_body_xy = desired_vel_body_xy - actual_vel_body_xy
        acc_body_xy = self.xy_vel_pid.update(
            vel_error_body_xy,
            np.zeros(2, dtype=np.float64),
            dt,
        )
        acc_xy_cmd = yaw_body_xy_to_world(acc_body_xy, self.state.command_yaw_w)

        hold_z_error = self.state.target_pos_w[2] - root_pos[2]
        hold_vel_z = np.clip(
            self.cfg.z_kp * hold_z_error,
            -self.cfg.vertical_speed,
            self.cfg.vertical_speed,
        )
        desired_vel_z = target_vel_body[2] if self.state.vertical_velocity_mode else hold_vel_z
        z_vel_error = np.array([desired_vel_z - root_lin_vel_w[2]], dtype=np.float64)
        z_acc_cmd = float(
            self.z_vel_pid.update(
                z_vel_error,
                np.zeros(1, dtype=np.float64),
                dt,
            )[0]
        )

        if self.cfg.physical_yaw:
            yaw_active = abs(float(yaw_rate_cmd)) > 1.0e-3
            if yaw_active != self.state.yaw_velocity_mode:
                self.state.target_yaw_w = float(yaw)
            self.state.yaw_velocity_mode = yaw_active
            if yaw_active:
                self.state.target_yaw_w = float(yaw)

            yaw_error = wrap_to_pi(self.state.target_yaw_w - yaw)
            yaw_hold_action = self.cfg.yaw_kp * yaw_error - self.cfg.yaw_kd * yaw_rate
            yaw_rate_action = self.cfg.yaw_kd * (yaw_rate_cmd - yaw_rate)
            yaw_action = yaw_rate_action if yaw_active else yaw_hold_action
            yaw_action = float(np.clip(yaw_action, -1.0, 1.0))
        else:
            yaw_action = 0.0

        return np.array(
            [acc_xy_cmd[0], acc_xy_cmd[1], z_acc_cmd, yaw_action],
            dtype=np.float32,
        )
