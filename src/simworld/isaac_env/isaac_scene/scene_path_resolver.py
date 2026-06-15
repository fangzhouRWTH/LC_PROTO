"""Repath relative USD assets after opening a scene stage in Isaac Sim."""

from __future__ import annotations

import os
import pathlib

from engine.scene_asset_paths import resolve_relative_asset_path


def repath_stage_relative_assets(stage, scene_path: str | pathlib.Path) -> int:
    """Absolutize relative asset paths against the opened scene USD directory."""
    from pxr import UsdUtils

    scene_file = pathlib.Path(scene_path).expanduser().resolve()
    scene_dir = scene_file.parent
    changed = 0

    def callback(asset_path: str) -> str:
        nonlocal changed
        updated = resolve_relative_asset_path(asset_path, scene_dir)
        if updated != asset_path:
            changed += 1
        return updated

    for layer in stage.GetLayerStack():
        UsdUtils.ModifyAssetPaths(layer, callback)

    if changed:
        print(
            "[INFO] Repathed "
            f"{changed} relative asset path(s) against scene dir {scene_dir}"
        )
    return changed


def scene_resolve_relative_assets_enabled() -> bool:
    raw = os.environ.get("SCENE_RESOLVE_RELATIVE_ASSETS", "true").strip().lower()
    return raw not in {"0", "false", "no", "off"}
