import unittest

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

from isaac_env.isaac_robots.crazyflie_config import (
    RAW_KEYBOARD_ROBOT_TYPES,
    uses_raw_keyboard_command,
)

try:
    from isaac_env.isaac_robots.crazyflie_pid import (
        CrazyfliePidController,
        world_xy_to_yaw_body,
        yaw_body_xy_to_world,
    )
except ImportError:  # pragma: no cover
    CrazyfliePidController = None
    world_xy_to_yaw_body = None
    yaw_body_xy_to_world = None


class CrazyfliePidTest(unittest.TestCase):
    def setUp(self):
        if np is None or CrazyfliePidController is None:
            self.skipTest("numpy or crazyflie_pid unavailable")

    def test_frame_transform_round_trip(self):
        yaw = 0.75
        vec_w = np.array([1.2, -0.4], dtype=np.float64)
        vec_b = world_xy_to_yaw_body(vec_w, yaw)
        restored = yaw_body_xy_to_world(vec_b, yaw)
        np.testing.assert_allclose(restored, vec_w, atol=1.0e-6)

    def test_hover_hold_returns_finite_actions(self):
        controller = CrazyfliePidController()
        root_pos = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        controller.reset_targets(root_pos, 0.0)
        actions = controller.compute_actions(
            root_pos=root_pos,
            root_lin_vel_w=np.zeros(3, dtype=np.float64),
            yaw=0.0,
            cmd_body=np.zeros(3, dtype=np.float64),
            yaw_rate_cmd=0.0,
            dt=0.02,
        )
        self.assertEqual(actions.shape, (4,))
        self.assertTrue(np.all(np.isfinite(actions)))

    def test_forward_velocity_command_sets_planar_mode(self):
        controller = CrazyfliePidController()
        root_pos = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        controller.reset_targets(root_pos, 0.0)
        controller.compute_actions(
            root_pos=root_pos,
            root_lin_vel_w=np.zeros(3, dtype=np.float64),
            yaw=0.0,
            cmd_body=np.array([0.6, 0.0, 0.0], dtype=np.float64),
            yaw_rate_cmd=0.0,
            dt=0.02,
        )
        self.assertTrue(controller.state.planar_velocity_mode)

    def test_vertical_velocity_command_sets_vertical_mode(self):
        controller = CrazyfliePidController()
        root_pos = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        controller.reset_targets(root_pos, 0.0)
        controller.compute_actions(
            root_pos=root_pos,
            root_lin_vel_w=np.zeros(3, dtype=np.float64),
            yaw=0.0,
            cmd_body=np.array([0.0, 0.0, 0.35], dtype=np.float64),
            yaw_rate_cmd=0.0,
            dt=0.02,
        )
        self.assertTrue(controller.state.vertical_velocity_mode)

    def test_hold_current_pose_clears_velocity_modes(self):
        controller = CrazyfliePidController()
        root_pos = np.array([0.0, 0.0, 1.2], dtype=np.float64)
        controller.reset_targets(root_pos, 0.0)
        controller.compute_actions(
            root_pos=root_pos,
            root_lin_vel_w=np.zeros(3, dtype=np.float64),
            yaw=0.0,
            cmd_body=np.array([0.6, 0.0, 0.35], dtype=np.float64),
            yaw_rate_cmd=0.0,
            dt=0.02,
        )
        controller.hold_current_pose(root_pos, 0.0)
        self.assertFalse(controller.state.planar_velocity_mode)
        self.assertFalse(controller.state.vertical_velocity_mode)
        np.testing.assert_allclose(controller.state.target_pos_w, root_pos, atol=1.0e-6)

    def test_raw_keyboard_robot_types(self):
        self.assertIn("crazyflie", RAW_KEYBOARD_ROBOT_TYPES)
        self.assertTrue(uses_raw_keyboard_command("quadcopter"))
        self.assertFalse(uses_raw_keyboard_command("spot"))


if __name__ == "__main__":
    unittest.main()
