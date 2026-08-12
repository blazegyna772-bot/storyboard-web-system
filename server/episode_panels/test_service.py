from __future__ import annotations

import unittest

from server.episode_panels.service import normalize_panel_prompt_output, panel_assets, source_scene_id, validate_panel_document


class EpisodePanelValidationTests(unittest.TestCase):
    def test_panel_is_a_duration_bounded_container_not_a_shot(self):
        document = {
            "panels": [{
                "panelId": "EP01-SC01-VB001",
                "paperwork": "同一容器内可以包含建立镜头、人物反应和对白近景。",
                "estimatedSeconds": 15,
            }],
        }
        validate_panel_document(document)

    def test_duplicate_id_and_invalid_duration_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "时长"):
            validate_panel_document({"panels": [{"panelId": "P1", "paperwork": "正文", "estimatedSeconds": 16}]})
        with self.assertRaisesRegex(ValueError, "重复"):
            validate_panel_document({"panels": [
                {"panelId": "P1", "paperwork": "正文一", "estimatedSeconds": 8},
                {"panelId": "P1", "paperwork": "正文二", "estimatedSeconds": 8},
            ]})

    def test_prompt_compilation_requires_three_outputs_from_same_run(self):
        output = normalize_panel_prompt_output({
            "storyboard_text": "0-3秒，中景建立；3-8秒，近景承载台词。",
            "image_prompt": "竖屏双格故事板，中景与近景连续构图。",
            "video_prompt": "0-3秒建立空间，3-8秒完成台词与反应。",
        })
        self.assertEqual(output["image_prompt"], "竖屏双格故事板，中景与近景连续构图。")
        with self.assertRaisesRegex(ValueError, "video_prompt"):
            normalize_panel_prompt_output({"storyboard_text": "有", "image_prompt": "有"})

    def test_panel_assets_resolve_from_formal_episode_snapshot(self):
        snapshot = {"assets": {
            "characters": [
                {"assetId": "CHAR-1", "versionId": "V1", "displayName": "团团", "scopes": ["SC01"]},
                {"assetId": "CHAR-1", "versionId": "V2", "displayName": "团团", "scopes": ["SC01"]},
                {"assetId": "CHAR-2", "versionId": "V1", "displayName": "王妃", "scopes": ["SC02"]},
            ],
            "scenes": [],
            "props": [],
        }}
        resolved = panel_assets({"sceneId": "SC01", "assetRefs": []}, snapshot)
        self.assertEqual([(row["assetId"], row["versionId"]) for row in resolved], [("CHAR-1", "V1"), ("CHAR-1", "V2")])
        explicit = panel_assets({"sceneId": "SC01", "assetRefs": [{"asset_id": "CHAR-2"}]}, snapshot)
        self.assertEqual([row["assetId"] for row in explicit], ["CHAR-2"])
        exact_version = panel_assets({"sceneId": "SC01", "assetRefs": [{"kind": "characters", "assetId": "CHAR-1", "versionId": "V2"}]}, snapshot)
        self.assertEqual([(row["assetId"], row["versionId"]) for row in exact_version], [("CHAR-1", "V2")])
        manual_empty = panel_assets({"sceneId": "SC01", "assetRefMode": "manual", "assetRefs": []}, snapshot)
        self.assertEqual(manual_empty, [])

    def test_panel_asset_reference_mode_is_validated(self):
        with self.assertRaisesRegex(ValueError, "资产引用模式"):
            validate_panel_document({"panels": [{"panelId": "P1", "paperwork": "正文", "estimatedSeconds": 8, "assetRefMode": "guess"}]})

    def test_panel_keeps_stable_scene_id_and_matches_assets_by_script_scene_id(self):
        self.assertEqual(source_scene_id("1-2  茅草屋 日 内", "SC02"), "1-2")
        snapshot = {"assets": {"characters": [{"assetId": "A", "versionId": "V1", "scopes": ["1-2"]}], "scenes": [], "props": []}}
        resolved = panel_assets({"sceneId": "SC02", "sourceSceneId": "1-2", "assetRefMode": "auto", "assetRefs": []}, snapshot)
        self.assertEqual([row["assetId"] for row in resolved], ["A"])


if __name__ == "__main__":
    unittest.main()
