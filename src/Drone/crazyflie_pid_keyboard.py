#!/usr/bin/env python3
"""Keyboard PID flight demo for the Isaac Lab Crazyflie quadcopter."""

from __future__ import annotations

"""Launch Isaac Sim before importing simulator-dependent modules."""

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from isaaclab.app import AppLauncher


REPO_ROOT = Path(__file__).resolve().parents[1]

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--num-envs", type=int, default=1, help="Number of Crazyflie environments to spawn.")
parser.add_argument("--seed", type=int, default=42, help="Environment random seed.")
parser.add_argument("--hover-height", type=float, default=1.0, help="Initial and reset hover height in meters.")
parser.add_argument("--min-height", type=float, default=0.2, help="Minimum commanded flight height in meters.")
parser.add_argument("--max-height", type=float, default=4.0, help="Maximum commanded flight height in meters.")
parser.add_argument("--target-bound", type=float, default=4.0, help="Max XY target displacement from reset point.")
parser.add_argument("--forward-speed", type=float, default=0.6, help="W/S body-frame forward speed in m/s.")
parser.add_argument("--strafe-speed", type=float, default=0.45, help="A/D body-frame lateral speed in m/s.")
parser.add_argument("--vertical-speed", type=float, default=0.35, help="R/F vertical speed in m/s.")
parser.add_argument("--yaw-rate", type=float, default=0.6, help="Q/E continuous command heading rate in rad/s.")
parser.add_argument("--xy-kp", type=float, default=0.9, help="XY hold-position to velocity gain.")
parser.add_argument("--xy-kd", type=float, default=2.4, help="XY velocity tracking gain.")
parser.add_argument("--xy-acc-limit", type=float, default=1.8, help="XY desired acceleration clamp in m/s^2.")
parser.add_argument("--z-kp", type=float, default=1.1, help="Altitude hold-position to velocity gain.")
parser.add_argument("--z-ki", type=float, default=0.0, help="Altitude PID integral gain.")
parser.add_argument("--z-kd", type=float, default=3.0, help="Altitude velocity tracking gain.")
parser.add_argument("--z-acc-limit", type=float, default=3.0, help="Altitude acceleration clamp in m/s^2.")
parser.add_argument("--att-kp", type=float, default=4.0, help="Roll/pitch attitude proportional gain.")
parser.add_argument("--att-kd", type=float, default=0.35, help="Roll/pitch angular-rate damping gain.")
parser.add_argument("--yaw-kp", type=float, default=1.0, help="Yaw proportional gain.")
parser.add_argument("--yaw-kd", type=float, default=1.2, help="Yaw-rate damping gain.")
parser.add_argument("--yaw-moment-scale", type=float, default=1.0e-4, help="Torque scale for yaw control.")
parser.add_argument(
    "--physical-yaw",
    action=argparse.BooleanOptionalAction,
    default=False,
    help="Apply physical yaw torque. Off by default because it can excite Crazyflie yaw oscillations.",
)
parser.add_argument("--command-tau", type=float, default=0.18, help="Keyboard velocity command smoothing time constant.")
parser.add_argument("--camera-tau", type=float, default=0.45, help="Follow camera smoothing time constant.")
parser.add_argument("--scripted-test", action="store_true", help="Run a deterministic command sequence without keyboard.")
parser.add_argument("--stop-after", type=float, default=None, help="Stop the simulation after this many seconds.")
parser.add_argument("--print-interval", type=float, default=1.0, help="Telemetry print interval in seconds.")
parser.add_argument("--debug-vis", action=argparse.BooleanOptionalAction, default=True, help="Show target marker.")
parser.add_argument(
    "--follow-camera", action=argparse.BooleanOptionalAction, default=True, help="Keep the viewport camera near env 0."
)
AppLauncher.add_app_launcher_args(parser)
args_cli, unknown_args = parser.parse_known_args()
sys.argv = [sys.argv[0]] + unknown_args

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

"""Simulator-dependent imports follow."""

import carb
import omni
import torch

from isaaclab.utils.math import euler_xyz_from_quat, quat_from_euler_xyz, wrap_to_pi
from isaaclab_assets import CRAZYFLIE_CFG
from isaaclab_tasks.direct.quadcopter.quadcopter_env import QuadcopterEnv, QuadcopterEnvCfg


class KeyboardPidQuadcopterEnv(QuadcopterEnv):
    """Quadcopter environment with a taller flight envelope for teleoperation."""

    def _pre_physics_step(self, actions: torch.Tensor):
        self._actions = actions.clone()
        self._thrust.zero_()
        self._moment.zero_()

        self._thrust[:, 0, :2] = self._robot_mass * self._actions[:, :2]
        self._thrust[:, 0, 2] = self._robot_mass * (self._gravity_magnitude + self._actions[:, 2])

        roll, pitch, _ = euler_xyz_from_quat(self._robot.data.root_quat_w)
        ang_vel_w = self._robot.data.root_ang_vel_w
        level_kp = getattr(self.cfg, "level_attitude_kp", 4.0)
        level_kd = getattr(self.cfg, "level_attitude_kd", 0.35)
        level_torque = torch.stack(
            (
                -level_kp * roll - level_kd * ang_vel_w[:, 0],
                -level_kp * pitch - level_kd * ang_vel_w[:, 1],
            ),
            dim=-1,
        ).clamp(-1.0, 1.0)
        self._moment[:, 0, :2] = self.cfg.moment_scale * level_torque
        yaw_moment_scale = getattr(self.cfg, "yaw_moment_scale", self.cfg.moment_scale)
        self._moment[:, 0, 2] = yaw_moment_scale * self._actions[:, 3].clamp(-1.0, 1.0)

    def _apply_action(self):
        self._robot.set_external_force_and_torque(self._thrust, self._moment, body_ids=self._body_id, is_global=True)

    def _get_dones(self) -> tuple[torch.Tensor, torch.Tensor]:
        time_out = self.episode_length_buf >= self.max_episode_length - 1
        pos_z = self._robot.data.root_pos_w[:, 2]
        min_height = getattr(self.cfg, "min_flight_height", 0.05)
        max_height = getattr(self.cfg, "max_flight_height", 4.0)
        died = torch.logical_or(pos_z < min_height * 0.5, pos_z > max_height + 0.5)
        return died, time_out


@dataclass
class PidGains:
    kp: float
    ki: float
    kd: float
    integral_limit: float = 0.0
    output_limit: float | None = None


class TensorPid:
    """Small vectorized PID helper for Isaac Lab torch tensors."""

    def __init__(self, gains: PidGains, num_envs: int, dim: int, device: torch.device | str):
        self.gains = gains
        self.integral = torch.zeros(num_envs, dim, device=device)

    def reset(self, env_ids: torch.Tensor | None = None):
        if env_ids is None:
            self.integral.zero_()
        else:
            self.integral[env_ids] = 0.0

    def update(self, error: torch.Tensor, error_rate: torch.Tensor, dt: float) -> torch.Tensor:
        if self.gains.ki != 0.0:
            self.integral += error * dt
            if self.gains.integral_limit > 0.0:
                self.integral.clamp_(-self.gains.integral_limit, self.gains.integral_limit)
        output = self.gains.kp * error + self.gains.ki * self.integral + self.gains.kd * error_rate
        if self.gains.output_limit is not None:
            output = output.clamp(-self.gains.output_limit, self.gains.output_limit)
        return output


def world_xy_to_yaw_body(vec_w: torch.Tensor, yaw: torch.Tensor) -> torch.Tensor:
    """Rotate world XY vectors into the yaw-aligned body frame."""
    cos_yaw = torch.cos(yaw)
    sin_yaw = torch.sin(yaw)
    return torch.stack(
        (
            vec_w[:, 0] * cos_yaw + vec_w[:, 1] * sin_yaw,
            -vec_w[:, 0] * sin_yaw + vec_w[:, 1] * cos_yaw,
        ),
        dim=-1,
    )


def yaw_body_xy_to_world(vec_b: torch.Tensor, yaw: torch.Tensor) -> torch.Tensor:
    """Rotate yaw-aligned body XY vectors into the world frame."""
    cos_yaw = torch.cos(yaw)
    sin_yaw = torch.sin(yaw)
    return torch.stack(
        (
            vec_b[:, 0] * cos_yaw - vec_b[:, 1] * sin_yaw,
            vec_b[:, 0] * sin_yaw + vec_b[:, 1] * cos_yaw,
        ),
        dim=-1,
    )


def clamp_vector_norm(vec: torch.Tensor, limit: float) -> torch.Tensor:
    """Clamp vectors by norm while preserving direction."""
    if limit <= 0.0:
        return vec
    norm = torch.linalg.norm(vec, dim=-1, keepdim=True).clamp_min(1.0e-6)
    scale = torch.clamp(limit / norm, max=1.0)
    return vec * scale


class CrazyfliePidKeyboardDemo:
    """Maps keyboard commands to PID-controlled Crazyflie flight."""

    def __init__(self):
        self.env = self._create_env()
        self.device = self.env.device
        self.robot = self.env.scene["robot"]
        self.num_envs = self.env.num_envs
        self.step_dt = self.env.step_dt

        self.xy_vel_pid = TensorPid(
            PidGains(args_cli.xy_kd, 0.0, 0.0, output_limit=args_cli.xy_acc_limit),
            self.num_envs,
            2,
            self.device,
        )
        self.z_vel_pid = TensorPid(
            PidGains(args_cli.z_kd, args_cli.z_ki, 0.0, integral_limit=0.4, output_limit=args_cli.z_acc_limit),
            self.num_envs,
            1,
            self.device,
        )

        self.target_pos_w = torch.zeros(self.num_envs, 3, device=self.device)
        self.home_pos_w = torch.zeros_like(self.target_pos_w)
        self.target_yaw_w = torch.zeros(self.num_envs, device=self.device)
        self.command_yaw_w = torch.zeros(self.num_envs, device=self.device)
        self._prev_yaw_w = torch.zeros(self.num_envs, device=self.device)
        self.filtered_cmd_body = torch.zeros(self.num_envs, 3, device=self.device)
        self._planar_velocity_mode = torch.zeros(self.num_envs, dtype=torch.bool, device=self.device)
        self._vertical_velocity_mode = torch.zeros(self.num_envs, dtype=torch.bool, device=self.device)
        self._yaw_velocity_mode = torch.zeros(self.num_envs, dtype=torch.bool, device=self.device)
        self._pressed_keys: set[str] = set()
        self._exit_requested = False
        self._reset_requested = False
        self._sim_time = 0.0
        self._follow_camera = args_cli.follow_camera and not getattr(args_cli, "headless", False)
        self._camera_eye_w: torch.Tensor | None = None
        self._camera_target_w: torch.Tensor | None = None
        self._last_print_time = -args_cli.print_interval
        self._keyboard_enabled = False
        self._max_abs_roll_pitch = 0.0

        self._set_up_keyboard()
        self._print_controls()

    def _create_env(self) -> KeyboardPidQuadcopterEnv:
        cfg = QuadcopterEnvCfg()
        cfg.seed = args_cli.seed
        cfg.scene.num_envs = args_cli.num_envs
        cfg.scene.env_spacing = max(2.5, args_cli.target_bound * 2.0 + 1.0)
        cfg.episode_length_s = 1_000_000.0
        cfg.debug_vis = args_cli.debug_vis
        cfg.robot = CRAZYFLIE_CFG.replace(prim_path="/World/envs/env_.*/Robot")
        cfg.robot.init_state.pos = (0.0, 0.0, args_cli.hover_height)
        cfg.sim.render_interval = cfg.decimation
        if args_cli.device is not None:
            cfg.sim.device = args_cli.device
        cfg.min_flight_height = args_cli.min_height
        cfg.max_flight_height = args_cli.max_height
        cfg.level_attitude_kp = args_cli.att_kp
        cfg.level_attitude_kd = args_cli.att_kd
        cfg.yaw_moment_scale = args_cli.yaw_moment_scale
        return KeyboardPidQuadcopterEnv(cfg=cfg)

    def _set_up_keyboard(self):
        if getattr(args_cli, "headless", False):
            print("[INFO] Headless mode detected; keyboard controls are disabled.", flush=True)
            self._input = None
            self._keyboard = None
            self._sub_keyboard = None
            return
        self._input = carb.input.acquire_input_interface()
        app_window = omni.appwindow.get_default_app_window()
        if app_window is None:
            print("[WARN] No Isaac app window detected; keyboard controls are disabled.", flush=True)
            self._keyboard = None
            self._sub_keyboard = None
            return
        self._keyboard = app_window.get_keyboard()
        if self._keyboard is None:
            print("[WARN] No keyboard device detected; keyboard controls are disabled.", flush=True)
            self._sub_keyboard = None
            return
        self._sub_keyboard = self._input.subscribe_to_keyboard_events(self._keyboard, self._on_keyboard_event)
        self._keyboard_enabled = True

    def _on_keyboard_event(self, event):
        key_name = event.input.name if hasattr(event.input, "name") else str(event.input)
        key_name = key_name.upper()
        motion_keys = {"W", "A", "S", "D", "Q", "E", "R", "F"}
        if event.type == carb.input.KeyboardEventType.KEY_PRESS:
            if key_name in motion_keys:
                self._pressed_keys.add(key_name)
            elif key_name == "SPACE":
                self._pressed_keys.clear()
                self._hold_current_pose()
            elif key_name == "C":
                self._follow_camera = not self._follow_camera
            elif key_name in {"ENTER", "NUMPAD_ENTER", "BACKSPACE"}:
                self._reset_requested = True
            elif key_name == "ESCAPE":
                self._exit_requested = True
        elif event.type == carb.input.KeyboardEventType.KEY_RELEASE:
            self._pressed_keys.discard(key_name)
        return True

    def _print_controls(self):
        if not self._keyboard_enabled:
            print("[INFO] Crazyflie PID demo running without keyboard input; it will hold the hover target.", flush=True)
            return
        print(
            "[INFO] Crazyflie PID keyboard demo ready. Click the Isaac viewport first.\n"
            "       W/S forward/back, A/D strafe, R/F up/down, Q/E yaw, SPACE hover-hold,\n"
            "       C camera toggle, ENTER or BACKSPACE reset, ESC quit.",
            flush=True,
        )

    def _hold_current_pose(self):
        root_pos = self.robot.data.root_pos_w
        _, _, yaw = euler_xyz_from_quat(self.robot.data.root_quat_w)
        self.target_pos_w[:] = root_pos
        self.target_pos_w[:, 2].clamp_(args_cli.min_height, args_cli.max_height)
        self.target_yaw_w[:] = yaw
        self.command_yaw_w[:] = yaw
        self._prev_yaw_w[:] = yaw
        self.filtered_cmd_body.zero_()
        self._planar_velocity_mode.zero_()
        self._vertical_velocity_mode.zero_()
        self._yaw_velocity_mode.zero_()
        self.xy_vel_pid.reset()
        self.z_vel_pid.reset()

    def _reset_targets(self):
        root_pos = self.robot.data.root_pos_w
        _, _, yaw = euler_xyz_from_quat(self.robot.data.root_quat_w)
        self.home_pos_w[:] = root_pos
        self.target_pos_w[:] = root_pos
        self.target_pos_w[:, 2] = args_cli.hover_height
        self.target_pos_w[:, 2].clamp_(args_cli.min_height, args_cli.max_height)
        self.target_yaw_w[:] = yaw
        self.command_yaw_w[:] = yaw
        self._prev_yaw_w[:] = yaw
        self._camera_eye_w = None
        self._camera_target_w = None
        self.filtered_cmd_body.zero_()
        self._planar_velocity_mode.zero_()
        self._vertical_velocity_mode.zero_()
        self._yaw_velocity_mode.zero_()
        self.xy_vel_pid.reset()
        self.z_vel_pid.reset()
        self._sync_env_target_marker()

    def _keyboard_command(self) -> tuple[torch.Tensor, torch.Tensor]:
        cmd = torch.zeros(self.num_envs, 3, device=self.device)
        yaw_rate = torch.zeros(self.num_envs, device=self.device)
        if args_cli.scripted_test:
            t = self._sim_time
            if 2.0 <= t < 5.0:
                cmd[:, 0] = args_cli.forward_speed
            elif 8.0 <= t < 11.0:
                cmd[:, 1] = args_cli.strafe_speed
            elif 14.0 <= t < 17.0:
                cmd[:, 2] = args_cli.vertical_speed
            elif 20.0 <= t < 27.0:
                yaw_rate[:] = args_cli.yaw_rate
            return cmd, yaw_rate

        if "W" in self._pressed_keys:
            cmd[:, 0] += args_cli.forward_speed
        if "S" in self._pressed_keys:
            cmd[:, 0] -= args_cli.forward_speed
        if "A" in self._pressed_keys:
            cmd[:, 1] += args_cli.strafe_speed
        if "D" in self._pressed_keys:
            cmd[:, 1] -= args_cli.strafe_speed
        if "R" in self._pressed_keys:
            cmd[:, 2] += args_cli.vertical_speed
        if "F" in self._pressed_keys:
            cmd[:, 2] -= args_cli.vertical_speed
        if "Q" in self._pressed_keys:
            yaw_rate += args_cli.yaw_rate
        if "E" in self._pressed_keys:
            yaw_rate -= args_cli.yaw_rate
        return cmd, yaw_rate

    def _smooth_command(self, raw_cmd_body: torch.Tensor) -> torch.Tensor:
        if args_cli.command_tau <= 0.0:
            self.filtered_cmd_body[:] = raw_cmd_body
            return self.filtered_cmd_body
        alpha = min(1.0, self.step_dt / (args_cli.command_tau + self.step_dt))
        self.filtered_cmd_body += alpha * (raw_cmd_body - self.filtered_cmd_body)
        return self.filtered_cmd_body

    def _update_targets(self) -> tuple[torch.Tensor, torch.Tensor]:
        cmd_body, yaw_rate_cmd = self._keyboard_command()
        cmd_body = self._smooth_command(cmd_body)
        self.command_yaw_w += yaw_rate_cmd * self.step_dt
        cmd_world = torch.zeros_like(cmd_body)
        cmd_world[:, :2] = yaw_body_xy_to_world(cmd_body[:, :2], self.command_yaw_w)
        cmd_world[:, 2] = cmd_body[:, 2]

        root_pos = self.robot.data.root_pos_w
        planar_active = torch.linalg.norm(cmd_body[:, :2], dim=-1) > 1.0e-3
        vertical_active = torch.abs(cmd_body[:, 2]) > 1.0e-3

        planar_changed = planar_active != self._planar_velocity_mode
        vertical_changed = vertical_active != self._vertical_velocity_mode
        if torch.any(planar_changed):
            changed_ids = planar_changed.nonzero(as_tuple=False).squeeze(-1)
            self.target_pos_w[changed_ids, :2] = root_pos[changed_ids, :2]
            self.xy_vel_pid.reset(changed_ids)
        if torch.any(vertical_changed):
            changed_ids = vertical_changed.nonzero(as_tuple=False).squeeze(-1)
            self.target_pos_w[changed_ids, 2] = root_pos[changed_ids, 2].clamp(args_cli.min_height, args_cli.max_height)
            self.z_vel_pid.reset(changed_ids)
        self._planar_velocity_mode[:] = planar_active
        self._vertical_velocity_mode[:] = vertical_active

        if torch.any(planar_active):
            active_ids = planar_active.nonzero(as_tuple=False).squeeze(-1)
            self.target_pos_w[active_ids, :2] = root_pos[active_ids, :2] + cmd_world[active_ids, :2] * 0.5
        if torch.any(vertical_active):
            active_ids = vertical_active.nonzero(as_tuple=False).squeeze(-1)
            z_target = root_pos[active_ids, 2] + cmd_body[active_ids, 2] * 0.5
            self.target_pos_w[active_ids, 2] = z_target.clamp(args_cli.min_height, args_cli.max_height)

        self._sync_env_target_marker()
        return cmd_body, yaw_rate_cmd

    def _sync_env_target_marker(self):
        if hasattr(self.env, "_desired_pos_w"):
            self.env._desired_pos_w[:] = self.target_pos_w

    def _compute_actions(self) -> torch.Tensor:
        target_vel_body, yaw_rate_cmd = self._update_targets()
        root_pos = self.robot.data.root_pos_w
        root_lin_vel_w = self.robot.data.root_lin_vel_w
        _, _, yaw = euler_xyz_from_quat(self.robot.data.root_quat_w)
        yaw_rate = wrap_to_pi(yaw - self._prev_yaw_w) / self.step_dt
        self._prev_yaw_w[:] = yaw

        actual_vel_body_xy = world_xy_to_yaw_body(root_lin_vel_w[:, :2], self.command_yaw_w)
        hold_error_body_xy = world_xy_to_yaw_body(self.target_pos_w[:, :2] - root_pos[:, :2], self.command_yaw_w)
        hold_vel_body_xy = clamp_vector_norm(
            args_cli.xy_kp * hold_error_body_xy,
            max(args_cli.forward_speed, args_cli.strafe_speed, 0.1),
        )
        desired_vel_body_xy = torch.where(
            self._planar_velocity_mode.unsqueeze(-1),
            target_vel_body[:, :2],
            hold_vel_body_xy,
        )
        vel_error_body_xy = desired_vel_body_xy - actual_vel_body_xy
        acc_body_xy = self.xy_vel_pid.update(vel_error_body_xy, torch.zeros_like(vel_error_body_xy), self.step_dt)
        acc_xy_cmd = yaw_body_xy_to_world(acc_body_xy, self.command_yaw_w)

        hold_z_error = (self.target_pos_w[:, 2] - root_pos[:, 2]).unsqueeze(-1)
        hold_vel_z = (args_cli.z_kp * hold_z_error).clamp(-args_cli.vertical_speed, args_cli.vertical_speed)
        desired_vel_z = torch.where(
            self._vertical_velocity_mode.unsqueeze(-1),
            target_vel_body[:, 2:3],
            hold_vel_z,
        )
        z_vel_error = desired_vel_z - root_lin_vel_w[:, 2:3]
        z_acc_cmd = self.z_vel_pid.update(z_vel_error, torch.zeros_like(z_vel_error), self.step_dt).squeeze(-1)

        if args_cli.physical_yaw:
            yaw_active = torch.abs(yaw_rate_cmd) > 1.0e-3
            yaw_changed = yaw_active != self._yaw_velocity_mode
            if torch.any(yaw_changed):
                changed_ids = yaw_changed.nonzero(as_tuple=False).squeeze(-1)
                self.target_yaw_w[changed_ids] = yaw[changed_ids]
            self._yaw_velocity_mode[:] = yaw_active
            if torch.any(yaw_active):
                active_ids = yaw_active.nonzero(as_tuple=False).squeeze(-1)
                self.target_yaw_w[active_ids] = yaw[active_ids]

            yaw_error = wrap_to_pi(self.target_yaw_w - yaw)
            yaw_hold_action = args_cli.yaw_kp * yaw_error - args_cli.yaw_kd * yaw_rate
            yaw_rate_action = args_cli.yaw_kd * (yaw_rate_cmd - yaw_rate)
            yaw_action = torch.where(yaw_active, yaw_rate_action, yaw_hold_action).clamp(-1.0, 1.0)
        else:
            yaw_action = torch.zeros(self.num_envs, device=self.device)

        return torch.stack((acc_xy_cmd[:, 0], acc_xy_cmd[:, 1], z_acc_cmd, yaw_action), dim=-1)

    def _update_camera(self):
        if not self._follow_camera:
            return
        base_pos = self.robot.data.root_pos_w[0]
        offset_xy = yaw_body_xy_to_world(
            torch.tensor([[-2.4, 0.0]], device=self.device), self.command_yaw_w[0:1]
        )[0]
        desired_eye = base_pos + torch.tensor([offset_xy[0], offset_xy[1], 1.2], device=self.device)
        desired_target = base_pos + torch.tensor([0.0, 0.0, 0.15], device=self.device)
        if self._camera_eye_w is None or self._camera_target_w is None:
            self._camera_eye_w = desired_eye.clone()
            self._camera_target_w = desired_target.clone()
        else:
            alpha = min(1.0, self.step_dt / (args_cli.camera_tau + self.step_dt))
            self._camera_eye_w += alpha * (desired_eye - self._camera_eye_w)
            self._camera_target_w += alpha * (desired_target - self._camera_target_w)
        self.env.sim.set_camera_view(eye=self._camera_eye_w.tolist(), target=self._camera_target_w.tolist())

    def _lock_physical_yaw_to_command(self):
        if args_cli.physical_yaw:
            return
        root_pos = self.robot.data.root_pos_w
        level = torch.zeros_like(self.command_yaw_w)
        root_pose = torch.cat((root_pos, quat_from_euler_xyz(level, level, self.command_yaw_w)), dim=-1)
        root_vel = self.robot.data.root_vel_w.clone()
        root_vel[:, 3:6] = 0.0
        self.robot.write_root_pose_to_sim(root_pose)
        self.robot.write_root_velocity_to_sim(root_vel)

    def _record_stability_metrics(self):
        roll, pitch, _ = euler_xyz_from_quat(self.robot.data.root_quat_w)
        max_abs_roll_pitch = torch.max(torch.abs(torch.stack((roll, pitch), dim=-1))).item()
        self._max_abs_roll_pitch = max(self._max_abs_roll_pitch, max_abs_roll_pitch)

    def _print_telemetry(self, sim_time: float):
        if args_cli.print_interval <= 0.0 or sim_time - self._last_print_time < args_cli.print_interval:
            return
        self._last_print_time = sim_time
        pos = self.robot.data.root_pos_w[0]
        _, _, yaw = euler_xyz_from_quat(self.robot.data.root_quat_w[0:1])
        target = self.target_pos_w[0]
        print(
            "[INFO] pos=({:.2f}, {:.2f}, {:.2f}) target=({:.2f}, {:.2f}, {:.2f}) yaw={:.2f} cmd_yaw={:.2f}".format(
                pos[0].item(),
                pos[1].item(),
                pos[2].item(),
                target[0].item(),
                target[1].item(),
                target[2].item(),
                yaw[0].item(),
                wrap_to_pi(self.command_yaw_w[0:1])[0].item(),
            ),
            flush=True,
        )

    def _print_scripted_summary(self):
        if not args_cli.scripted_test:
            return
        pos = self.robot.data.root_pos_w[0]
        _, _, yaw = euler_xyz_from_quat(self.robot.data.root_quat_w[0:1])
        print(
            "[INFO] scripted-test summary: pos=({:.2f}, {:.2f}, {:.2f}) yaw={:.2f} "
            "cmd_yaw_cont={:.2f} max_abs_roll_pitch={:.4f}".format(
                pos[0].item(),
                pos[1].item(),
                pos[2].item(),
                yaw[0].item(),
                self.command_yaw_w[0].item(),
                self._max_abs_roll_pitch,
            ),
            flush=True,
        )
        if self._max_abs_roll_pitch > 1.0:
            raise RuntimeError("Scripted stability check failed: roll/pitch exceeded 1.0 rad.")

    def run(self):
        self.env.reset()
        self._reset_targets()
        sim_time = 0.0

        while simulation_app.is_running() and not self._exit_requested:
            self._sim_time = sim_time
            if args_cli.stop_after is not None and sim_time >= args_cli.stop_after:
                break
            if self._reset_requested:
                self.env.reset()
                self._reset_targets()
                self._pressed_keys.clear()
                self._reset_requested = False

            with torch.no_grad():
                actions = self._compute_actions()
                _, _, reset_terminated, reset_time_outs, _ = self.env.step(actions)
                if torch.any(reset_terminated | reset_time_outs):
                    self._reset_targets()
                self._lock_physical_yaw_to_command()
                self._record_stability_metrics()

            self._update_camera()
            self._print_telemetry(sim_time)
            sim_time += self.step_dt

        self._print_scripted_summary()
        self.env.close()


def main():
    demo = CrazyfliePidKeyboardDemo()
    demo.run()


if __name__ == "__main__":
    main()
    simulation_app.close()
