import unittest

from isaac_env.isaac_robots.crazyflie_config import uses_raw_keyboard_command


class DroneKeyboardTest(unittest.TestCase):
    def test_drone_types_use_extended_keyboard(self):
        self.assertTrue(uses_raw_keyboard_command("crazyflie"))
        self.assertTrue(uses_raw_keyboard_command("fake_drone"))
        self.assertFalse(uses_raw_keyboard_command("spot"))

    def test_z_key_sets_vertical_up(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not available")

        from isaac_env.controller import compute_drone_keyboard_command

        command = compute_drone_keyboard_command(
            set(),
            {"Z"},
            vz_speed=0.35,
        )
        self.assertAlmostEqual(float(command[2]), 0.35)
        self.assertAlmostEqual(float(command[3]), 0.0)

    def test_x_key_sets_vertical_down(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not available")

        from isaac_env.controller import compute_drone_keyboard_command

        command = compute_drone_keyboard_command(
            set(),
            {"X"},
            vz_speed=0.35,
        )
        self.assertAlmostEqual(float(command[2]), -0.35)

    def test_q_e_keys_set_yaw_rate(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not available")

        from isaac_env.controller import compute_drone_keyboard_command

        left = compute_drone_keyboard_command(set(), {"Q"}, yaw_speed=0.6)
        right = compute_drone_keyboard_command(set(), {"E"}, yaw_speed=0.6)
        self.assertAlmostEqual(float(left[3]), 0.6)
        self.assertAlmostEqual(float(right[3]), -0.6)

    def test_wasd_sets_planar_velocity(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not available")

        from isaac_env.controller import compute_drone_keyboard_command

        forward = compute_drone_keyboard_command(
            set(),
            {"W"},
            vx_speed=0.6,
        )
        strafe = compute_drone_keyboard_command(
            set(),
            {"A"},
            vy_speed=0.45,
        )
        self.assertAlmostEqual(float(forward[0]), 0.6)
        self.assertAlmostEqual(float(strafe[1]), 0.45)

    def test_prefixed_key_names_are_accepted(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not available")

        from isaac_env.controller import compute_drone_keyboard_command

        command = compute_drone_keyboard_command(
            set(),
            {"KeyboardInput.W", "KEY_Z", "ARROW_LEFT"},
            vx_speed=0.6,
            vz_speed=0.35,
            yaw_speed=0.6,
        )
        self.assertAlmostEqual(float(command[0]), 0.6)
        self.assertAlmostEqual(float(command[2]), 0.35)
        self.assertAlmostEqual(float(command[3]), 0.6)

    def test_legacy_arrow_keys_drive_forward_and_yaw(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not available")

        from isaac_env.controller import compute_drone_keyboard_command

        forward = compute_drone_keyboard_command(set(), {"UP"}, vx_speed=0.6)
        yaw_right = compute_drone_keyboard_command(set(), {"RIGHT"}, yaw_speed=0.6)
        self.assertAlmostEqual(float(forward[0]), 0.6)
        self.assertAlmostEqual(float(yaw_right[3]), -0.6)

    def test_z_x_keys_set_vertical_velocity(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not available")

        from isaac_env.controller import compute_drone_keyboard_command

        up = compute_drone_keyboard_command(set(), {"Z"}, vz_speed=3.5)
        down = compute_drone_keyboard_command(set(), {"X"}, vz_speed=3.5)
        self.assertAlmostEqual(float(up[2]), 3.5)
        self.assertAlmostEqual(float(down[2]), -3.5)

    def test_legacy_three_vector_still_maps_for_demo(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not available")

        from isaac_env.isaac_robots.crazyflie_demo import CrazyflieDemo

        robot = CrazyflieDemo("legacy")
        robot.step(np.array([0.4, 0.0, 0.25], dtype=np.float32))
        self.assertAlmostEqual(float(robot.command_cache[0]), 0.4)
        self.assertAlmostEqual(float(robot.command_cache[1]), 0.0)
        self.assertAlmostEqual(float(robot.command_cache[2]), 0.0)
        self.assertAlmostEqual(float(robot.command_cache[3]), 0.25)


if __name__ == "__main__":
    unittest.main()
