from __future__ import annotations

from dataclasses import dataclass
import json
import pathlib


Command3 = tuple[float, float, float]


@dataclass(frozen=True)
class RobotCommandSegment:
    duration_s: float
    command: Command3
    label: str = ""


@dataclass(frozen=True)
class RobotCommandTimeline:
    segments: tuple[RobotCommandSegment, ...]
    stop_at_end: bool = True

    @property
    def duration_s(self) -> float:
        return sum(segment.duration_s for segment in self.segments)

    def command_at(self, elapsed_s: float) -> Command3:
        remaining = max(0.0, float(elapsed_s))
        for segment in self.segments:
            if remaining < segment.duration_s:
                return segment.command
            remaining -= segment.duration_s
        return (0.0, 0.0, 0.0)

    def complete(self, elapsed_s: float) -> bool:
        return self.stop_at_end and float(elapsed_s) >= self.duration_s

    @classmethod
    def from_json_file(cls, path: pathlib.Path | str) -> RobotCommandTimeline:
        source_path = pathlib.Path(path).expanduser().resolve()
        payload = json.loads(source_path.read_text(encoding="utf-8"))
        raw_segments = payload.get("segments")
        if not isinstance(raw_segments, list) or not raw_segments:
            raise ValueError("Robot command timeline requires a non-empty segments list.")

        segments: list[RobotCommandSegment] = []
        for index, item in enumerate(raw_segments):
            if not isinstance(item, dict):
                raise ValueError(f"Robot command segment {index} must be an object.")
            duration_s = float(item.get("duration_s", 0.0))
            if duration_s <= 0.0:
                raise ValueError(
                    f"Robot command segment {index} duration_s must be greater than zero."
                )
            raw_command = item.get("command")
            if not isinstance(raw_command, list) or len(raw_command) != 3:
                raise ValueError(
                    f"Robot command segment {index} command must contain 3 values."
                )
            segments.append(
                RobotCommandSegment(
                    duration_s=duration_s,
                    command=(
                        float(raw_command[0]),
                        float(raw_command[1]),
                        float(raw_command[2]),
                    ),
                    label=str(item.get("label", "")),
                )
            )

        return cls(
            segments=tuple(segments),
            stop_at_end=bool(payload.get("stop_at_end", True)),
        )
