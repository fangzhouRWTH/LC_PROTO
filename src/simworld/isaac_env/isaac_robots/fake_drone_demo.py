"""Kinematic fake drone adapter using the cf2x visual asset.

This intentionally avoids the Crazyflie PID / PhysX wrench path.  The adapter
moves the model root transform directly from keyboard velocity commands.
"""

from __future__ import annotations

import math
import os

try:
    import numpy as np
except Exception:  # pragma: no cover - non-Isaac unit-test environment
    np = None

from .crazyflie_config import (
    QuadcopterUsdNotFoundError,
    load_flight_config,
    quadcopter_reference_subpath,
    resolve_quadcopter_usd_uri,
    resolve_spawn_position,
)


_PROPELLER_NAME_TOKENS = ("propeller", "prop", "rotor", "blade")
_DEFAULT_RENDER_DT_S = 1.0 / 50.0


def _propeller_spin_rate_rad_s() -> float:
    raw = os.environ.get("CRAZYFLIE_PROPELLER_SPIN_RATE_RAD_S", "12.0")
    try:
        return float(raw)
    except ValueError:
        return 12.0


def _fake_drone_max_height() -> float | None:
    """Return an upper flight bound, or None for unbounded fake-drone altitude."""
    raw = os.environ.get(
        "FAKE_DRONE_MAX_HEIGHT",
        os.environ.get("CRAZYFLIE_MAX_HEIGHT", ""),
    )
    if raw is None or str(raw).strip() == "":
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    if value <= 0.0:
        return None
    return value


def _fake_drone_min_height(config) -> float | None:
    raw = os.environ.get("FAKE_DRONE_MIN_HEIGHT", os.environ.get("CRAZYFLIE_MIN_HEIGHT", ""))
    if raw is None or str(raw).strip() == "":
        return float(config.min_height)
    try:
        value = float(raw)
    except ValueError:
        return float(config.min_height)
    if value <= 0.0:
        return None
    return value


_CF2X_PROPELLER_REL_PATHS = (
    ("m1_prop", "m1_prop/ccw_prop", 1.0),
    ("m2_prop", "m2_prop/ccw_prop", -1.0),
    ("m3_prop", "m3_prop/ccw_prop", 1.0),
    ("m4_prop", "m4_prop/ccw_prop", -1.0),
)
_FALLBACK_PROPELLER_LAYOUT = (
    ("front_left", 0.046, 0.046, 0.035, 1.0),
    ("front_right", 0.046, -0.046, 0.035, -1.0),
    ("rear_left", -0.046, 0.046, 0.035, -1.0),
    ("rear_right", -0.046, -0.046, 0.035, 1.0),
)


def _wrap_to_pi(angle: float) -> float:
    return float((angle + math.pi) % (2.0 * math.pi) - math.pi)


def _body_xy_to_world(forward: float, strafe: float, yaw: float) -> tuple[float, float]:
    cos_yaw = math.cos(yaw)
    sin_yaw = math.sin(yaw)
    return (
        forward * cos_yaw - strafe * sin_yaw,
        forward * sin_yaw + strafe * cos_yaw,
    )


def _coerce_drone_command(command) -> list[float]:
    values = [float(value) for value in command]
    if len(values) == 3:
        return [values[0], values[1], 0.0, values[2]]
    if len(values) == 4:
        return values.copy()
    raise ValueError(
        f"Fake drone command must have 3 or 4 values, got {len(values)}"
    )


def _find_or_add_translate_op(xform):
    from pxr import UsdGeom

    for op in xform.GetOrderedXformOps():
        if op.GetOpType() == UsdGeom.XformOp.TypeTranslate:
            return op
    return xform.AddTranslateOp()


def _find_rotate_z_op(xform):
    from pxr import UsdGeom

    for op in xform.GetOrderedXformOps():
        if op.GetOpType() == UsdGeom.XformOp.TypeRotateZ:
            return op
    return None


def _find_or_add_rotate_z_op(xform):
    rotate_z_op = _find_rotate_z_op(xform)
    if rotate_z_op is not None:
        return rotate_z_op
    return xform.AddRotateZOp()


def _clear_rotate_z_time_samples(xform) -> None:
    rotate_z_op = _find_rotate_z_op(xform)
    if rotate_z_op is None:
        return
    attr = rotate_z_op.GetAttr()
    if attr.IsValid() and attr.ValueMightBeTimeSampled():
        attr.ClearTimeSamples()


def _set_prim_rotate_z_deg(prim_path: str, angle_deg: float, *, clear_time_samples: bool = False) -> None:
    from isaacsim.core.utils.stage import get_current_stage
    from pxr import UsdGeom

    stage = get_current_stage()
    prim = stage.GetPrimAtPath(prim_path)
    if not prim.IsValid() or not prim.IsA(UsdGeom.Xformable):
        return

    xform = UsdGeom.Xformable(prim)
    if clear_time_samples:
        _clear_rotate_z_time_samples(xform)

    rotate_z_op = _find_or_add_rotate_z_op(xform)
    rotate_z_op.Set(float(angle_deg))


def _freeze_propeller_mount(mount_prim_path: str) -> None:
    """Keep mx_prop as a static mount; animation belongs on the visual child."""
    _set_prim_rotate_z_deg(mount_prim_path, 0.0, clear_time_samples=True)


def _prepare_cf2x_propeller_hierarchy(root_prim_path: str) -> bool:
    root_path = root_prim_path.rstrip("/")
    for mount_rel, visual_rel, _direction in _CF2X_PROPELLER_REL_PATHS:
        mount_path = f"{root_path}/{mount_rel}"
        visual_path = f"{root_path}/{visual_rel}"
        _freeze_propeller_mount(mount_path)
        _set_prim_rotate_z_deg(visual_path, 0.0, clear_time_samples=True)
    return True


def _find_or_add_scale_op(xform):
    from pxr import UsdGeom

    for op in xform.GetOrderedXformOps():
        if op.GetOpType() == UsdGeom.XformOp.TypeScale:
            return op
    return xform.AddScaleOp()


def _set_xform_pose(prim_path: str, position, yaw: float) -> None:
    from isaacsim.core.utils.stage import get_current_stage
    from pxr import Gf, UsdGeom

    stage = get_current_stage()
    prim = stage.GetPrimAtPath(prim_path)
    if not prim.IsValid():
        raise RuntimeError(f"Invalid fake drone prim path: {prim_path}")

    xform = UsdGeom.Xformable(prim)
    translate_op = _find_or_add_translate_op(xform)
    rotate_z_op = _find_or_add_rotate_z_op(xform)
    translate_op.Set(
        Gf.Vec3d(
            float(position[0]),
            float(position[1]),
            float(position[2]),
        )
    )
    rotate_z_op.Set(math.degrees(float(yaw)))


def _propeller_direction_for_index(index: int) -> float:
    return 1.0 if index % 2 == 0 else -1.0


def _cf2x_propeller_path_specs(root_prim_path: str) -> list[tuple[str, float]]:
    """Spin targets are the visual ccw_prop prims, not the mx_prop mounts."""
    root_path = root_prim_path.rstrip("/")
    return [
        (f"{root_path}/{visual_rel_path}", float(direction))
        for _mount_rel_path, visual_rel_path, direction in _CF2X_PROPELLER_REL_PATHS
    ]


def _cf2x_propeller_mount_path_specs(root_prim_path: str) -> list[str]:
    root_path = root_prim_path.rstrip("/")
    return [
        f"{root_path}/{mount_rel_path}"
        for mount_rel_path, _visual_rel_path, _direction in _CF2X_PROPELLER_REL_PATHS
    ]


def _cf2x_propeller_visual_path_specs(root_prim_path: str) -> list[str]:
    root_path = root_prim_path.rstrip("/")
    return [
        f"{root_path}/{visual_rel_path}"
        for _spin_rel_path, visual_rel_path, _direction in _CF2X_PROPELLER_REL_PATHS
    ]


def _discover_cf2x_propeller_paths(root_prim_path: str) -> list[tuple[str, float]]:
    from isaacsim.core.utils.stage import get_current_stage
    from pxr import UsdGeom

    stage = get_current_stage()
    propellers: list[tuple[str, float]] = []
    mount_paths = _cf2x_propeller_mount_path_specs(root_prim_path)
    visual_paths = _cf2x_propeller_visual_path_specs(root_prim_path)
    for index, (visual_path, direction) in enumerate(_cf2x_propeller_path_specs(root_prim_path)):
        mount_prim = stage.GetPrimAtPath(mount_paths[index])
        visual_prim = stage.GetPrimAtPath(visual_paths[index])
        if (
            not mount_prim.IsValid()
            or not visual_prim.IsValid()
            or not visual_prim.IsA(UsdGeom.Xformable)
        ):
            return []
        propellers.append((visual_path, float(direction)))

    _prepare_cf2x_propeller_hierarchy(root_prim_path)
    return propellers


def _prop_name_matches_propeller(name: str) -> bool:
    lowered = name.lower()
    return any(token in lowered for token in _PROPELLER_NAME_TOKENS)


def _discover_existing_propeller_paths(root_prim_path: str) -> list[tuple[str, float]]:
    from isaacsim.core.utils.stage import get_current_stage
    from pxr import Usd, UsdGeom

    stage = get_current_stage()
    root_prim = stage.GetPrimAtPath(root_prim_path.rstrip("/"))
    if not root_prim.IsValid():
        return []

    candidates: list = []
    for prim in Usd.PrimRange(root_prim):
        if not prim.IsValid() or not prim.IsA(UsdGeom.Xformable):
            continue
        if not _prop_name_matches_propeller(prim.GetName()):
            continue
        candidates.append(prim)

    propellers: list[tuple[str, float]] = []
    for prim in candidates:
        has_prop_child = any(
            _prop_name_matches_propeller(child.GetName()) for child in prim.GetChildren()
        )
        if has_prop_child:
            continue
        propellers.append(
            (
                str(prim.GetPath()),
                _propeller_direction_for_index(len(propellers)),
            )
        )

    return propellers


def _make_fallback_propeller_visuals(root_prim_path: str) -> list[tuple[str, float]]:
    from isaacsim.core.utils.stage import get_current_stage
    from pxr import Gf, UsdGeom

    stage = get_current_stage()
    container_path = f"{root_prim_path.rstrip('/')}/visual_propellers"
    UsdGeom.Xform.Define(stage, container_path)

    propellers: list[tuple[str, float]] = []
    for name, x, y, z, direction in _FALLBACK_PROPELLER_LAYOUT:
        base_path = f"{container_path}/{name}"
        spin_path = f"{base_path}/spin"
        blade_path = f"{spin_path}/blade"

        base = UsdGeom.Xform.Define(stage, base_path)
        base_translate = _find_or_add_translate_op(base)
        base_translate.Set(Gf.Vec3d(float(x), float(y), float(z)))

        spin = UsdGeom.Xform.Define(stage, spin_path)
        _find_or_add_rotate_z_op(spin).Set(0.0)

        blade = UsdGeom.Cube.Define(stage, blade_path)
        blade.CreateSizeAttr(1.0)
        _find_or_add_scale_op(UsdGeom.Xformable(blade.GetPrim())).Set(
            Gf.Vec3f(0.072, 0.006, 0.0015)
        )
        propellers.append((spin_path, float(direction)))

    return propellers


def _spin_propeller_visuals(
    propellers: list[tuple[str, float]],
    angle_deg: float,
    *,
    mount_paths: list[str] | None = None,
) -> None:
    if mount_paths:
        for mount_path in mount_paths:
            _freeze_propeller_mount(mount_path)

    for prim_path, direction in propellers:
        _set_prim_rotate_z_deg(
            prim_path,
            float(angle_deg) * float(direction),
            clear_time_samples=False,
        )


def _disable_physics_under_prim(root_prim_path: str) -> None:
    from isaacsim.core.utils.stage import get_current_stage
    from pxr import Usd, UsdPhysics

    stage = get_current_stage()
    root_prim = stage.GetPrimAtPath(root_prim_path.rstrip("/"))
    if not root_prim.IsValid():
        return

    for prim in Usd.PrimRange(root_prim):
        if not prim.IsValid():
            continue
        if prim.HasAPI(UsdPhysics.ArticulationRootAPI):
            prim.RemoveAPI(UsdPhysics.ArticulationRootAPI)
        if prim.HasAPI(UsdPhysics.RigidBodyAPI):
            rigid_body = UsdPhysics.RigidBodyAPI(prim)
            enabled_attr = rigid_body.GetRigidBodyEnabledAttr()
            if enabled_attr.IsValid():
                enabled_attr.Set(False)
            else:
                rigid_body.CreateRigidBodyEnabledAttr(False)
        if prim.HasAPI(UsdPhysics.CollisionAPI):
            collision = UsdPhysics.CollisionAPI(prim)
            enabled_attr = collision.GetCollisionEnabledAttr()
            if enabled_attr.IsValid():
                enabled_attr.Set(False)
            else:
                collision.CreateCollisionEnabledAttr(False)


def _mount_fake_drone_reference(root_prim_path: str, usd_path: str) -> str:
    from isaacsim.core.utils.stage import add_reference_to_stage, get_current_stage
    from pxr import UsdGeom

    stage = get_current_stage()
    root_path = root_prim_path.rstrip("/")
    root_prim = stage.GetPrimAtPath(root_path)
    if not root_prim.IsValid():
        root_prim = UsdGeom.Xform.Define(stage, root_path).GetPrim()

    model_path = f"{root_path}/{quadcopter_reference_subpath()}"
    add_reference_to_stage(usd_path, model_path)
    _disable_physics_under_prim(model_path)
    return model_path


class FakeDroneDemo:
    """Simple kinematic drone that directly moves the cf2x visual model."""

    def __init__(self, name: str):
        self.name = name
        self.drone_prim_path = "/World/FakeDrone_" + name
        self.root_prim_path = self.drone_prim_path
        self.model_prim_path = f"{self.drone_prim_path}/{quadcopter_reference_subpath()}"
        self.initialized = False
        self.need_reinit = True
        self.config = load_flight_config()
        self.command_cache = (
            np.zeros(4, dtype=np.float32)
            if np is not None
            else [0.0, 0.0, 0.0, 0.0]
        )
        self._position = (
            np.zeros(3, dtype=np.float32)
            if np is not None
            else [0.0, 0.0, self.config.hover_height]
        )
        self._yaw = 0.0
        self._spawn_failed = False
        self._spawn_error: str | None = None
        self._init_skip_logged = False
        self._propellers: list[tuple[str, float]] = []
        self._propeller_mount_paths: list[str] = []
        self._propeller_source = ""
        self._propeller_angle_deg = 0.0
        self._propeller_warning_logged = False
        self._propeller_logged_source = ""

    def spawn(self, position):
        if np is None:
            raise RuntimeError("Fake drone spawn requires numpy in the Isaac runtime.")

        self.config = load_flight_config()
        self._position = resolve_spawn_position(
            position,
            base_height_m=float(self.config.hover_height),
        )
        self._yaw = 0.0
        self.command_cache = np.zeros(4, dtype=np.float32)
        self.initialized = False
        self.need_reinit = True
        self._spawn_failed = False
        self._spawn_error = None
        self._init_skip_logged = False
        self._propellers = []
        self._propeller_mount_paths = []
        self._propeller_source = ""
        self._propeller_logged_source = ""

        try:
            usd_path = resolve_quadcopter_usd_uri()
        except QuadcopterUsdNotFoundError as exc:
            self._spawn_failed = True
            self._spawn_error = str(exc)
            self.need_reinit = False
            print(f"[ERROR] {exc}")
            return

        try:
            self.model_prim_path = _mount_fake_drone_reference(
                self.drone_prim_path,
                usd_path,
            )
            _set_xform_pose(self.drone_prim_path, self._position, self._yaw)
            self._ensure_propeller_animation()
        except Exception as exc:
            self._spawn_failed = True
            self._spawn_error = f"{type(exc).__name__}: {exc}"
            self.need_reinit = False
            print(f"[ERROR] Fake drone USD mount failed: {self._spawn_error}")
            return

        print(
            "[INFO] Fake drone mounted: "
            f"root={self.drone_prim_path} model={self.model_prim_path} "
            f"position={self._position.tolist()}"
        )

    def initialize(self):
        if self._spawn_failed:
            self.need_reinit = False
            if not self._init_skip_logged:
                print(
                    "[ERROR] Fake drone initialize skipped: "
                    f"{self._spawn_error or 'spawn failed during asset resolution'}"
                )
                self._init_skip_logged = True
            return

        try:
            _set_xform_pose(self.drone_prim_path, self._position, self._yaw)
            self._ensure_propeller_animation()
        except Exception as exc:
            self.initialized = False
            self.need_reinit = True
            if not self._init_skip_logged:
                print(f"[WARN] Fake drone prim not ready; retrying: {exc}")
                self._init_skip_logged = True
            return

        self.initialized = True
        self.need_reinit = False
        self._init_skip_logged = False
        print("[INFO] Fake drone initialized (kinematic transform control).")

    def mark_reinit_required(self):
        self.initialized = False
        self.need_reinit = True

    def reset(self):
        self.command_cache = (
            np.zeros(4, dtype=np.float32)
            if np is not None
            else [0.0, 0.0, 0.0, 0.0]
        )
        self._propeller_angle_deg = 0.0

    def hold_current_pose(self):
        self.reset()

    def _set_propeller_targets(
        self,
        propellers: list[tuple[str, float]],
        source: str,
        *,
        mount_paths: list[str] | None = None,
    ) -> None:
        self._propellers = propellers
        self._propeller_mount_paths = list(mount_paths or [])
        self._propeller_source = source
        if self._propeller_logged_source != source:
            joined_paths = ", ".join(path for path, _direction in propellers)
            mount_note = ""
            if self._propeller_mount_paths:
                mount_note = (
                    " mounts="
                    + ", ".join(self._propeller_mount_paths)
                )
            print(
                "[INFO] Fake drone propeller animation targets "
                f"({source}): {joined_paths}{mount_note}"
            )
            self._propeller_logged_source = source

    def _try_use_cf2x_propeller_targets(self) -> bool:
        propellers = _discover_cf2x_propeller_paths(self.model_prim_path)
        if not propellers:
            return False
        self._set_propeller_targets(
            propellers,
            "cf2x",
            mount_paths=_cf2x_propeller_mount_path_specs(self.model_prim_path),
        )
        return True

    def _ensure_propeller_animation(self) -> None:
        if self._propellers and self._propeller_source == "cf2x":
            return

        try:
            if self._try_use_cf2x_propeller_targets():
                _spin_propeller_visuals(
                    self._propellers,
                    self._propeller_angle_deg,
                    mount_paths=self._propeller_mount_paths,
                )
                return
            if not self._propellers:
                propellers = _discover_existing_propeller_paths(self.model_prim_path)
                if propellers:
                    self._set_propeller_targets(propellers, "scan")
            if not self._propellers:
                propellers = _make_fallback_propeller_visuals(self.drone_prim_path)
                self._set_propeller_targets(propellers, "fallback")
            _spin_propeller_visuals(
                self._propellers,
                self._propeller_angle_deg,
                mount_paths=self._propeller_mount_paths or None,
            )
        except Exception as exc:
            if not self._propeller_warning_logged:
                print(f"[WARN] Fake drone propeller animation unavailable: {exc}")
                self._propeller_warning_logged = True
            self._propellers = []
            self._propeller_mount_paths = []
            self._propeller_source = ""

    def _advance_propellers(self, dt: float) -> None:
        spin_rate = _propeller_spin_rate_rad_s()
        self._propeller_angle_deg = (
            self._propeller_angle_deg + math.degrees(spin_rate * max(float(dt), 0.0))
        ) % 360.0
        if self._propeller_source != "cf2x":
            self._ensure_propeller_animation()
        if self._propellers:
            try:
                _spin_propeller_visuals(
                    self._propellers,
                    self._propeller_angle_deg,
                    mount_paths=self._propeller_mount_paths or None,
                )
            except Exception as exc:
                if not self._propeller_warning_logged:
                    print(f"[WARN] Fake drone propeller animation stopped: {exc}")
                    self._propeller_warning_logged = True
                self._propellers = []
                self._propeller_mount_paths = []
                self._propeller_source = ""

    def forward(self, stepsize):
        if not self.initialized:
            return

        dt = max(float(stepsize), 0.0)
        forward, strafe, vertical, yaw_rate = [
            float(value) for value in self.command_cache
        ]

        self._yaw = _wrap_to_pi(self._yaw + yaw_rate * dt)
        vx_w, vy_w = _body_xy_to_world(forward, strafe, self._yaw)
        self._position[0] += vx_w * dt
        self._position[1] += vy_w * dt
        next_z = float(self._position[2]) + vertical * dt
        min_height = _fake_drone_min_height(self.config)
        if min_height is not None:
            next_z = max(next_z, float(min_height))
        max_height = _fake_drone_max_height()
        if max_height is not None:
            next_z = min(next_z, float(max_height))
        self._position[2] = next_z

        _set_xform_pose(self.drone_prim_path, self._position, self._yaw)

    def post_physics_forward(self):
        if not self.initialized:
            return
        render_dt = float(
            os.environ.get("FAKE_DRONE_RENDER_DT", str(_DEFAULT_RENDER_DT_S)) or _DEFAULT_RENDER_DT_S
        )
        self._advance_propellers(render_dt)

    def step(self, command):
        values = _coerce_drone_command(command)
        if np is None:
            self.command_cache = values
        else:
            self.command_cache = np.asarray(values, dtype=np.float32)
