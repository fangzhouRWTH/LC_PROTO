"""Small JSON-driven camera timeline for demo-video shots."""

from __future__ import annotations

from dataclasses import dataclass
import json
import pathlib


Vector3 = tuple[float, float, float]


@dataclass(frozen=True)
class CameraShotKeyframe:
    time_s: float
    eye: Vector3
    target: Vector3


@dataclass(frozen=True)
class CameraShotSample:
    eye: Vector3
    target: Vector3


@dataclass(frozen=True)
class CameraShotTimeline:
    keyframes: tuple[CameraShotKeyframe, ...]
    interpolation: str = "smoothstep"

    def __post_init__(self) -> None:
        if not self.keyframes:
            raise ValueError("Camera shot timeline requires at least one keyframe.")
        if self.interpolation not in {"linear", "smoothstep"}:
            raise ValueError(
                "Camera shot interpolation must be 'linear' or 'smoothstep'."
            )

        previous_time = -1.0
        for keyframe in self.keyframes:
            if keyframe.time_s < 0.0 or keyframe.time_s <= previous_time:
                raise ValueError(
                    "Camera shot keyframe times must be non-negative and increasing."
                )
            if keyframe.eye == keyframe.target:
                raise ValueError("Camera shot eye and target must be different.")
            previous_time = keyframe.time_s

    @property
    def duration_s(self) -> float:
        return float(self.keyframes[-1].time_s)

    @classmethod
    def from_json_file(cls, path: str | pathlib.Path) -> CameraShotTimeline:
        source = pathlib.Path(path)
        payload = json.loads(source.read_text(encoding="utf-8"))
        raw_keyframes = payload.get("keyframes")
        if not isinstance(raw_keyframes, list):
            raise ValueError("Camera shot JSON must contain a keyframes list.")

        keyframes = tuple(
            CameraShotKeyframe(
                time_s=float(item["time_s"]),
                eye=_vector3(item["eye"], field_name="eye"),
                target=_vector3(item["target"], field_name="target"),
            )
            for item in raw_keyframes
        )
        return cls(
            keyframes=keyframes,
            interpolation=str(payload.get("interpolation", "smoothstep"))
            .strip()
            .lower(),
        )

    def sample(self, timestamp_s: float) -> CameraShotSample:
        now_s = max(0.0, float(timestamp_s))
        first = self.keyframes[0]
        if now_s <= first.time_s or len(self.keyframes) == 1:
            return CameraShotSample(eye=first.eye, target=first.target)

        last = self.keyframes[-1]
        if now_s >= last.time_s:
            return CameraShotSample(eye=last.eye, target=last.target)

        for left, right in zip(self.keyframes, self.keyframes[1:]):
            if now_s > right.time_s:
                continue
            span_s = right.time_s - left.time_s
            amount = (now_s - left.time_s) / span_s
            if self.interpolation == "smoothstep":
                amount = amount * amount * (3.0 - (2.0 * amount))
            return CameraShotSample(
                eye=_lerp_vector(left.eye, right.eye, amount),
                target=_lerp_vector(left.target, right.target, amount),
            )

        return CameraShotSample(eye=last.eye, target=last.target)

    def apply(self, *, timestamp_s: float, camera_prim_path: str) -> CameraShotSample:
        from .isaac_adaptor import isaac_context as iscctx

        sample = self.sample(timestamp_s)
        set_camera_view = (
            iscctx.get_isaac_context().isaac_core_utils.viewports.set_camera_view
        )
        set_camera_view(
            eye=list(sample.eye),
            target=list(sample.target),
            camera_prim_path=camera_prim_path,
        )
        return sample


def _vector3(value, *, field_name: str) -> Vector3:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"Camera shot {field_name} must contain exactly 3 values.")
    return (float(value[0]), float(value[1]), float(value[2]))


def _lerp_vector(left: Vector3, right: Vector3, amount: float) -> Vector3:
    return tuple(
        float(start) + ((float(end) - float(start)) * float(amount))
        for start, end in zip(left, right)
    )
