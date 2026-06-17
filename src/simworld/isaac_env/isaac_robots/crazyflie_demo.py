"""SimWorld Crazyflie / quadcopter robot wrapper."""

from __future__ import annotations

try:
    import numpy as np
except Exception:  # pragma: no cover - non-Isaac unit-test environment
    np = None

from .crazyflie_config import (
    LEGACY_QUADCOPTER_BODY_SUBPATH,
    QuadcopterUsdNotFoundError,
    load_flight_config,
    quadcopter_articulation_root_path,
    quadcopter_body_subpath,
    quadcopter_reference_prim_path,
    resolve_quadcopter_articulation_root_path,
    resolve_quadcopter_usd_uri,
    resolve_spawn_position,
)


def _is_prim_not_ready(exc: BaseException) -> bool:
    try:
        from .crazyflie_controller import is_transient_physics_error

        return is_transient_physics_error(exc)
    except Exception:
        return "needs to created before wrapping it as view" in str(exc)


def _repair_quadcopter_physics_hierarchy(ref_path: str, *, target_mass: float) -> None:
    """Keep a single dynamic body with a known mass so thrust matches PhysX."""
    from isaacsim.core.utils.stage import get_current_stage
    from pxr import Usd, UsdPhysics

    stage = get_current_stage()
    ref_prim = stage.GetPrimAtPath(ref_path.rstrip("/"))
    if not ref_prim.IsValid():
        return

    def find_control_body_prim():
        ref_root = ref_path.rstrip("/")
        candidate_paths = (
            f"{ref_root}/{quadcopter_body_subpath()}",
            f"{ref_root}/{LEGACY_QUADCOPTER_BODY_SUBPATH}",
            ref_root,
        )
        seen: set[str] = set()
        for candidate_path in candidate_paths:
            if candidate_path in seen:
                continue
            seen.add(candidate_path)
            prim = stage.GetPrimAtPath(candidate_path)
            if prim.IsValid() and prim.HasAPI(UsdPhysics.RigidBodyAPI):
                return prim

        for prim in Usd.PrimRange(ref_prim):
            if prim.IsValid() and prim.HasAPI(UsdPhysics.RigidBodyAPI):
                return prim

        for candidate_path in candidate_paths:
            prim = stage.GetPrimAtPath(candidate_path)
            if prim.IsValid():
                return prim
        return None

    body_prim = find_control_body_prim()

    if ref_prim.HasAPI(UsdPhysics.RigidBodyAPI):
        rigid_body = UsdPhysics.RigidBodyAPI(ref_prim)
        enabled_attr = rigid_body.GetRigidBodyEnabledAttr()
        if enabled_attr.IsValid():
            enabled_attr.Set(False)
        else:
            rigid_body.CreateRigidBodyEnabledAttr(False)

    body_path_str = str(body_prim.GetPath()) if body_prim is not None and body_prim.IsValid() else None
    ref_path_str = str(ref_prim.GetPath())

    if (
        body_prim is not None
        and body_path_str is not None
        and body_path_str != ref_path_str
        and ref_prim.HasAPI(UsdPhysics.ArticulationRootAPI)
    ):
        if body_prim.IsValid() and not body_prim.HasAPI(UsdPhysics.ArticulationRootAPI):
            UsdPhysics.ArticulationRootAPI.Apply(body_prim)
        ref_prim.RemoveAPI(UsdPhysics.ArticulationRootAPI)

    if body_prim is not None and body_prim.IsValid():
        if not body_prim.HasAPI(UsdPhysics.RigidBodyAPI):
            UsdPhysics.RigidBodyAPI.Apply(body_prim)
        body_rb = UsdPhysics.RigidBodyAPI(body_prim)
        body_rb.CreateRigidBodyEnabledAttr(True)

        mass_api = (
            UsdPhysics.MassAPI(body_prim)
            if body_prim.HasAPI(UsdPhysics.MassAPI)
            else UsdPhysics.MassAPI.Apply(body_prim)
        )
        mass_api.CreateMassAttr(float(target_mass))
        mass_api.CreateDensityAttr(0.0)

    for prim in Usd.PrimRange(ref_prim):
        if not prim.IsValid():
            continue
        if body_path_str is not None and str(prim.GetPath()) == body_path_str:
            continue
        if prim.HasAPI(UsdPhysics.RigidBodyAPI):
            rb = UsdPhysics.RigidBodyAPI(prim)
            enabled_attr = rb.GetRigidBodyEnabledAttr()
            if enabled_attr.IsValid():
                enabled_attr.Set(False)
            else:
                rb.CreateRigidBodyEnabledAttr(False)


def _mount_quadcopter_usd_reference(mount_prim_path: str, usd_path: str, position) -> str:
    """Mount quadcopter USD under a physics-free Xform parent."""
    from isaacsim.core.utils.stage import add_reference_to_stage, get_current_stage

    from .crazyflie_config import quadcopter_reference_prim_path
    from pxr import Gf, UsdGeom

    stage = get_current_stage()
    mount_path = mount_prim_path.rstrip("/")
    ref_path = quadcopter_reference_prim_path(mount_path)

    mount_prim = stage.GetPrimAtPath(mount_path)
    if not mount_prim.IsValid():
        mount_prim = UsdGeom.Xform.Define(stage, mount_path).GetPrim()

    add_reference_to_stage(usd_path, ref_path)
    _repair_quadcopter_physics_hierarchy(
        ref_path,
        target_mass=float(load_flight_config().robot_mass),
    )

    xform = UsdGeom.Xformable(mount_prim)
    translation = Gf.Vec3d(
        float(position[0]),
        float(position[1]),
        float(position[2]),
    )
    translate_op = None
    for op in xform.GetOrderedXformOps():
        if op.GetOpType() == UsdGeom.XformOp.TypeTranslate:
            translate_op = op
            break
    if translate_op is None:
        translate_op = xform.AddTranslateOp()
    translate_op.Set(translation)
    return ref_path


class CrazyflieDemo:
    def __init__(self, name: str):
        self.name = name
        self.crazyflie_prim_path = "/World/Crazyflie_" + name
        self.root_prim_path = quadcopter_articulation_root_path(self.crazyflie_prim_path)
        self.initialized = False
        self.need_reinit = True
        self.command_cache = (
            np.zeros(4, dtype=np.float32) if np is not None else [0.0, 0.0, 0.0, 0.0]
        )
        self.controller = None
        self._spawn_position: np.ndarray | None = None
        self._spawn_failed = False
        self._spawn_error: str | None = None
        self._init_skip_logged = False
        self._prim_wait_logged = False

    def spawn(self, position):
        if np is None:
            raise RuntimeError("Crazyflie spawn requires numpy in the Isaac runtime.")
        self._spawn_position = resolve_spawn_position(position)
        self.controller = None
        self.initialized = False
        self._spawn_failed = False
        self._spawn_error = None
        self._init_skip_logged = False
        self._prim_wait_logged = False
        self.need_reinit = True

        print(
            "[INFO] Crazyflie spawn staged: "
            f"prim={self.crazyflie_prim_path} position={self._spawn_position.tolist()}"
        )

        try:
            usd_path = resolve_quadcopter_usd_uri()
        except QuadcopterUsdNotFoundError as exc:
            self._spawn_failed = True
            self._spawn_error = str(exc)
            self.need_reinit = False
            print(f"[ERROR] {exc}")
            return

        try:
            ref_path = _mount_quadcopter_usd_reference(
                self.crazyflie_prim_path,
                usd_path,
                self._spawn_position,
            )
            self.root_prim_path = resolve_quadcopter_articulation_root_path(
                self.crazyflie_prim_path
            )
            print(
                "[INFO] Quadcopter USD mounted: "
                f"mount={self.crazyflie_prim_path} ref={ref_path} "
                f"body={self.root_prim_path}"
            )
        except Exception as exc:
            self._spawn_failed = True
            self._spawn_error = f"{type(exc).__name__}: {exc}"
            self.need_reinit = False
            print(f"[ERROR] Quadcopter USD mount failed: {self._spawn_error}")
            return

        print("[INFO] Crazyflie PID controller initializes after Play.")

    def initialize(self):
        if self._spawn_failed:
            self.need_reinit = False
            if not self._init_skip_logged:
                print(
                    "[ERROR] Crazyflie initialize skipped: "
                    f"{self._spawn_error or 'spawn failed during asset resolution'}"
                )
                self._init_skip_logged = True
            return

        if self._spawn_position is None:
            self.mark_reinit_required()
            if not self._init_skip_logged:
                print("[ERROR] Crazyflie initialize skipped: spawn position is missing.")
                self._init_skip_logged = True
            return

        if self.controller is None:
            try:
                from .crazyflie_controller import CrazyfliePidFlightController

                self.controller = CrazyfliePidFlightController(
                    mount_prim_path=self.crazyflie_prim_path,
                    name=self.name,
                    position=self._spawn_position,
                )
            except Exception as exc:
                if _is_prim_not_ready(exc):
                    if not self._prim_wait_logged:
                        print(
                            "[INFO] Crazyflie prim not ready; "
                            "retrying after stage compose..."
                        )
                        self._prim_wait_logged = True
                    return
                self.mark_reinit_required()
                print(
                    f"[ERROR] Crazyflie controller create failed: "
                    f"{type(exc).__name__}: {exc}"
                )
                return

        try:
            self.controller.initialize()
            self.initialized = True
            self.need_reinit = False
            self._prim_wait_logged = False
            print("[INFO] Crazyflie PID flight controller initialized.")
        except Exception as exc:
            if _is_prim_not_ready(exc):
                if not self._prim_wait_logged:
                    print(
                        "[INFO] Crazyflie prim not ready; "
                        "retrying after stage compose..."
                    )
                    self._prim_wait_logged = True
                return
            self.controller = None
            self._spawn_failed = True
            self._spawn_error = f"{type(exc).__name__}: {exc}"
            self.need_reinit = False
            print(f"[ERROR] Crazyflie initialize failed: {exc}")

    def mark_reinit_required(self):
        self.initialized = False
        self.need_reinit = True
        if self.controller is not None:
            self.controller.invalidate()
            self.controller = None

    def reset(self):
        if self.controller is not None and hasattr(self.controller, "reset"):
            self.controller.reset()

    def hold_current_pose(self):
        if self.controller is not None and hasattr(self.controller, "hold_current_pose"):
            self.controller.hold_current_pose()
        if np is not None:
            self.command_cache = np.zeros(4, dtype=np.float32)

    def forward(self, stepsize):
        if not self.initialized or self.controller is None:
            return

        try:
            self.controller.set_command(self.command_cache)
            self.controller.forward(float(stepsize))
        except Exception as exc:
            if _is_prim_not_ready(exc):
                self.mark_reinit_required()
                return
            self.mark_reinit_required()
            raise

    def post_physics_forward(self):
        if not self.initialized or self.controller is None:
            return

        try:
            self.controller.apply_yaw_lock_after_physics()
        except Exception as exc:
            if _is_prim_not_ready(exc):
                self.mark_reinit_required()
                return
            self.mark_reinit_required()
            raise

    def step(self, command):
        if np is None:
            raise RuntimeError("Crazyflie step requires numpy in the Isaac runtime.")
        command = np.asarray(command, dtype=np.float32).reshape(-1)
        if command.size == 3:
            command = np.array(
                [command[0], command[1], 0.0, command[2]],
                dtype=np.float32,
            )
        elif command.size != 4:
            raise ValueError(
                f"Crazyflie command must have 3 or 4 values, got shape {command.shape}"
            )
        self.command_cache = command.copy()
