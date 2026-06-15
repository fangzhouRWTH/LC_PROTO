"""Load Unitree Go2 training assets from the repo ``unitreego/`` directory."""

from __future__ import annotations

import dataclasses
import io
import os
import pathlib
from typing import Any

import yaml

from .go2_config import (
    ACTION_DIM,
    DEFAULT_ENV_CONFIG,
    DEFAULT_POLICY_CHECKPOINT,
    OBS_DIM,
    unitreego_asset_dir,
)


class Go2TrainingConfigError(FileNotFoundError):
    """Raised when required Unitree Go2 training assets are missing."""


@dataclasses.dataclass(frozen=True)
class Go2TrainingConfig:
    asset_dir: pathlib.Path
    env_path: pathlib.Path
    agent_path: pathlib.Path
    checkpoint_path: pathlib.Path
    decimation: int
    sim_dt: float
    render_interval: int
    action_scale: float
    ang_vel_obs_scale: float
    joint_vel_obs_scale: float
    actor_hidden_dims: tuple[int, ...]
    default_joint_pos: dict[str, float]

    @classmethod
    def resolve(
        cls,
        *,
        policy_dir: str | pathlib.Path | None = None,
        policy_checkpoint: str = DEFAULT_POLICY_CHECKPOINT,
        env_config: str = DEFAULT_ENV_CONFIG,
        agent_config: str = "agent.yaml",
    ) -> Go2TrainingConfig:
        asset_dir = pathlib.Path(policy_dir) if policy_dir is not None else unitreego_asset_dir()
        asset_dir = asset_dir.expanduser().resolve()
        env_path = asset_dir / env_config
        agent_path = asset_dir / agent_config
        checkpoint_path = asset_dir / policy_checkpoint

        missing = [
            str(path)
            for path in (env_path, agent_path, checkpoint_path)
            if not path.is_file()
        ]
        if missing:
            raise Go2TrainingConfigError(
                "Unitree Go2 training assets are missing: "
                + ", ".join(missing)
                + f". Expected files under {asset_dir}. "
                "Set UNITREEGO_DIR to override the asset directory."
            )

        env_data = load_env_config_dict(env_path)
        agent_data = load_agent_config_dict(agent_path)
        return cls.from_dicts(
            asset_dir=asset_dir,
            env_path=env_path,
            agent_path=agent_path,
            checkpoint_path=checkpoint_path,
            env_data=env_data,
            agent_data=agent_data,
        )

    @classmethod
    def from_dicts(
        cls,
        *,
        asset_dir: pathlib.Path,
        env_path: pathlib.Path,
        agent_path: pathlib.Path,
        checkpoint_path: pathlib.Path,
        env_data: dict[str, Any],
        agent_data: dict[str, Any],
    ) -> Go2TrainingConfig:
        observations = env_data.get("observations", {}).get("policy", {})
        actions = env_data.get("actions", {}).get("joint_pos", {})
        sim = env_data.get("sim", {})
        init_state = env_data.get("scene", {}).get("robot", {}).get("init_state", {})
        policy = agent_data.get("policy", {})

        ang_vel_scale = observations.get("base_ang_vel", {}).get("scale")
        joint_vel_scale = observations.get("joint_vel", {}).get("scale")
        action_scale = actions.get("scale")
        hidden_dims = policy.get("actor_hidden_dims")
        joint_pos = init_state.get("joint_pos", {})

        if ang_vel_scale is None or joint_vel_scale is None or action_scale is None:
            raise Go2TrainingConfigError(
                f"env.yaml under {asset_dir} is missing policy observation/action scales."
            )
        if not hidden_dims:
            raise Go2TrainingConfigError(
                f"agent.yaml under {asset_dir} is missing policy.actor_hidden_dims."
            )
        if not isinstance(joint_pos, dict):
            raise Go2TrainingConfigError(
                f"env.yaml under {asset_dir} is missing scene.robot.init_state.joint_pos."
            )

        return cls(
            asset_dir=asset_dir,
            env_path=env_path,
            agent_path=agent_path,
            checkpoint_path=checkpoint_path,
            decimation=int(env_data.get("decimation", 4)),
            sim_dt=float(sim.get("dt", 0.005)),
            render_interval=int(sim.get("render_interval", 4)),
            action_scale=float(action_scale),
            ang_vel_obs_scale=float(ang_vel_scale),
            joint_vel_obs_scale=float(joint_vel_scale),
            actor_hidden_dims=tuple(int(dim) for dim in hidden_dims),
            default_joint_pos={
                str(name): float(value) for name, value in joint_pos.items()
            },
        )

    @property
    def obs_dim(self) -> int:
        return OBS_DIM

    @property
    def action_dim(self) -> int:
        return ACTION_DIM

    def summary_lines(self) -> list[str]:
        return [
            f"asset_dir={self.asset_dir}",
            f"env={self.env_path.name}",
            f"agent={self.agent_path.name}",
            f"checkpoint={self.checkpoint_path.name}",
            (
                "physics="
                f"decimation={self.decimation} "
                f"dt={self.sim_dt} "
                f"render_interval={self.render_interval}"
            ),
            (
                "policy="
                f"action_scale={self.action_scale} "
                f"ang_vel_scale={self.ang_vel_obs_scale} "
                f"joint_vel_scale={self.joint_vel_obs_scale} "
                f"hidden_dims={self.actor_hidden_dims}"
            ),
        ]


def _yaml_tuple_constructor(loader: yaml.SafeLoader, node: yaml.Node) -> tuple[Any, ...]:
    return tuple(loader.construct_sequence(node))


class _UnitreeGoYamlLoader(yaml.SafeLoader):
    def ignore_unknown(self, node: yaml.Node) -> None:
        del node
        return None


_UnitreeGoYamlLoader.add_constructor(
    "tag:yaml.org,2002:python/tuple",
    _yaml_tuple_constructor,
)
_UnitreeGoYamlLoader.add_constructor(None, _UnitreeGoYamlLoader.ignore_unknown)


def _build_yaml_loader() -> type[yaml.SafeLoader]:
    return _UnitreeGoYamlLoader


def load_env_config_dict(path: str | pathlib.Path) -> dict[str, Any]:
    env_path = pathlib.Path(path).expanduser().resolve()
    if not env_path.is_file():
        raise Go2TrainingConfigError(f"Go2 env config not found: {env_path}")

    with env_path.open("r", encoding="utf-8") as handle:
        data = yaml.load(handle, Loader=_build_yaml_loader())
    if not isinstance(data, dict):
        raise Go2TrainingConfigError(f"Go2 env config must be a mapping: {env_path}")
    return data


def load_agent_config_dict(path: str | pathlib.Path) -> dict[str, Any]:
    agent_path = pathlib.Path(path).expanduser().resolve()
    if not agent_path.is_file():
        raise Go2TrainingConfigError(f"Go2 agent config not found: {agent_path}")

    with agent_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise Go2TrainingConfigError(f"Go2 agent config must be a mapping: {agent_path}")
    return data


def parse_env_config_via_omni(env_config_path: str) -> dict[str, Any]:
    """Parse env.yaml the same way Isaac PolicyController does."""
    from isaacsim.robot.policy.examples.controllers.config_loader import parse_env_config

    return parse_env_config(env_config_path)


def load_env_config_for_runtime(env_path: str | pathlib.Path) -> dict[str, Any]:
    """Prefer Isaac omni.client parsing; fall back to local YAML for tests."""
    resolved = pathlib.Path(str(env_path).replace("file://", "")).expanduser().resolve()
    try:
        import omni  # noqa: F401

        from .go2_config import omniverse_readable_path

        return parse_env_config_via_omni(omniverse_readable_path(resolved))
    except Exception:
        return load_env_config_dict(resolved)


def resolve_policy_checkpoint_name() -> str:
    return os.environ.get("GO2_POLICY_CHECKPOINT", DEFAULT_POLICY_CHECKPOINT).strip()


def resolve_env_config_name() -> str:
    return os.environ.get("GO2_ENV_CONFIG", DEFAULT_ENV_CONFIG).strip()
