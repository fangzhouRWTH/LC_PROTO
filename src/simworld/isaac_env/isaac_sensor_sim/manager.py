from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .base import BaseSensor
from .frame import SensorFrame


@dataclass
class SensorRig:
    rig_id: str
    sensors: list[BaseSensor] = field(default_factory=list)
    active_sensor_id: str | None = None

    def initialize(self) -> None:
        for sensor in self.sensors:
            sensor.initialize()

        self._activate_initial_if_ready()

    def ensure_initialized(self) -> None:
        became_ready = False
        for sensor in self.sensors:
            for method_name in ("ensure_target_ready", "ensure_mount_ready"):
                ensure_ready = getattr(sensor, method_name, None)
                if callable(ensure_ready) and ensure_ready():
                    became_ready = True
                    break

        if became_ready or self.active_sensor_id is not None:
            self._activate_initial_if_ready()

    def _activate_initial_if_ready(self) -> None:
        if self.active_sensor_id is None:
            return

        target = self.get_sensor(self.active_sensor_id)
        if target is None:
            return

        is_operational = getattr(target, "is_operational", True)
        if not isinstance(is_operational, bool):
            is_operational = bool(is_operational)
        if not is_operational:
            return

        if self.active_sensor is target and getattr(target, "_is_active", False):
            return

        self.activate(self.active_sensor_id)

    def activate(self, sensor_id: str) -> None:
        target = self.get_sensor(sensor_id)
        if target is None:
            raise ValueError(f"Unknown sensor id for rig {self.rig_id}: {sensor_id}")

        for sensor in self.sensors:
            if sensor is not target:
                sensor.deactivate()

        target.activate()
        self.active_sensor_id = sensor_id

    def update(self, timestamp: float, dt: float) -> dict[str, SensorFrame]:
        frames: dict[str, SensorFrame] = {}
        for sensor in self.sensors:
            frame = sensor.update(timestamp, dt)
            if frame is not None:
                frames[sensor.sensor_id] = frame
        return frames

    @property
    def active_sensor(self) -> BaseSensor | None:
        if self.active_sensor_id is None:
            return None
        return self.get_sensor(self.active_sensor_id)

    def get_sensor(self, sensor_id: str) -> BaseSensor | None:
        return next(
            (sensor for sensor in self.sensors if sensor.sensor_id == sensor_id),
            None,
        )

    def sensor_ids(self) -> tuple[str, ...]:
        return tuple(sensor.sensor_id for sensor in self.sensors)

    def viewport_camera_sensor_ids(self) -> tuple[str, ...]:
        return tuple(
            sensor.sensor_id
            for sensor in self.sensors
            if isinstance(getattr(sensor, "camera_prim_path", None), str)
        )

    def activate_next_viewport_camera(self) -> str | None:
        camera_sensor_ids = self.viewport_camera_sensor_ids()
        if not camera_sensor_ids:
            return None

        if self.active_sensor_id not in camera_sensor_ids:
            next_sensor_id = camera_sensor_ids[0]
        else:
            index = camera_sensor_ids.index(self.active_sensor_id)
            next_sensor_id = camera_sensor_ids[(index + 1) % len(camera_sensor_ids)]

        self.activate(next_sensor_id)
        return next_sensor_id

    @property
    def active_viewport_camera_prim_path(self) -> str | None:
        sensor = self.active_sensor
        if sensor is None:
            return None
        camera_prim_path = getattr(sensor, "camera_prim_path", None)
        if isinstance(camera_prim_path, str) and camera_prim_path:
            return camera_prim_path
        return None

    @classmethod
    def from_sensors(
        cls,
        rig_id: str,
        sensors: Iterable[BaseSensor],
        active_sensor_id: str | None = None,
    ) -> "SensorRig":
        return cls(
            rig_id=rig_id,
            sensors=list(sensors),
            active_sensor_id=active_sensor_id,
        )
