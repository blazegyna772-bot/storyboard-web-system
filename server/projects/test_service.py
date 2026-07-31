from __future__ import annotations

import unittest
import tempfile
import json
from pathlib import Path

from server.projects.models import StoryboardProject
from server.projects.service import build_project_stats, read_project_by_folder, summarize_project, write_project
from server.storage.json_io import read_json, write_json


class ProjectSummaryTests(unittest.TestCase):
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
            self.assertEqual(loaded.analysis["episodes"], [])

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
