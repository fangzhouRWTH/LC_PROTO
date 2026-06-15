import unittest
from pathlib import Path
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
