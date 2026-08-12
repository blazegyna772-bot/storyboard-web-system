from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from server.smoke_demo.service import EPISODE_ID, SMOKE_PROJECT_NAME, create_smoke_demo
from server.storage.json_io import read_json


class SmokeDemoTests(unittest.TestCase):
    def test_create_complete_demo_without_external_media_provider(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)

            result = create_smoke_demo(root, include_test_videos=False)
            base = root / SMOKE_PROJECT_NAME

            self.assertTrue(result["created"])
            self.assertEqual(result["panelCount"], 6)
            self.assertTrue((base / "artifacts" / "script_check" / "result.json").is_file())
            self.assertTrue((base / "artifacts" / "episode_assets" / f"{EPISODE_ID}.json").is_file())
            self.assertTrue((base / "artifacts" / "episode_context" / f"{EPISODE_ID}.json").is_file())
            self.assertTrue((base / "artifacts" / "generation_packages" / f"{EPISODE_ID}.json").is_file())
            self.assertTrue((base / "artifacts" / "dialogue" / f"{EPISODE_ID}.json").is_file())
            self.assertTrue((base / "artifacts" / "delivery" / f"{EPISODE_ID}.edit-manifest.json").is_file())

            document = read_json(base / "artifacts" / "episode_panels" / f"{EPISODE_ID}.json", {})
            self.assertEqual(len(document["panels"]), 6)
            self.assertEqual(document["panels"][0]["sceneId"], "SC01")
            self.assertEqual(document["panels"][0]["sourceSceneId"], "1-1")
            for panel in document["panels"]:
                self.assertTrue(panel["storyboardText"])
                self.assertTrue(panel["imagePrompt"])
                self.assertTrue(panel["videoPrompt"])

            package = read_json(base / "artifacts" / "generation_packages" / f"{EPISODE_ID}.json", {})
            self.assertTrue(package["items"][0]["assetRefs"])
            self.assertEqual(package["items"][0]["sourceSceneId"], "1-1")

    def test_existing_demo_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            create_smoke_demo(root, include_test_videos=False)
            marker = root / SMOKE_PROJECT_NAME / "user-marker.txt"
            marker.write_text("keep", encoding="utf-8")

            result = create_smoke_demo(root, include_test_videos=False)

            self.assertFalse(result["created"])
            self.assertEqual(marker.read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
