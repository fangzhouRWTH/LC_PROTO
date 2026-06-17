import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from isaac_env.isaac_robots.crazyflie_config import (
    DEFAULT_QUADCOPTER_USD_REMOTE_URL,
    QuadcopterUsdNotFoundError,
    resolve_local_quadcopter_usd_path,
    resolve_quadcopter_usd_uri,
)


class CrazyflieConfigTest(unittest.TestCase):
    def test_resolve_remote_when_local_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            missing_cf2x = Path(temp_dir) / "missing_cf2x.usd"
            with patch.dict(
                os.environ,
                {
                    "CRAZYFLIE_USD_PATH": "",
                    "QUADCOPTER_USD_PATH": "",
                    "CF2X_USD_PATH": "",
                    "ISAAC_ASSET_ROOT": "",
                    "LOCAL_ISAAC_ASSET_ROOT": "",
                    "CRAZYFLIE_USD_CACHE_DIR": temp_dir,
                    "CRAZYFLIE_ALLOW_REMOTE_USD": "true",
                    "CRAZYFLIE_PREFETCH_USD": "false",
                },
                clear=False,
            ), patch(
                "isaac_env.isaac_robots.crazyflie_config.default_cf2x_usd_path",
                return_value=missing_cf2x,
            ):
                uri = resolve_quadcopter_usd_uri()

        self.assertEqual(uri, DEFAULT_QUADCOPTER_USD_REMOTE_URL)

    def test_resolve_local_file_when_present(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            usd = Path(temp_dir) / "quadcopter.usd"
            usd.write_text("", encoding="utf-8")
            with patch.dict(
                os.environ,
                {"CRAZYFLIE_USD_PATH": str(usd), "QUADCOPTER_USD_PATH": ""},
                clear=False,
            ):
                uri = resolve_quadcopter_usd_uri()

            self.assertTrue(uri.startswith("file://"))
            self.assertTrue(uri.endswith("quadcopter.usd"))

    def test_remote_override_env_is_used_directly(self):
        remote = "https://example.test/custom/quadcopter.usd"
        with patch.dict(
            os.environ,
            {"CRAZYFLIE_USD_PATH": remote},
            clear=False,
        ):
            uri = resolve_quadcopter_usd_uri()

        self.assertEqual(uri, remote)

    def test_local_resolution_raises_when_remote_disabled(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            missing_cf2x = Path(temp_dir) / "missing_cf2x.usd"
            with patch.dict(
                os.environ,
                {
                    "CRAZYFLIE_USD_PATH": "",
                    "QUADCOPTER_USD_PATH": "",
                    "CF2X_USD_PATH": str(missing_cf2x),
                    "ISAAC_ASSET_ROOT": "",
                    "LOCAL_ISAAC_ASSET_ROOT": "",
                    "CRAZYFLIE_USD_CACHE_DIR": temp_dir,
                    "CRAZYFLIE_ALLOW_REMOTE_USD": "false",
                },
                clear=False,
            ), patch(
                "isaac_env.isaac_robots.crazyflie_config.default_cf2x_usd_path",
                return_value=missing_cf2x,
            ):
                with self.assertRaises(QuadcopterUsdNotFoundError):
                    resolve_local_quadcopter_usd_path()

    def test_articulation_root_defaults_to_cf2x_body(self):
        from isaac_env.isaac_robots.crazyflie_config import (
            quadcopter_articulation_root_path,
        )

        self.assertEqual(
            quadcopter_articulation_root_path("/World/Crazyflie_demo"),
            "/World/Crazyflie_demo/cf2x/body",
        )

    def test_resolve_cf2x_local_file_by_default(self):
        from isaac_env.isaac_robots.crazyflie_config import default_cf2x_usd_path

        cf2x = default_cf2x_usd_path()
        if not cf2x.is_file():
            self.skipTest(f"cf2x asset not present: {cf2x}")
        with patch.dict(
            os.environ,
            {
                "CRAZYFLIE_USD_PATH": "",
                "QUADCOPTER_USD_PATH": "",
                "CF2X_USD_PATH": "",
                "CRAZYFLIE_ALLOW_REMOTE_USD": "false",
            },
            clear=False,
        ):
            uri = resolve_quadcopter_usd_uri()
        self.assertTrue(uri.startswith("file://"))
        self.assertTrue(uri.endswith("cf2x.usd"))

    def test_default_robot_mass_for_legacy_quadcopter_layout(self):
        from isaac_env.isaac_robots.crazyflie_config import (
            LEGACY_QUADCOPTER_ROBOT_MASS,
            default_robot_mass_for_asset,
        )

        with patch.dict(
            os.environ,
            {
                "CRAZYFLIE_BODY_SUBPATH": "chassis",
                "CRAZYFLIE_REFERENCE_SUBPATH": "quadcopter",
            },
            clear=False,
        ):
            self.assertAlmostEqual(
                default_robot_mass_for_asset(),
                LEGACY_QUADCOPTER_ROBOT_MASS,
            )

    def test_thrust_scale_env_override(self):
        from isaac_env.isaac_robots.crazyflie_config import load_flight_config

        with patch.dict(os.environ, {"CRAZYFLIE_THRUST_SCALE": "2.5"}, clear=False):
            cfg = load_flight_config()
        self.assertAlmostEqual(cfg.thrust_scale, 2.5)

    def test_fake_drone_default_motion_speeds_are_fast_demo_values(self):
        from isaac_env.isaac_robots.crazyflie_config import load_flight_config

        with patch.dict(
            os.environ,
            {
                "CRAZYFLIE_FORWARD_SPEED": "",
                "CRAZYFLIE_STRAFE_SPEED": "",
                "CRAZYFLIE_VERTICAL_SPEED": "",
                "CRAZYFLIE_YAW_RATE": "",
            },
            clear=False,
        ):
            cfg = load_flight_config()

        self.assertAlmostEqual(cfg.forward_speed, 6.0)
        self.assertAlmostEqual(cfg.strafe_speed, 4.5)
        self.assertAlmostEqual(cfg.vertical_speed, 3.5)
        self.assertAlmostEqual(cfg.yaw_rate, 6.0)


if __name__ == "__main__":
    unittest.main()
