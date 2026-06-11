import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch

from isaac_env.isaac_robots import factory
from isaac_env.isaac_robots.go2_demo import (
    GO2_JOINT_NAMES,
    Go2TrainingArtifacts,
    resolve_go2_spawn_position,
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

    def test_go2_robot_is_registered_without_spawning_isaac(self):
        self.assertIn("go2", factory.available_robot_types())
        self.assertIn("unitreego", factory.available_robot_types())
        robot = factory.create_robot("go2", "demo")

        robot.forward(1.0)
        robot.step((5.0, -2.0, 3.0))

        self.assertFalse(robot.initialized)
        self.assertTrue(robot.need_reinit)
        self.assertEqual(robot.root_prim_path, "/World/Go2_demo")
        self.assertEqual(
            [round(float(value), 3) for value in robot.command_cache],
            [1.0, -0.4, 1.0],
        )
        with self.assertRaises(ValueError):
            robot.step((0.0, 0.0))

    def test_go2_training_artifacts_parse_env_and_agent_configs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            env_config = root / "env.yaml"
            agent_config = root / "agent.yaml"
            checkpoint = root / "model.pt"
            checkpoint.write_bytes(b"placeholder")
            env_config.write_text(
                """
scene:
  robot:
    spawn:
      usd_path: local_go2.usd
    init_state:
      pos: [0.0, 0.0, 0.42]
      joint_pos:
        FL_hip_joint: 0.2
        RR_calf_joint: -1.6
    actuators:
      base_legs:
        stiffness: 30.0
        damping: 0.7
        effort_limit: 20.0
        saturation_effort: 19.0
        velocity_limit: 25.0
actions:
  joint_pos:
    scale: 0.3
commands:
  base_velocity:
    ranges:
      lin_vel_x: [-0.8, 0.9]
      lin_vel_y: [-0.2, 0.3]
      ang_vel_z: [-0.7, 0.6]
sim:
  dt: 0.01
decimation: 3
""",
                encoding="utf-8",
            )
            agent_config.write_text(
                """
policy:
  actor_hidden_dims: [64, 32, 16]
""",
                encoding="utf-8",
            )

            with patch.dict(
                "os.environ",
                {
                    "GO2_ENV_CONFIG": str(env_config),
                    "GO2_AGENT_CONFIG": str(agent_config),
                    "GO2_CHECKPOINT": str(checkpoint),
                },
                clear=False,
            ):
                artifacts = Go2TrainingArtifacts.from_env()

        self.assertEqual(artifacts.asset_usd, "local_go2.usd")
        self.assertEqual(artifacts.checkpoint_path, checkpoint)
        self.assertEqual(artifacts.joint_names, GO2_JOINT_NAMES)
        self.assertAlmostEqual(artifacts.base_height_m, 0.42)
        self.assertAlmostEqual(artifacts.action_scale, 0.3)
        self.assertAlmostEqual(artifacts.actuator_stiffness, 30.0)
        self.assertAlmostEqual(artifacts.actuator_damping, 0.7)
        self.assertAlmostEqual(artifacts.effort_limit, 19.0)
        self.assertAlmostEqual(artifacts.velocity_limit, 25.0)
        self.assertEqual(
            artifacts.command_ranges,
            ((-0.8, 0.9), (-0.2, 0.3), (-0.7, 0.6)),
        )
        self.assertAlmostEqual(artifacts.policy_period_s, 0.03)
        self.assertEqual(artifacts.actor_hidden_dims, (64, 32, 16))
        self.assertAlmostEqual(artifacts.default_joint_positions["FL_hip_joint"], 0.2)
        self.assertAlmostEqual(artifacts.default_joint_positions["RR_calf_joint"], -1.6)

    def test_go2_spawn_position_uses_base_height_for_ground_placeholders(self):
        with patch.dict("os.environ", {}, clear=True):
            spawn = resolve_go2_spawn_position((1.0, 2.0, 0.0), base_height_m=0.42)
        self.assertAlmostEqual(float(spawn[0]), 1.0)
        self.assertAlmostEqual(float(spawn[1]), 2.0)
        self.assertAlmostEqual(float(spawn[2]), 0.42)

        with patch.dict("os.environ", {"GO2_SPAWN_Z_OFFSET": "0.1"}, clear=True):
            spawn = resolve_go2_spawn_position((1.0, 2.0, 0.5), base_height_m=0.42)
        self.assertAlmostEqual(float(spawn[0]), 1.0)
        self.assertAlmostEqual(float(spawn[1]), 2.0)
        self.assertAlmostEqual(float(spawn[2]), 0.6)


if __name__ == "__main__":
    unittest.main()
