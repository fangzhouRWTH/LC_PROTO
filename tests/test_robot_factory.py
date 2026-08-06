import unittest
from pathlib import Path
import os
import tempfile
from unittest.mock import patch

from isaac_env.isaac_robots import factory
from isaac_env.isaac_robots.spot_demo import (
    resolve_spot_asset_paths,
    resolve_spot_spawn_position,
)


class RobotFactoryTest(unittest.TestCase):
    def test_noop_robot_is_available_for_scene_only_demos(self):
        self.assertIn("none", factory.available_robot_types())
        robot = factory.create_robot("none", "demo")

        robot.spawn((0.0, 0.0, 0.0))
        robot.forward(1.0)
        robot.step((0.0, 0.0, 0.0))

        self.assertTrue(robot.initialized)
        self.assertFalse(robot.need_reinit)
        self.assertEqual(robot.root_prim_path, "/World")

    def test_go2_robot_type_is_registered(self):
        available = factory.available_robot_types()
        self.assertIn("go2", available)
        self.assertIn("unitree_go2", available)
        self.assertIn("unitreego", available)

    def test_crazyflie_robot_type_is_registered(self):
        available = factory.available_robot_types()
        self.assertIn("crazyflie", available)
        self.assertIn("fake_drone", available)
        self.assertIn("quadcopter", available)
        self.assertIn("drone", available)
        self.assertIn("crazyflie_pid", available)

    def test_crazyflie_aliases_use_fake_drone_by_default(self):
        for robot_type in ("crazyflie", "drone", "quadcopter", "fake_drone"):
            with self.subTest(robot_type=robot_type):
                robot = factory.create_robot(robot_type, "demo")
                self.assertEqual(robot.__class__.__name__, "FakeDroneDemo")
                self.assertEqual(robot.root_prim_path, "/World/FakeDrone_demo")

    def test_fake_drone_accepts_velocity_commands_without_isaac_spawn(self):
        robot = factory.create_robot("fake_drone", "demo")
        robot.step([0.5, -0.1, 0.2])

        self.assertFalse(robot.initialized)
        self.assertTrue(robot.need_reinit)
        self.assertAlmostEqual(float(robot.command_cache[0]), 0.5)
        self.assertAlmostEqual(float(robot.command_cache[1]), -0.1)
        self.assertAlmostEqual(float(robot.command_cache[2]), 0.0)
        self.assertAlmostEqual(float(robot.command_cache[3]), 0.2)

        robot.step([0.5, -0.1, 0.2, 0.3])
        self.assertAlmostEqual(float(robot.command_cache[2]), 0.2)
        self.assertAlmostEqual(float(robot.command_cache[3]), 0.3)

        with self.assertRaises(ValueError):
            robot.step([0.0, 0.0])

    def test_fake_drone_forward_advances_propeller_animation(self):
        from isaac_env.isaac_robots import fake_drone_demo

        robot = factory.create_robot("fake_drone", "demo")
        robot.initialized = True
        robot.need_reinit = False
        robot._position = [0.0, 0.0, 1.0]
        robot._propellers = [("/World/FakeDrone_demo/prop", 1.0)]
        robot._propeller_source = "cf2x"
        robot.command_cache = [1.0, 0.0, 0.5, 0.2]

        pose_calls = []
        spin_calls = []

        def record_pose(*args):
            pose_calls.append(args)

        def record_spin(propellers, angle_deg, mount_paths=None):
            spin_calls.append((propellers, angle_deg, mount_paths))

        with patch.object(fake_drone_demo, "_set_xform_pose", side_effect=record_pose):
            with patch.object(
                fake_drone_demo,
                "_spin_propeller_visuals",
                side_effect=record_spin,
            ):
                robot.forward(0.1)
                robot.post_physics_forward()

        self.assertEqual(len(pose_calls), 1)
        self.assertEqual(len(spin_calls), 1)
        self.assertEqual(spin_calls[0][0], [("/World/FakeDrone_demo/prop", 1.0)])
        self.assertGreater(spin_calls[0][1], 0.0)
        self.assertAlmostEqual(float(robot._position[2]), 1.05)

    def test_fake_drone_altitude_is_unbounded_by_default(self):
        from isaac_env.isaac_robots import fake_drone_demo

        robot = factory.create_robot("fake_drone", "demo")
        robot.initialized = True
        robot.need_reinit = False
        robot._position = [0.0, 0.0, 100.0]
        robot.command_cache = [0.0, 0.0, 10.0, 0.0]

        with patch.dict(os.environ, {"FAKE_DRONE_MAX_HEIGHT": "", "CRAZYFLIE_MAX_HEIGHT": ""}, clear=False):
            with patch.object(fake_drone_demo, "_set_xform_pose"):
                robot.forward(1.0)

        self.assertAlmostEqual(float(robot._position[2]), 110.0)

    def test_fake_drone_prefers_cf2x_propeller_paths(self):
        from isaac_env.isaac_robots import fake_drone_demo

        propellers = fake_drone_demo._cf2x_propeller_path_specs(
            "/World/FakeDrone_demo/cf2x"
        )

        self.assertEqual(
            [path for path, _direction in propellers],
            [
                "/World/FakeDrone_demo/cf2x/m1_prop/ccw_prop",
                "/World/FakeDrone_demo/cf2x/m2_prop/ccw_prop",
                "/World/FakeDrone_demo/cf2x/m3_prop/ccw_prop",
                "/World/FakeDrone_demo/cf2x/m4_prop/ccw_prop",
            ],
        )

    def test_cf2x_propeller_mount_paths_are_parent_nodes(self):
        from isaac_env.isaac_robots import fake_drone_demo

        mounts = fake_drone_demo._cf2x_propeller_mount_path_specs(
            "/World/FakeDrone_demo/cf2x"
        )
        self.assertEqual(
            mounts,
            [
                "/World/FakeDrone_demo/cf2x/m1_prop",
                "/World/FakeDrone_demo/cf2x/m2_prop",
                "/World/FakeDrone_demo/cf2x/m3_prop",
                "/World/FakeDrone_demo/cf2x/m4_prop",
            ],
        )

    def test_fake_drone_follow_camera_is_mounted_under_drone(self):
        try:
            import numpy as np  # noqa: F401
        except ImportError:
            self.skipTest("numpy not available")

        from isaac_env.isaac_sensor_sim.presets import create_sensor_rig

        rig = create_sensor_rig(
            "follow_camera",
            robot_type="fake_drone",
            robot_root_prim_path="/World/FakeDrone_demo",
        )
        camera = rig.get_sensor("follow_view")

        self.assertEqual(rig.rig_id, "mounted_follow_camera_rig")
        self.assertEqual(camera.mount.parent_prim_path, "/World/FakeDrone_demo")
        self.assertEqual(
            camera.camera_prim_path,
            "/World/FakeDrone_demo/follow_view_camera",
        )
        self.assertEqual(camera.mount.translation[0], -1.0)
        self.assertLess(camera.mount.translation[2], 0.5)
        pitch_deg = 90.0 - camera.mount.rotation_rpy_deg[0]
        self.assertAlmostEqual(pitch_deg, 20.0, places=3)

    def test_crazyflie_demo_accepts_velocity_commands_without_isaac_spawn(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not available")

        from isaac_env.isaac_robots.crazyflie_demo import CrazyflieDemo

        robot = CrazyflieDemo("demo")
        robot.step(np.array([0.5, -0.1, 0.2], dtype=np.float32))

        self.assertFalse(robot.initialized)
        self.assertTrue(robot.need_reinit)
        self.assertEqual(robot.root_prim_path, "/World/Crazyflie_demo/cf2x/body")
        self.assertAlmostEqual(float(robot.command_cache[0]), 0.5)
        self.assertAlmostEqual(float(robot.command_cache[1]), -0.1)
        self.assertAlmostEqual(float(robot.command_cache[2]), 0.0)
        self.assertAlmostEqual(float(robot.command_cache[3]), 0.2)

        robot.step(np.array([0.5, -0.1, 0.2, 0.3], dtype=np.float32))
        self.assertAlmostEqual(float(robot.command_cache[2]), 0.2)
        self.assertAlmostEqual(float(robot.command_cache[3]), 0.3)

        with self.assertRaises(ValueError):
            robot.step(np.array([0.0, 0.0], dtype=np.float32))

    def test_go2_demo_accepts_velocity_commands_without_isaac_spawn(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy not available")

        from isaac_env.isaac_robots.go2_demo import Go2Demo

        robot = Go2Demo("demo")
        robot.step(np.array([0.5, -0.1, 0.2], dtype=np.float32))

        self.assertFalse(robot.initialized)
        self.assertTrue(robot.need_reinit)
        self.assertEqual(robot.root_prim_path, "/World/Go2_demo")
        self.assertEqual(
            robot.sensor_mount_prim_path,
            "/World/Go2_demo/base",
        )
        self.assertAlmostEqual(float(robot.command_cache[0]), 0.5)
        self.assertAlmostEqual(float(robot.command_cache[1]), -0.1)
        self.assertAlmostEqual(float(robot.command_cache[2]), 0.2)

        with self.assertRaises(ValueError):
            robot.step(np.array([0.0, 0.0], dtype=np.float32))

    def test_go2_initialize_skips_when_spawn_failed(self):
        try:
            import numpy as np  # noqa: F401
        except ImportError:
            self.skipTest("numpy not available")

        from isaac_env.isaac_robots.go2_demo import Go2Demo

        robot = Go2Demo("demo")
        robot._spawn_failed = True
        robot._spawn_error = "missing go2.usd"
        robot.go2 = None
        robot.need_reinit = True

        robot.initialize()

        self.assertFalse(robot.need_reinit)
        self.assertFalse(robot.initialized)
        self.assertIsNone(robot.go2)

    def test_spot_asset_paths_resolve_from_local_isaac_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            usd = root / "Isaac" / "Robots" / "BostonDynamics" / "spot"
            policy = root / "Isaac" / "Samples" / "Policies" / "Spot_Policies"
            usd.mkdir(parents=True)
            policy.mkdir(parents=True)
            usd_file = usd / "spot.usd"
            policy_file = policy / "spot_policy.pt"
            env_file = policy / "spot_env.yaml"
            usd_file.write_text("", encoding="utf-8")
            policy_file.write_text("", encoding="utf-8")
            env_file.write_text("", encoding="utf-8")

            with patch.dict(
                "os.environ",
                {"ISAAC_ASSET_ROOT": str(root), "LOCAL_ISAAC_ASSET_ROOT": ""},
                clear=False,
            ):
                resolved_usd, resolved_policy, resolved_env = resolve_spot_asset_paths()

            self.assertEqual(resolved_usd, usd_file.resolve())
            self.assertEqual(resolved_policy, policy_file.resolve())
            self.assertEqual(resolved_env, env_file.resolve())

    def test_spot_asset_paths_report_missing_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(
                "os.environ",
                {"ISAAC_ASSET_ROOT": temp_dir, "LOCAL_ISAAC_ASSET_ROOT": ""},
                clear=False,
            ):
                with self.assertRaises(FileNotFoundError):
                    resolve_spot_asset_paths()

    def test_spot_spawn_position_uses_base_height_for_ground_placeholders(self):
        spawn = resolve_spot_spawn_position((1.0, 2.0, 0.0))
        self.assertAlmostEqual(float(spawn[0]), 1.0)
        self.assertAlmostEqual(float(spawn[1]), 2.0)
        self.assertAlmostEqual(float(spawn[2]), 0.8)


if __name__ == "__main__":
    unittest.main()
