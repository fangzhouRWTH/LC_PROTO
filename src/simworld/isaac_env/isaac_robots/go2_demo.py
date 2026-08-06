try:
    import numpy as np
except Exception:  # pragma: no cover - non-Isaac unit-test environment
    np = None

from .go2_config import Go2UsdNotFoundError, resolve_go2_usd_uri
from .go2_training_config import Go2TrainingConfigError


def _is_go2_prim_not_ready(exc: BaseException) -> bool:
    return "needs to created before wrapping it as view" in str(exc)


def _mount_go2_usd_reference(prim_path: str, usd_path: str, position) -> None:
    from isaacsim.core.utils.stage import add_reference_to_stage
    from pxr import Gf, UsdGeom

    prim = add_reference_to_stage(usd_path, prim_path)
    xform = UsdGeom.Xformable(prim)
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


class Go2Demo:
    def __init__(self, name: str):
        self.name = name
        self.go2_prim_path = "/World/Go2_" + name
        self.root_prim_path = self.go2_prim_path
        # The outer prim is only the spawn transform. Sensors must be parented
        # to the rigid base link so they follow the locomotion articulation.
        # The referenced USD's default prim is composed directly onto the
        # spawn prim, so its rigid base link resolves as <spawn>/base.
        self.sensor_mount_prim_path = f"{self.go2_prim_path}/base"
        self.initialized = False
        self.need_reinit = True
        self.command_cache = (
            np.zeros(3, dtype=np.float32) if np is not None else [0.0, 0.0, 0.0]
        )
        self.go2 = None
        self._spawn_position: np.ndarray | None = None
        self._spawn_failed = False
        self._spawn_error: str | None = None
        self._init_skip_logged = False
        self._prim_wait_logged = False

    def spawn(self, position):
        if np is None:
            raise RuntimeError("Go2 spawn requires numpy in the Isaac runtime.")
        self._spawn_position = np.asarray(position, dtype=np.float32).reshape(-1)
        if self._spawn_position.size < 3:
            raise ValueError(
                f"Go2 spawn position must have 3 values, got {self._spawn_position.size}"
            )
        self._spawn_position = self._spawn_position[:3].copy()
        if abs(float(self._spawn_position[2])) < 0.05:
            self._spawn_position[2] = 0.4

        self.go2 = None
        self.initialized = False
        self._spawn_failed = False
        self._spawn_error = None
        self._init_skip_logged = False
        self._prim_wait_logged = False
        self.need_reinit = True

        print(
            "[INFO] Go2 spawn staged: "
            f"prim={self.go2_prim_path} position={self._spawn_position.tolist()}"
        )

        try:
            usd_path = resolve_go2_usd_uri()
        except Go2UsdNotFoundError as exc:
            self._spawn_failed = True
            self._spawn_error = str(exc)
            self.need_reinit = False
            print(f"[ERROR] {exc}")
            return

        try:
            _mount_go2_usd_reference(
                self.go2_prim_path,
                usd_path,
                self._spawn_position,
            )
            print(f"[INFO] Go2 USD mounted at {self.go2_prim_path}")
        except Exception as exc:
            self._spawn_failed = True
            self._spawn_error = f"{type(exc).__name__}: {exc}"
            self.need_reinit = False
            print(f"[ERROR] Unitree Go2 USD mount failed: {self._spawn_error}")
            return

        print("[INFO] Go2 policy load runs after Play.")

    def initialize(self):
        self.initialize_go2()

    def initialize_go2(self):
        if self._spawn_failed:
            self.need_reinit = False
            if not self._init_skip_logged:
                print(
                    "[ERROR] Unitree Go2 initialize skipped: "
                    f"{self._spawn_error or 'spawn failed during asset resolution'}"
                )
                self._init_skip_logged = True
            return

        if self._spawn_position is None:
            self.mark_reinit_required()
            if not self._init_skip_logged:
                print("[ERROR] Unitree Go2 initialize skipped: spawn position is missing.")
                self._init_skip_logged = True
            return

        if self.go2 is None:
            try:
                from .go2_policy import Go2RoughTerrainPolicy

                self.go2 = Go2RoughTerrainPolicy(
                    prim_path=self.go2_prim_path,
                    name=self.name,
                    position=self._spawn_position,
                )
            except Go2UsdNotFoundError as exc:
                self._spawn_failed = True
                self._spawn_error = str(exc)
                self.need_reinit = False
                print(f"[ERROR] {exc}")
                return
            except Go2TrainingConfigError as exc:
                self._spawn_failed = True
                self._spawn_error = str(exc)
                self.need_reinit = False
                print(f"[ERROR] {exc}")
                return
            except Exception as exc:
                if _is_go2_prim_not_ready(exc):
                    if not self._prim_wait_logged:
                        print(
                            "[INFO] Go2 articulation prim not ready; "
                            "retrying after stage compose..."
                        )
                        self._prim_wait_logged = True
                    return
                self.mark_reinit_required()
                print(
                    f"[ERROR] Unitree Go2 policy load failed: "
                    f"{type(exc).__name__}: {exc}"
                )
                return

        try:
            self.go2.initialize()
            self.initialized = True
            self.need_reinit = False
            self._prim_wait_logged = False
            print("[INFO] Unitree Go2 initialized.")
        except Exception as exc:
            if _is_go2_prim_not_ready(exc):
                if not self._prim_wait_logged:
                    print(
                        "[INFO] Go2 articulation prim not ready; "
                        "retrying after stage compose..."
                    )
                    self._prim_wait_logged = True
                return
            self.mark_reinit_required()
            print(f"[ERROR] Unitree Go2 initialize failed: {exc}")

    def mark_reinit_required(self):
        self.initialized = False
        self.need_reinit = True

    def reset(self):
        if self.go2 is not None and hasattr(self.go2, "reset"):
            self.go2.reset()

    def forward(self, stepsize):
        if not self.initialized or self.go2 is None:
            return

        try:
            self.go2.forward(stepsize, self.command_cache)
        except Exception:
            self.mark_reinit_required()
            raise

    def step(self, command):
        if np is None:
            raise RuntimeError("Go2 step requires numpy in the Isaac runtime.")
        command = np.asarray(command, dtype=np.float32).reshape(-1)
        if command.size != 3:
            raise ValueError(
                f"Go2 command must have 3 values, got shape {command.shape}"
            )

        self.command_cache = command.copy()
