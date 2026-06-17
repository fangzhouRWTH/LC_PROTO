import numpy as np
from .isaac_adaptor import isaac_context as iscctx
import carb
from carb.input import KeyboardEventType

_DRONE_MOTION_KEYS = frozenset(
    {"W", "A", "S", "D", "Q", "E", "Z", "X", "UP", "DOWN", "LEFT", "RIGHT"}
)


def _normalize_keyboard_name(name: object) -> str:
    text = str(name).strip().upper()
    if not text:
        return ""
    text = text.split(".")[-1]
    for prefix in ("KEYBOARDINPUT_", "KEYBOARD_", "ARROW_", "KEY_", "INPUT_"):
        if text.startswith(prefix):
            text = text[len(prefix) :]
    return text


def _keyboard_key_name(event) -> str:
    key = event.input
    if hasattr(key, "name"):
        return _normalize_keyboard_name(key.name)
    return _normalize_keyboard_name(key)


def compute_drone_keyboard_command(
    pressed_enums: set,
    pressed_names: set,
    *,
    vx_speed: float = 0.6,
    vy_speed: float = 0.45,
    vz_speed: float = 0.35,
    yaw_speed: float = 0.6,
) -> np.ndarray:
    """Build [forward, strafe, vertical, yaw_rate] for drone controls."""
    command = np.zeros(4, dtype=np.float32)
    normalized_names = {_normalize_keyboard_name(name) for name in pressed_names}

    def key_pressed(key_enum, *names: str) -> bool:
        if key_enum in pressed_enums:
            return True
        return any(_normalize_keyboard_name(name) in normalized_names for name in names)

    if key_pressed(carb.input.KeyboardInput.W, "W") or key_pressed(
        carb.input.KeyboardInput.UP,
        "UP",
    ):
        command[0] += vx_speed
    if key_pressed(carb.input.KeyboardInput.S, "S") or key_pressed(
        carb.input.KeyboardInput.DOWN,
        "DOWN",
    ):
        command[0] -= vx_speed
    if key_pressed(carb.input.KeyboardInput.A, "A"):
        command[1] += vy_speed
    if key_pressed(carb.input.KeyboardInput.D, "D"):
        command[1] -= vy_speed
    if key_pressed(carb.input.KeyboardInput.Z, "Z"):
        command[2] += vz_speed
    if key_pressed(carb.input.KeyboardInput.X, "X"):
        command[2] -= vz_speed
    if key_pressed(carb.input.KeyboardInput.Q, "Q") or key_pressed(
        carb.input.KeyboardInput.LEFT,
        "LEFT",
    ):
        command[3] += yaw_speed
    if key_pressed(carb.input.KeyboardInput.E, "E") or key_pressed(
        carb.input.KeyboardInput.RIGHT,
        "RIGHT",
    ):
        command[3] -= yaw_speed

    return command


class KeyboardVelocityController:
    def __init__(self, vx=0.6, vy=0.4, yaw=0.8, *, show_controls: bool = True):
        self.vx_speed = vx
        self.vy_speed = vy
        self.yaw_speed = yaw

        self.command = np.zeros(3, dtype=np.float32)

        self._pressed = set()
        self._pressed_names = set()

        self._app_window = (
            iscctx.get_isaac_context().omni_appwindow.get_default_app_window()
        )
        self._keyboard = self._app_window.get_keyboard()
        self._input = carb.input.acquire_input_interface()

        self._sub_id = self._input.subscribe_to_keyboard_events(
            self._keyboard,
            self._on_keyboard_event,
        )

        if show_controls:
            print("[OK] Keyboard controller initialized.")
            print(
                "Arrow Up/Down: forward/backward, Arrow Left/Right: turn left/right, Space: stop"
            )

    def _on_keyboard_event(self, event):
        key = event.input
        key_name = _keyboard_key_name(event)

        if event.type in (KeyboardEventType.KEY_PRESS, KeyboardEventType.KEY_REPEAT):
            self._pressed.add(key)
            if key_name:
                self._pressed_names.add(key_name)

        elif event.type == KeyboardEventType.KEY_RELEASE:
            self._pressed.discard(key)
            self._pressed_names.discard(key_name)

        self._update_command()
        return True

    def _key_pressed(self, key_enum, *names: str) -> bool:
        if key_enum in self._pressed:
            return True
        return any(name in self._pressed_names for name in names)

    def _update_command(self):
        self.command[:] = 0.0

        # forward / backward
        if self._key_pressed(carb.input.KeyboardInput.UP, "UP"):
            self.command[0] += self.vx_speed
        if self._key_pressed(carb.input.KeyboardInput.DOWN, "DOWN"):
            self.command[0] -= self.vx_speed

        # yaw rotation
        if self._key_pressed(carb.input.KeyboardInput.LEFT, "LEFT"):
            self.command[2] += self.yaw_speed
        if self._key_pressed(carb.input.KeyboardInput.RIGHT, "RIGHT"):
            self.command[2] -= self.yaw_speed

        # emergency stop
        if self._key_pressed(carb.input.KeyboardInput.SPACE, "SPACE"):
            self.command[:] = 0.0
            self._pressed.clear()
            self._pressed_names.clear()

    def get_command(self):
        return self.command.copy()

    def shutdown(self):
        if self._sub_id is not None:
            self._input.unsubscribe_to_keyboard_events(self._keyboard, self._sub_id)
            self._sub_id = None


class DroneKeyboardController(KeyboardVelocityController):
    """WASD + Z/X + Q/E keyboard layout for fake drone control."""

    def __init__(self, vx=0.6, vy=0.45, vz=0.35, yaw=0.6):
        self.vz_speed = vz
        self._hold_requested = False
        super().__init__(vx=vx, vy=vy, yaw=yaw, show_controls=False)
        self.command = np.zeros(4, dtype=np.float32)
        print(
            "[OK] Drone keyboard: "
            "W/S forward/back, A/D strafe, Z/X up/down, Q/E yaw, "
            "arrow keys legacy forward/yaw, Space hover-hold"
        )

    def _on_keyboard_event(self, event):
        key = event.input
        key_name = _keyboard_key_name(event)

        if event.type in (
            KeyboardEventType.KEY_PRESS,
            KeyboardEventType.KEY_REPEAT,
        ):
            if key_name in _DRONE_MOTION_KEYS:
                self._pressed.add(key)
                self._pressed_names.add(key_name)
            elif key_name == "SPACE" and event.type == KeyboardEventType.KEY_PRESS:
                self._pressed.clear()
                self._pressed_names.clear()
                self._hold_requested = True
        elif event.type == KeyboardEventType.KEY_RELEASE:
            self._pressed.discard(key)
            self._pressed_names.discard(key_name)

        self._update_command()
        return True

    def _update_command(self):
        self.command[:] = compute_drone_keyboard_command(
            self._pressed,
            self._pressed_names,
            vx_speed=self.vx_speed,
            vy_speed=self.vy_speed,
            vz_speed=self.vz_speed,
            yaw_speed=self.yaw_speed,
        )

    def consume_hold_request(self) -> bool:
        if not self._hold_requested:
            return False
        self._hold_requested = False
        return True


def create_keyboard_controller(robot_type: str):
    from .isaac_robots.crazyflie_config import load_flight_config, uses_raw_keyboard_command

    if uses_raw_keyboard_command(robot_type):
        cfg = load_flight_config()
        return DroneKeyboardController(
            vx=cfg.forward_speed,
            vy=cfg.strafe_speed,
            vz=cfg.vertical_speed,
            yaw=cfg.yaw_rate,
        )
    return KeyboardVelocityController()
