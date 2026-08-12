from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from server.deployment_preview.service import build_deployment_preview_from_base
from server.script_check.service import source_hash
from server.storage.json_io import write_json


class DeploymentPreviewTests(unittest.TestCase):
    def test_compiles_episode_context_panels_assets_and_prompts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            self.write_checked_script(base)
            workflow = base / "artifacts" / "story_workflow"
            write_json(workflow / "story_map.json", {
                "series_narrative": "团团寻找身世并守护亲人。",
                "director_direction_analysis": "保持儿童视角与危机节奏。",
                "art_direction_analysis": "暖色生命力对抗黑气威胁。",
                "style_pack_guidance": "统一东方幻想短剧风格。",
                "chapter_map": [{
                    "chapter_id": "chapter_01",
                    "episode_range": "EP01-EP02",
                    "chapter_note": "团团的能力觉醒。",
                    "visual_note": "雪莲使用暖黄光。",
                }],
            })
            write_json(workflow / "chapter_summary" / "chapter_summary_01.json", {
                "chapter_id": "chapter_01",
                "episode_range": "EP01-EP02",
                "production_context": [{
                    "target": "团团",
                    "scope": "EP01-EP02",
                    "note": "保持村姑服和掌心伤口连续。",
                }],
            })
            write_json(workflow / "episode_summary" / "EP01.json", {
                "episode_summary": "团团寻找雪莲并遭遇狼王。",
            })
            write_json(workflow / "storyboard_design" / "EP01_SC01.json", {
                "episode_id": "EP01",
                "scene_id": "SC01",
                "video_blocks": [
                    {
                        "block_id": "VB001",
                        "source_text": "团团在树林寻找雪莲。",
                        "estimated_seconds": 8,
                        "end_state": "团团继续深入树林。",
                        "flow_overrides": {
                            "asset_refs": [{"asset_id": "CHAR-TT", "version_id": "CHAR-TT_v01", "name": "团团"}],
                        },
                    },
                    {
                        "block_id": "VB002",
                        "source_text": "狼王扑向团团。",
                        "estimated_seconds": 10,
                        "end_state": "狼王认出恩人。",
                        "flow_overrides": {"asset_refs": []},
                    },
                ],
            })
            write_json(workflow / "video_prompt" / "EP01_SC01.json", {
                "video_prompts": [{"block_id": "VB001", "prompt": "镜头跟随团团穿过树林。"}],
            })
            write_json(base / "true_sources" / "characters.json", [{
                "asset_id": "CHAR-TT",
                "version_id": "CHAR-TT_v01",
                "name": "团团",
                "brief_description": "幼童，村姑服。",
                "selected_image": "assets/selected/characters/团团.png",
            }])

            result = build_deployment_preview_from_base(base, "PRJ-1", "测试项目")
            episode = result["episodes"][0]

            self.assertEqual(result["mode"], "preview_only")
            self.assertEqual(len(episode["panels"]), 2)
            self.assertEqual(episode["chapters"][0]["end"], 2)
            self.assertFalse(episode["chapters"][0]["confirmed"])
            self.assertIn("保持村姑服", episode["storyPlot"]["content"])
            self.assertEqual(episode["assets"]["characters"][0]["versionId"], "CHAR-TT_v01")
            self.assertEqual(episode["panels"][0]["videoPrompt"], "镜头跟随团团穿过树林。")

    def test_only_includes_current_episode_context_and_discrete_scopes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            self.write_checked_script(base)
            workflow = base / "artifacts" / "story_workflow"
            write_json(workflow / "story_map.json", {
                "series_narrative": "全集定位",
                "chapter_map": [{"chapter_id": "chapter_01", "episode_range": "EP01、EP03", "chapter_note": "离散章节"}],
            })
            write_json(workflow / "chapter_summary" / "chapter_summary_01.json", {
                "chapter_id": "chapter_01",
                "episode_range": "EP01、EP03",
                "production_context": [
                    {"target": "团团", "scope": "EP01", "note": "第一集约束"},
                    {"target": "团团", "scope": "EP03", "note": "第三集约束"},
                ],
            })
            write_json(workflow / "storyboard_design" / "EP01_SC01.json", {
                "episode_id": "EP01", "scene_id": "SC01", "video_blocks": [{"block_id": "VB001", "source_text": "第一集文案"}],
            })

            result = build_deployment_preview_from_base(base, "PRJ-1", "测试项目")
            chapter_plot = result["episodes"][0]["chapters"][0]["plot"]

            self.assertIn("第一集约束", chapter_plot)
            self.assertNotIn("第三集约束", chapter_plot)

    def test_blocks_deployment_ranges_when_panels_are_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            self.write_checked_script(base)
            write_json(base / "artifacts" / "story_workflow" / "story_map.json", {
                "series_narrative": "全集定位",
                "chapter_map": [{"chapter_id": "chapter_01", "episode_range": "EP01", "chapter_note": "", "visual_note": ""}],
            })

            result = build_deployment_preview_from_base(base, "PRJ-1", "测试项目")
            episode = result["episodes"][0]

            self.assertEqual(episode["status"], "blocked")
            self.assertEqual(episode["chapters"], [])
            self.assertIn("panels_missing", {item["code"] for item in episode["blockers"]})

    def test_formal_generation_package_and_multitrack_manifest_override_legacy_preview(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            self.write_checked_script(base)
            write_json(base / "artifacts" / "episode_context" / "EP01.json", {
                "storyContextText": "已确认的本集正式上下文",
            })
            write_json(base / "artifacts" / "generation_packages" / "EP01.json", {
                "items": [{
                    "panelId": "EP01-SC01-VB001", "sequence": 1, "sceneId": "SC01", "sourceSceneId": "1-1",
                    "durationSeconds": 10, "paperwork": "正式 panel 文案", "imagePrompt": "正式图片提示词", "videoPrompt": "正式视频提示词",
                    "assetRefs": [{"kind": "characters", "assetId": "CHAR-TT", "versionId": "CHAR-TT-v01", "name": "团团"}],
                }],
            })
            write_json(base / "artifacts" / "episode_assets" / "EP01.json", {
                "assets": {"characters": [{"assetId": "CHAR-TT", "versionId": "CHAR-TT-v01", "name": "团团", "versionName": "村居版"}], "scenes": [], "props": []},
            })
            write_json(base / "artifacts" / "delivery" / "EP01.edit-manifest.json", {
                "timelineDurationUs": 10_000_000,
                "videoTracks": [
                    {"trackIndex": 0, "name": "主视频", "segments": [{"panelId": "EP01-SC01-VB001", "versionIndex": 1, "label": "第一版", "targetStartUs": 0, "targetDurationUs": 2_000_000}]},
                    {"trackIndex": 1, "name": "备选视频轨1", "segments": [{"panelId": "EP01-SC01-VB001", "versionIndex": 2, "label": "第二版", "targetStartUs": 0, "targetDurationUs": 2_000_000}]},
                ],
            })

            episode = build_deployment_preview_from_base(base, "PRJ-1", "测试项目")["episodes"][0]

            self.assertEqual(episode["panels"][0]["videoPrompt"], "正式视频提示词")
            self.assertEqual(episode["panels"][0]["sceneId"], "1-1")
            self.assertTrue(episode["storyPlot"]["confirmed"])
            self.assertEqual(episode["assets"]["characters"][0]["versionName"], "村居版")
            self.assertEqual(episode["delivery"]["videoTrackCount"], 2)
            self.assertEqual(episode["delivery"]["videoSegmentCount"], 2)

    @staticmethod
    def write_checked_script(base: Path) -> None:
        script = "第1集\n1-1 【外 后山树林 日】\n人物：团团"
        write_json(base / "artifacts" / "script_check" / "result.json", {
            "status": "pass",
            "sourceMode": "original",
            "checkPerformed": False,
            "episodes": [{
                "episodeId": "EP01",
                "title": "第1集",
                "status": "pass",
                "changed": False,
                "validationIssues": [],
                "llmError": "",
                "sourceHash": source_hash(script),
                "manuallyEdited": False,
            }],
        })
        source_path = base / "input" / "episodes" / "EP01.txt"
        source_path.parent.mkdir(parents=True, exist_ok=True)
        source_path.write_text(script, encoding="utf-8")
        checked_path = base / "artifacts" / "script_check" / "episodes" / "EP01.txt"
        checked_path.parent.mkdir(parents=True, exist_ok=True)
        checked_path.write_text(script, encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
