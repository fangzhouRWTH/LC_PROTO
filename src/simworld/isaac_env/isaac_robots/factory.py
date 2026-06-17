from typing import Protocol

from . import noop


class SimRobot(Protocol):
    initialized: bool
    need_reinit: bool
    root_prim_path: str

    def spawn(self, position): ...

    def initialize(self): ...

    def mark_reinit_required(self): ...

    def forward(self, stepsize): ...

    def step(self, command): ...


ROBOT_REGISTRY = {
    "crazyflie": "fake_drone_demo.FakeDroneDemo",
    "crazyflie_pid": "crazyflie_demo.CrazyflieDemo",
    "drone": "fake_drone_demo.FakeDroneDemo",
    "fake_drone": "fake_drone_demo.FakeDroneDemo",
    "go2": "go2_demo.Go2Demo",
    "none": noop.NoOpRobot,
    "pid_drone": "crazyflie_demo.CrazyflieDemo",
    "quadcopter": "fake_drone_demo.FakeDroneDemo",
    "spot": "spot_demo.SpotDemo",
    "unitree_go2": "go2_demo.Go2Demo",
    "unitreego": "go2_demo.Go2Demo",
}


def available_robot_types() -> tuple[str, ...]:
    return tuple(sorted(ROBOT_REGISTRY))


def create_robot(robot_type: str, name: str) -> SimRobot:
    try:
        robot_cls = ROBOT_REGISTRY[robot_type]
    except KeyError as exc:
        available = ", ".join(available_robot_types())
        raise ValueError(
            f"Unsupported robot type: {robot_type}. Available robot types: {available}"
        ) from exc

    if robot_cls == "spot_demo.SpotDemo":
        from . import spot_demo

        return spot_demo.SpotDemo(name)
    if robot_cls == "go2_demo.Go2Demo":
        from . import go2_demo

        return go2_demo.Go2Demo(name)
    if robot_cls == "crazyflie_demo.CrazyflieDemo":
        from . import crazyflie_demo

        return crazyflie_demo.CrazyflieDemo(name)
    if robot_cls == "fake_drone_demo.FakeDroneDemo":
        from . import fake_drone_demo

        return fake_drone_demo.FakeDroneDemo(name)
    return robot_cls(name)
