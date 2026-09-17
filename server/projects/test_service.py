from __future__ import annotations

import unittest
import tempfile
import json
import hashlib
from pathlib import Path

from server.projects.models import StoryboardProject
from server.projects.service import build_project_stats, create_project_record, read_project_by_folder, summarize_project, write_project
from server.storage.json_io import read_json, write_json


class ProjectSummaryTests(unittest.TestCase):
    def test_new_project_requires_supported_visual_standard(self):
        with self.assertRaisesRegex(ValueError, "视觉制式"):
            create_project_record("测试项目", {})

        project = create_project_record("测试项目", {"visualStandard": "3d_guoman"})
        self.assertEqual(project.options["visualStandard"], "3d_guoman")

    def test_project_options_keep_only_confirmed_project_settings(self):
        project = create_project_record("测试项目", {
            "contentLanguage": "en-US",
            "contentType": "电影",
            "aspectRatio": "2.39:1",
            "visualStandard": "live_action",
            "genreProfile": "旧题材占位",
            "directorProfile": "旧导演占位",
            "targetShotSeconds": 8,
            "scriptPreparationMode": "production_ready",
        })

        self.assertEqual(project.options, {
            "aspectRatio": "2.39:1",
            "contentType": "电影",
            "contentLanguage": "en-US",
            "visualStandard": "live_action",
        })

    def test_legacy_mid_length_content_type_is_normalized(self):
        project = create_project_record("测试项目", {
            "contentType": "中剧",
            "visualStandard": "3d_guoman",
        })

        self.assertEqual(project.options["contentType"], "剧集")

    def test_existing_project_may_omit_visual_standard_but_invalid_value_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            legacy = StoryboardProject(projectId="LEGACY", name="旧项目", updatedAt="2026-01-01T00:00:00Z")
            write_project(root, legacy)
            legacy.options["visualStandard"] = "unknown"

            with self.assertRaisesRegex(ValueError, "视觉制式无效"):
                write_project(root, legacy)

    def test_project_stats_prefers_formal_series_asset_catalog(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            write_json(base / "true_sources" / "characters.json", [{"asset_id": "OLD-01"}])
            write_json(base / "artifacts" / "series" / "asset-catalog.json", {
                "assets": {
                    "characters": [{"asset_id": "CHAR-01"}, {"asset_id": "CHAR-02"}],
                    "scenes": [{"asset_id": "SCENE-01"}],
                    "props": [],
                }
            })

            stats = build_project_stats(base)

            self.assertEqual(stats["assetCount"], 3)

    def test_project_stats_count_asset_subjects_instead_of_versions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            write_json(base / "true_sources" / "characters.json", [
                {"id": "CHAR-A_v01", "asset_id": "CHAR-A", "version_id": "CHAR-A_v01"},
                {"id": "CHAR-A_v02", "asset_id": "CHAR-A", "version_id": "CHAR-A_v02"},
                {"id": "CHAR-B_v01", "asset_id": "CHAR-B", "version_id": "CHAR-B_v01"},
            ])

            stats = build_project_stats(base)

            self.assertEqual(stats["assetCount"], 2)

    def test_project_stats_prefer_formal_episode_panels_and_report_per_episode(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            (base / "input" / "episodes").mkdir(parents=True)
            (base / "input" / "episodes" / "EP01.txt").write_text("第一集", encoding="utf-8")
            write_json(base / "artifacts" / "story_workflow" / "storyboard_design" / "EP01_SC01.json", {
                "video_blocks": [{"block_id": "VB01"}],
            })
            write_json(base / "artifacts" / "episode_panels" / "EP01.json", {
                "panels": [{"panelId": "P01"}, {"panelId": "P02"}],
            })

            stats = build_project_stats(base)

            self.assertEqual(stats["shotCount"], 2)
            self.assertEqual(stats["episodePanelCounts"], {"EP01": 2})

    def test_summary_excludes_heavy_fields_and_keeps_counts(self):
        project = StoryboardProject(
            projectId="PRJ-1",
            name="测试项目",
            updatedAt="2026-07-25T00:00:00+08:00",
            script="剧本文本",
            analysis={
                "totalCharacters": 4,
                "episodes": [
                    {"assets": [{"assetId": "A1"}], "shots": [{"shotId": "S1"}, {"shotId": "S2"}]},
                    {"assets": [], "shots": [{"shotId": "S3"}]},
                ],
            },
            stats={"episodeCount": 2, "assetCount": 1, "shotCount": 3, "totalCharacters": 4},
        )

        summary = summarize_project(project)

        self.assertNotIn("script", summary)
        self.assertNotIn("analysis", summary)
        self.assertEqual(
            summary["stats"],
            {"episodeCount": 2, "assetCount": 1, "shotCount": 3, "totalCharacters": 4},
        )

    def test_project_file_excludes_transient_analysis(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            project = StoryboardProject(
                projectId="PRJ-2",
                name="存储边界测试",
                folderName="storage-boundary",
                updatedAt="2026-07-25T00:00:00+08:00",
                script="第1集\n正文",
                analysis={
                    "totalCharacters": 7,
                    "episodes": [
                        {
                            "episodeId": "EP01",
                            "sourceText": "第1集\n正文",
                            "assets": [{"assetId": "legacy"}],
                            "shots": [{"shotId": "legacy"}],
                            "prompts": [{"promptId": "legacy"}],
                        }
                    ],
                },
            )

            write_project(root, project)
            manifest = read_json(root / "storage-boundary" / "project.json", {})
            loaded = read_project_by_folder(root, "storage-boundary", include_script=True)

            self.assertNotIn("analysis", manifest)
            self.assertNotIn("script", manifest)
            self.assertEqual(manifest["storageVersion"], 2)
            self.assertEqual(manifest["stats"]["episodeCount"], 1)
            self.assertEqual(manifest["stats"]["totalCharacters"], 6)
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.script, "第1集\n正文")
            self.assertEqual(len(loaded.analysis["episodes"]), 1)
            self.assertEqual(loaded.analysis["episodes"][0]["episodeId"], "EP01")
            self.assertEqual(loaded.analysis["episodes"][0]["sourceText"], "第1集\n正文")

    def test_loaded_multi_episode_project_can_be_saved_without_collapsing_boundaries(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            project = StoryboardProject(
                projectId="PRJ-ROUNDTRIP",
                name="分集往返",
                folderName="roundtrip",
                updatedAt="2026-07-25T00:00:00+08:00",
                options={"aspectRatio": "9:16"},
                analysis={
                    "episodes": [
                        {"episodeId": "EP01", "sourceText": "第一集\n正文一"},
                        {"episodeId": "EP02", "sourceText": "第二集\n正文二"},
                    ],
                },
            )

            write_project(root, project)
            loaded = read_project_by_folder(root, "roundtrip", include_script=True)
            self.assertIsNotNone(loaded)
            loaded.options["aspectRatio"] = "16:9"
            write_project(root, loaded)

            stored = sorted((root / "roundtrip" / "input" / "episodes").glob("*.txt"))
            self.assertEqual([path.name for path in stored], ["EP01.txt", "EP02.txt"])
            self.assertEqual(stored[0].read_text(encoding="utf-8"), "第一集\n正文一")
            self.assertEqual(stored[1].read_text(encoding="utf-8"), "第二集\n正文二")

    def test_source_change_removes_previous_checked_truth(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            project = StoryboardProject(
                projectId="PRJ-INVALIDATE",
                name="真源失效",
                folderName="truth-invalidation",
                updatedAt="2026-07-25T00:00:00+08:00",
                analysis={"episodes": [
                    {"episodeId": "EP01", "sourceText": "第1集\n正文一"},
                    {"episodeId": "EP02", "sourceText": "第2集\n正文二"},
                ]},
            )
            write_project(root, project)
            checked_dir = root / "truth-invalidation" / "artifacts" / "script_check"
            (checked_dir / "episodes").mkdir(parents=True)
            (checked_dir / "episodes" / "EP01.txt").write_text("旧正式第一集", encoding="utf-8")
            (checked_dir / "episodes" / "EP02.txt").write_text("旧正式第二集", encoding="utf-8")
            write_json(checked_dir / "result.json", {"episodes": []})

            project.analysis["episodes"].append({"episodeId": "EP03", "sourceText": "第3集\n正文三"})
            write_project(root, project)

            self.assertFalse((checked_dir / "result.json").exists())
            self.assertEqual(list((checked_dir / "episodes").glob("*.txt")), [])
            stored = sorted((root / "truth-invalidation" / "input" / "episodes").glob("*.txt"))
            self.assertEqual([path.name for path in stored], ["EP01.txt", "EP02.txt", "EP03.txt"])

    def test_incremental_append_preserves_existing_checked_episodes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            project = StoryboardProject(
                projectId="PRJ-INCREMENTAL",
                name="增量分集",
                folderName="incremental-episodes",
                updatedAt="2026-07-25T00:00:00+08:00",
                analysis={"episodes": [
                    {"episodeId": "EP01", "title": "第一集", "sourceText": "第1集\n正文一"},
                    {"episodeId": "EP02", "title": "第二集", "sourceText": "第2集\n正文二"},
                ]},
            )
            write_project(root, project)
            checked_dir = root / "incremental-episodes" / "artifacts" / "script_check"
            (checked_dir / "episodes").mkdir(parents=True)
            (checked_dir / "episodes" / "EP01.txt").write_text("第1集\n人工校检稿一", encoding="utf-8")
            (checked_dir / "episodes" / "EP02.txt").write_text("第2集\n人工校检稿二", encoding="utf-8")
            write_json(checked_dir / "result.json", {
                "status": "pass", "validationIssues": [], "sourceMode": "formatted", "checkPerformed": True,
                "promptId": "prompt-1", "savedAt": "2026-07-25T00:00:00+08:00", "episodes": [
                    {"episodeId": "EP01", "title": "第一集", "status": "pass", "changed": True,
                     "validationIssues": [], "llmError": "", "sourceHash": hashlib.sha256("第1集\n正文一".encode()).hexdigest(),
                     "manuallyEdited": True, "sourceMode": "formatted", "checkPerformed": True},
                    {"episodeId": "EP02", "title": "第二集", "status": "pass", "changed": True,
                     "validationIssues": [], "llmError": "", "sourceHash": hashlib.sha256("第2集\n正文二".encode()).hexdigest(),
                     "manuallyEdited": True, "sourceMode": "formatted", "checkPerformed": True},
                ],
            })

            project.analysis["episodes"].append({"episodeId": "EP03", "title": "第三集", "sourceText": "第3集\n正文三"})
            write_project(root, project, "incremental")

            self.assertEqual((checked_dir / "episodes" / "EP01.txt").read_text(encoding="utf-8"), "第1集\n人工校检稿一")
            self.assertEqual((checked_dir / "episodes" / "EP02.txt").read_text(encoding="utf-8"), "第2集\n人工校检稿二")
            self.assertEqual((checked_dir / "episodes" / "EP03.txt").read_text(encoding="utf-8"), "第3集\n正文三")
            metadata = read_json(checked_dir / "result.json", {})
            self.assertTrue(metadata["episodes"][0]["manuallyEdited"])
            self.assertTrue(metadata["episodes"][0]["checkPerformed"])
            self.assertFalse(metadata["episodes"][2]["checkPerformed"])
            self.assertEqual(metadata["episodes"][2]["sourceMode"], "original")

            project.analysis["episodes"] = project.analysis["episodes"][:2]
            write_project(root, project, "incremental")
            self.assertFalse((checked_dir / "episodes" / "EP03.txt").exists())
            self.assertEqual((checked_dir / "episodes" / "EP01.txt").read_text(encoding="utf-8"), "第1集\n人工校检稿一")

    def test_unchanged_source_keeps_checked_truth(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            project = StoryboardProject(
                projectId="PRJ-KEEP-TRUTH",
                name="保持真源",
                folderName="keep-truth",
                updatedAt="2026-07-25T00:00:00+08:00",
                analysis={"episodes": [{"episodeId": "EP01", "sourceText": "第1集\n正文"}]},
            )
            write_project(root, project)
            checked_dir = root / "keep-truth" / "artifacts" / "script_check"
            (checked_dir / "episodes").mkdir(parents=True)
            (checked_dir / "episodes" / "EP01.txt").write_text("正式第一集", encoding="utf-8")
            write_json(checked_dir / "result.json", {"episodes": []})

            project.options["aspectRatio"] = "16:9"
            write_project(root, project)

            self.assertTrue((checked_dir / "result.json").exists())
            self.assertEqual((checked_dir / "episodes" / "EP01.txt").read_text(encoding="utf-8"), "正式第一集")

    def test_project_settings_are_persisted_without_touching_checked_script(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            project = StoryboardProject(
                projectId="PRJ-SETTINGS",
                name="项目设置",
                folderName="project-settings",
                updatedAt="2026-07-25T00:00:00+08:00",
                options={
                    "contentLanguage": "zh-CN",
                    "contentType": "短剧",
                    "aspectRatio": "9:16",
                    "visualStandard": "3d_guoman",
                },
                analysis={"episodes": [{"episodeId": "EP01", "sourceText": "第1集\n正文"}]},
            )
            write_project(root, project)
            checked_dir = root / "project-settings" / "artifacts" / "script_check"
            (checked_dir / "episodes").mkdir(parents=True)
            (checked_dir / "episodes" / "EP01.txt").write_text("正式第一集", encoding="utf-8")
            write_json(checked_dir / "result.json", {"episodes": []})

            project.options.update({
                "contentLanguage": "en-US",
                "contentType": "电影",
                "aspectRatio": "2.39:1",
                "visualStandard": "live_action",
            })
            write_project(root, project)
            manifest = read_json(root / "project-settings" / "project.json", {})

            self.assertEqual(manifest["options"]["contentLanguage"], "en-US")
            self.assertEqual(manifest["options"]["contentType"], "电影")
            self.assertEqual(manifest["options"]["aspectRatio"], "2.39:1")
            self.assertEqual(manifest["options"]["visualStandard"], "live_action")
            self.assertTrue((checked_dir / "result.json").exists())

    def test_duplicate_episode_ids_are_rejected_before_storage(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            project = StoryboardProject(
                projectId="PRJ-DUPLICATE",
                name="重复分集",
                folderName="duplicate-episodes",
                updatedAt="2026-07-25T00:00:00+08:00",
                analysis={"episodes": [
                    {"episodeId": "EP01", "sourceText": "第1集\n正文一"},
                    {"episodeId": "EP01", "sourceText": "第1集\n正文二"},
                ]},
            )

            with self.assertRaisesRegex(ValueError, "分集编号重复"):
                write_project(root, project)

    def test_episode_files_drop_all_blank_lines_before_storage(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            project = StoryboardProject(
                projectId="PRJ-BLANK",
                name="空行清理",
                folderName="blank-lines",
                updatedAt="2026-07-25T00:00:00+08:00",
                script="第1集\n\n  \n1-1 【内 房间 日】\n\n张三：你好",
                analysis={
                    "episodes": [{
                        "episodeId": "EP01",
                        "sourceText": "第1集\n\n  \n1-1 【内 房间 日】\n\n张三：你好",
                    }],
                },
            )

            write_project(root, project)

            stored = (root / "blank-lines" / "input" / "episodes" / "EP01.txt").read_text(encoding="utf-8")
            self.assertEqual(stored, "第1集\n1-1 【内 房间 日】\n张三：你好")

    def test_legacy_manifest_migration_preserves_script_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            base = root / "legacy-project"
            base.mkdir()
            legacy_manifest = {
                "projectId": "PRJ-3",
                "name": "旧项目",
                "folderName": "legacy-project",
                "updatedAt": "2026-07-25T00:00:00+08:00",
                "options": {},
                "analysis": {
                    "totalCharacters": 6,
                    "episodes": [
                        {
                            "episodeId": "EP01",
                            "sourceText": "第1集\n正文",
                            "assets": [{"assetId": "legacy"}],
                            "shots": [{"shotId": "legacy"}],
                            "prompts": [{"promptId": "legacy"}],
                        }
                    ],
                },
            }
            (base / "project.json").write_text(json.dumps(legacy_manifest, ensure_ascii=False), encoding="utf-8")

            loaded = read_project_by_folder(root, "legacy-project", include_script=True)
            migrated = read_json(base / "project.json", {})

            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.script, "第1集\n正文")
            self.assertEqual((base / "input" / "episodes" / "EP01.txt").read_text(encoding="utf-8"), "第1集\n正文")
            self.assertNotIn("analysis", migrated)
            self.assertEqual(migrated["storageVersion"], 2)


if __name__ == "__main__":
    unittest.main()
