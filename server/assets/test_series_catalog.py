from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from server.assets.series_catalog import flatten_series_asset_catalog, read_series_asset_catalog, save_series_asset_catalog
from server.storage.json_io import read_json, write_json


def sample_catalog() -> dict:
    return {
        "schema_version": "0.1",
        "project_id": "P1",
        "source_history": [],
        "assets": {
            "characters": [{
                "asset_id": "CHAR-01",
                "name": "团团",
                "aliases": ["小郡主"],
                "basic_description": "五岁幼女",
                "sources": [],
                "versions": [{
                    "version_id": "CHAR-01-V01",
                    "name": "乡野版",
                    "brief_description": "粗布旧衣",
                    "design_description": "真实幼童比例",
                    "version_trigger": "EP01 起",
                    "sources": [],
                }],
            }],
            "scenes": [],
            "props": [],
        },
        "confirmation": {"status": "confirmed", "confirmed_at": "2026-08-12T00:00:00Z"},
    }


class SeriesAssetCatalogTests(unittest.TestCase):
    def test_reads_and_saves_content_without_changing_stable_ids(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            write_json(base / "artifacts" / "series" / "asset-catalog.json", sample_catalog())
            write_json(base / "artifacts" / "series" / "asset-catalog.meta.json", {"runId": "R1"})
            with patch("server.assets.series_catalog.get_project_base", return_value=base):
                initial = read_series_asset_catalog(base, "P1")
                assets = initial["assets"]
                assets["characters"][0]["name"] = "团团郡主"
                assets["characters"][0]["versions"][0]["reference_images"] = [
                    {"id": "IMG-1", "label": "正面", "url": "/api/assets/example.png", "path": "assets/example.png"}
                ]
                saved = save_series_asset_catalog(base, "P1", assets, 0, "修正名称并导入参考图")

            self.assertEqual(saved["revision"], 1)
            self.assertEqual(saved["assets"]["characters"][0]["asset_id"], "CHAR-01")
            self.assertEqual(saved["assets"]["characters"][0]["name"], "团团郡主")
            meta = read_json(base / "artifacts" / "series" / "asset-catalog.meta.json", {})
            self.assertEqual(meta["manualRevisions"][0]["changedRefs"], ["characters/CHAR-01"])

    def test_rejects_deleting_existing_version_and_stale_revision(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            write_json(base / "artifacts" / "series" / "asset-catalog.json", sample_catalog())
            write_json(base / "artifacts" / "series" / "asset-catalog.meta.json", {"manualRevisionCount": 1})
            with patch("server.assets.series_catalog.get_project_base", return_value=base):
                initial = read_series_asset_catalog(base, "P1")
                with self.assertRaisesRegex(ValueError, "已被其他修改"):
                    save_series_asset_catalog(base, "P1", initial["assets"], 0, "过期保存")
                initial["assets"]["characters"][0]["versions"] = []
                with self.assertRaisesRegex(ValueError, "至少需要一个版本"):
                    save_series_asset_catalog(base, "P1", initial["assets"], 1, "删除版本")

    def test_flattens_formal_catalog_for_episode_compilation(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            catalog = sample_catalog()
            version = catalog["assets"]["characters"][0]["versions"][0]
            version["selected_reference_image"] = "/api/projects/P1/assets/files/candidates/characters/ref.png"
            write_json(base / "artifacts" / "series" / "asset-catalog.json", catalog)
            rows = flatten_series_asset_catalog(base)
            self.assertEqual(rows[0]["assetId"], "CHAR-01")
            self.assertEqual(rows[0]["versionId"], "CHAR-01-V01")
            self.assertEqual(rows[0]["referenceImage"], version["selected_reference_image"])


if __name__ == "__main__":
    unittest.main()
