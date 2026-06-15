"""Resolve public-space layout asset names to on-disk USD with category fallbacks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

# Mirrors scripts/organize_lcstd_static_library.py primary + missing algorithm names.
ASSET_CATEGORIES: dict[str, str] = {
    "guangzhou_bus_stop": "traffic_infrastructure",
    "shared_bike_parking": "street_furniture",
    "tree_pool": "vegetation_and_environment",
    "flower_box": "vegetation_and_environment",
    "grass_patch": "vegetation_and_environment",
    "street_light": "street_furniture",
    "trash_bin": "street_furniture",
    "fire_hydrant": "street_furniture",
    "bollard": "traffic_infrastructure",
    "traffic_light_vehicle": "traffic_infrastructure",
    "traffic_light_pedestrian": "traffic_infrastructure",
    "metro_sign": "commercial_and_signage",
    "vending_machine": "commercial_and_signage",
    "smart_locker": "commercial_and_signage",
    "long_bench": "street_furniture",
    "seat_group": "street_furniture",
    "food_cart": "commercial_and_signage",
    "guard_rail": "traffic_infrastructure",
    "entrance_canopy": "street_furniture",
    "sculpture": "vegetation_and_environment",
}

# Preferred substitute asset_names when the requested name has no USD.
SUBSTITUTE_ORDER: dict[str, tuple[str, ...]] = {
    "guard_rail": ("bollard",),
    "entrance_canopy": ("metro_sign", "smart_locker", "street_light"),
    "sculpture": ("tree_pool", "flower_box", "grass_patch"),
    "shared_bike_parking": ("street_light", "trash_bin"),
}

# Same-category scan order when explicit substitutes are unavailable.
CATEGORY_ASSET_PRIORITY: dict[str, tuple[str, ...]] = {
    "traffic_infrastructure": (
        "bollard",
        "traffic_light_vehicle",
        "traffic_light_pedestrian",
        "guangzhou_bus_stop",
    ),
    "street_furniture": (
        "street_light",
        "trash_bin",
        "fire_hydrant",
        "long_bench",
        "seat_group",
        "shared_bike_parking",
    ),
    "commercial_and_signage": (
        "metro_sign",
        "vending_machine",
        "smart_locker",
        "food_cart",
    ),
    "vegetation_and_environment": (
        "tree_pool",
        "flower_box",
        "grass_patch",
    ),
}

# Neighbour categories to try after same-category options are exhausted.
RELATED_CATEGORIES: dict[str, tuple[str, ...]] = {
    "traffic_infrastructure": ("street_furniture",),
    "street_furniture": ("commercial_and_signage", "traffic_infrastructure"),
    "commercial_and_signage": ("street_furniture",),
    "vegetation_and_environment": ("street_furniture",),
}


@dataclass(frozen=True)
class ResolvedPublicSpaceAsset:
    path: Path
    requested_name: str
    resolved_name: str
    source: str  # direct | substitute | category | extra | related


class PublicSpaceAssetResolver:
    """Map layout asset_candidates_name to an existing LCSTD USD when possible."""

    def __init__(
        self,
        asset_name_map: dict[str, str],
        *,
        library_root: Path | str | None = None,
    ):
        self.asset_name_map = dict(asset_name_map or {})
        self.library_root = (
            Path(library_root).expanduser().resolve()
            if library_root is not None
            else _infer_library_root(self.asset_name_map)
        )
        self._extra_paths_by_category = (
            _index_extra_usd_paths(self.library_root)
            if self.library_root is not None
            else {}
        )

    def resolve(self, asset_name: str) -> ResolvedPublicSpaceAsset | None:
        requested = str(asset_name or "").strip()
        if not requested:
            return None

        direct = self._resolve_mapped(requested)
        if direct is not None:
            return ResolvedPublicSpaceAsset(
                path=direct,
                requested_name=requested,
                resolved_name=requested,
                source="direct",
            )

        for candidate in _unique_names(
            SUBSTITUTE_ORDER.get(requested, ()),
            _category_candidates(requested),
            _related_category_candidates(requested),
        ):
            if candidate == requested:
                continue
            path = self._resolve_mapped(candidate)
            if path is not None:
                return ResolvedPublicSpaceAsset(
                    path=path,
                    requested_name=requested,
                    resolved_name=candidate,
                    source="substitute" if candidate in SUBSTITUTE_ORDER.get(requested, ()) else "category",
                )

        category = ASSET_CATEGORIES.get(requested)
        if category is not None:
            extra_path = self._resolve_extra_in_category(category)
            if extra_path is not None:
                return ResolvedPublicSpaceAsset(
                    path=extra_path,
                    requested_name=requested,
                    resolved_name=extra_path.stem,
                    source="extra",
                )

        for related in RELATED_CATEGORIES.get(category or "", ()):
            for candidate in CATEGORY_ASSET_PRIORITY.get(related, ()):
                path = self._resolve_mapped(candidate)
                if path is not None:
                    return ResolvedPublicSpaceAsset(
                        path=path,
                        requested_name=requested,
                        resolved_name=candidate,
                        source="related",
                    )
            extra_path = self._resolve_extra_in_category(related)
            if extra_path is not None:
                return ResolvedPublicSpaceAsset(
                    path=extra_path,
                    requested_name=requested,
                    resolved_name=extra_path.stem,
                    source="related",
                )

        return None

    def _resolve_mapped(self, asset_name: str) -> Path | None:
        raw = self.asset_name_map.get(asset_name)
        if not raw:
            return None
        return _existing_file(Path(raw))

    def _resolve_extra_in_category(self, category: str) -> Path | None:
        paths = self._extra_paths_by_category.get(category) or []
        for path in paths:
            existing = _existing_file(path)
            if existing is not None:
                return existing

        if self.library_root is None:
            return None
        usd_dir = self.library_root / "usd" / category
        if not usd_dir.is_dir():
            return None
        for path in sorted(usd_dir.glob("*.usd")):
            existing = _existing_file(path)
            if existing is not None:
                return existing
        return None


def _infer_library_root(asset_name_map: dict[str, str]) -> Path | None:
    for raw in asset_name_map.values():
        path = Path(str(raw)).expanduser()
        for parent in [path, *path.parents]:
            if parent.name == "static" and (parent / "asset_name_map.json").exists():
                return parent.resolve()
            marker = parent / "public_space"
            if marker.is_dir() and (parent / "usd").is_dir():
                return parent.resolve()
    return None


def _index_extra_usd_paths(library_root: Path) -> dict[str, list[Path]]:
    indexed: dict[str, list[Path]] = {}
    extras_root = library_root / "public_space" / "_extras"
    if not extras_root.is_dir():
        return indexed
    for category_dir in sorted(extras_root.iterdir()):
        if not category_dir.is_dir():
            continue
        paths = sorted(category_dir.glob("*.usd"))
        if paths:
            indexed[category_dir.name] = paths
    return indexed


def _existing_file(path: Path) -> Path | None:
    candidate = path.expanduser()
    if candidate.is_symlink():
        target = candidate.resolve(strict=False)
        if target.is_file():
            return target
    if candidate.is_file():
        return candidate.resolve()
    return None


def _category_candidates(asset_name: str) -> tuple[str, ...]:
    category = ASSET_CATEGORIES.get(asset_name)
    if category is None:
        return ()
    return CATEGORY_ASSET_PRIORITY.get(category, ())


def _related_category_candidates(asset_name: str) -> tuple[str, ...]:
    category = ASSET_CATEGORIES.get(asset_name)
    if category is None:
        return ()
    names: list[str] = []
    for related in RELATED_CATEGORIES.get(category, ()):
        names.extend(CATEGORY_ASSET_PRIORITY.get(related, ()))
    return tuple(names)


def _unique_names(*groups: Iterable[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for group in groups:
        for name in group:
            if not name or name in seen:
                continue
            seen.add(name)
            ordered.append(name)
    return tuple(ordered)
