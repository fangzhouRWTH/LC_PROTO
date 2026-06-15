"""Tests for public-space asset name -> USD resolution with category fallbacks."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from engine.area_placement_bridge import load_asset_name_map
from engine.public_space_asset_resolver import PublicSpaceAssetResolver

REPO_ROOT = Path(__file__).resolve().parents[1]
STATIC_ROOT = REPO_ROOT / "assets" / "lcstd_assets_library" / "static"
MAP_PATH = STATIC_ROOT / "asset_name_map.json"


class PublicSpaceAssetResolverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not MAP_PATH.is_file():
            raise unittest.SkipTest(f"Missing asset map: {MAP_PATH}")
        cls.asset_map = load_asset_name_map(MAP_PATH)
        cls.resolver = PublicSpaceAssetResolver(
            cls.asset_map,
            library_root=STATIC_ROOT,
        )

    def test_direct_map_entry_resolves(self):
        resolved = self.resolver.resolve("street_light")
        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(resolved.requested_name, "street_light")
        self.assertEqual(resolved.resolved_name, "street_light")
        self.assertEqual(resolved.source, "direct")
        self.assertTrue(resolved.path.is_file())

    def test_guard_rail_substitutes_bollard(self):
        resolved = self.resolver.resolve("guard_rail")
        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(resolved.requested_name, "guard_rail")
        self.assertEqual(resolved.resolved_name, "bollard")
        self.assertIn(resolved.source, {"substitute", "category", "direct"})
        self.assertTrue(resolved.path.is_file())

    def test_sculpture_substitutes_vegetation_asset(self):
        resolved = self.resolver.resolve("sculpture")
        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(resolved.requested_name, "sculpture")
        self.assertIn(
            resolved.resolved_name,
            {"tree_pool", "flower_box", "grass_patch"},
        )
        self.assertTrue(resolved.path.is_file())

    def test_missing_primary_uses_same_category_when_map_path_broken(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            public_space = root / "public_space"
            (public_space / "trash_bin").mkdir(parents=True)
            trash_usd = public_space / "trash_bin" / "default.usd"
            trash_usd.write_text("", encoding="utf-8")

            broken_map = {
                "street_light": str(root / "missing" / "street_light.usd"),
                "trash_bin": str(trash_usd),
            }
            resolver = PublicSpaceAssetResolver(broken_map, library_root=root)
            resolved = resolver.resolve("street_light")
            self.assertIsNotNone(resolved)
            assert resolved is not None
            self.assertEqual(resolved.resolved_name, "trash_bin")
            self.assertEqual(resolved.source, "category")

    def test_extra_usd_used_when_category_has_no_mapped_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            extra_dir = root / "public_space" / "_extras" / "traffic_infrastructure"
            extra_dir.mkdir(parents=True)
            extra_usd = extra_dir / "crashbarrel_01.usd"
            extra_usd.write_text("", encoding="utf-8")

            resolver = PublicSpaceAssetResolver({}, library_root=root)
            resolved = resolver.resolve("guard_rail")
            self.assertIsNotNone(resolved)
            assert resolved is not None
            self.assertEqual(resolved.source, "extra")
            self.assertEqual(resolved.path.name, "crashbarrel_01.usd")

    def test_load_asset_name_map_relocates_and_resolver_still_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            current_root = Path(tmp) / "static"
            current_root.mkdir()
            target = current_root / "public_space" / "bollard" / "default.usd"
            target.parent.mkdir(parents=True)
            target.write_text("", encoding="utf-8")

            map_path = current_root / "asset_name_map.json"
            map_path.write_text(
                json.dumps(
                    {
                        "schema_version": "simworld.asset_name_map.v1",
                        "library_root": "/old/root/static",
                        "assets": {
                            "bollard": "/old/root/static/public_space/bollard/default.usd",
                        },
                    }
                ),
                encoding="utf-8",
            )
            asset_map = load_asset_name_map(map_path)
            resolver = PublicSpaceAssetResolver(asset_map, library_root=current_root)
            resolved = resolver.resolve("guard_rail")
            self.assertIsNotNone(resolved)
            assert resolved is not None
            self.assertEqual(resolved.resolved_name, "bollard")


if __name__ == "__main__":
    unittest.main()
