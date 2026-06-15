"""Resolve USD asset paths against the scene file directory (Isaac-free)."""

from __future__ import annotations

import pathlib


def resolve_relative_asset_path(
    asset_path: str,
    scene_dir: str | pathlib.Path,
) -> str:
    """Turn Blender-style relative texture paths into absolute filesystem paths."""
    text = str(asset_path or "").strip()
    if not text or text.startswith(("@", "omniverse:", "http://", "https://")):
        return text

    if text.startswith("file://"):
        local_text = text[len("file://") :]
        local_path = pathlib.Path(local_text)
        if local_path.is_absolute():
            return text
        text = local_text

    path = pathlib.Path(text)
    if path.is_absolute():
        return str(path)

    anchor = pathlib.Path(scene_dir).expanduser().resolve()
    return str((anchor / path).resolve())


def repath_callback_for_scene_dir(scene_dir: str | pathlib.Path):
    anchor = pathlib.Path(scene_dir).expanduser().resolve()

    def callback(asset_path: str) -> str:
        return resolve_relative_asset_path(asset_path, anchor)

    return callback
