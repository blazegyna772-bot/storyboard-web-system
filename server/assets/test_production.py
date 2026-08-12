from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from server.assets.production import (
    compile_episode_asset_snapshot,
    read_asset_production_slice,
    save_asset_production_documents,
    suggest_episode_asset_usage,
)
from server.storage.json_io import read_json, write_json


EPISODES = [
    {
        "episodeId": "EP01",
        "title": "第一集",
        "text": "第一集\n1-1 后山树林 日 外\n人物：团团\n1-2 茅草屋 日 内\n人物：团团",
    },
    {
        "episodeId": "EP02",
        "title": "第二集",
        "text": "第二集\n2-1 后山树林 日 外\n人物：团团",
    },
]


class AssetProductionTests(unittest.TestCase):
    def test_saves_usage_and_states_then_compiles_episode_snapshot(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            write_json(base / "true_sources" / "characters.json", [
                {
                    "id": "CHAR-TT_v01",
                    "asset_id": "CHAR-TT",
                    "version_id": "CHAR-TT_v01",
                    "name": "团团",
                    "base_name": "团团",
                    "version_name": "村居版",
                    "description": "朴素村居衣着",
                    "selected_image": "assets/selected/characters/团团.png",
                }
            ])
            write_json(base / "true_sources" / "scenes.json", [])
            write_json(base / "true_sources" / "props.json", [])

            assignments = [
                {
                    "assignmentId": "USE-1",
                    "episodeId": "EP02",
                    "sceneId": "2-1",
                    "kind": "characters",
                    "assetId": "CHAR-TT",
                    "versionId": "CHAR-TT_v01",
                    "source": "manual",
                    "note": "本集继续使用村居版",
                }
            ]
            events = [
                {
                    "eventId": "STATE-1",
                    "episodeId": "EP01",
                    "sceneId": "1-2",
                    "kind": "characters",
                    "assetId": "CHAR-TT",
                    "versionId": "CHAR-TT_v01",
                    "intrinsicState": "右膝擦伤",
                    "relationState": "回到茅草屋",
                    "source": "screenplay",
                    "note": "跨集继承",
                }
            ]

            with patch("server.assets.production.get_project_base", return_value=base), patch(
                "server.assets.production.read_checked_episode_texts", return_value=EPISODES
            ):
                saved = save_asset_production_documents(base, "P1", assignments, events, "EP02")
                snapshot = compile_episode_asset_snapshot(base, "P1", "EP02")
                reloaded = read_asset_production_slice(base, "P1", "EP02")

            self.assertEqual(saved["projection"]["assets"]["characters"][0]["versionId"], "CHAR-TT_v01")
            self.assertEqual(snapshot["assets"]["characters"][0]["initialState"]["intrinsicState"], "右膝擦伤")
            self.assertEqual(snapshot["assets"]["characters"][0]["scopes"], ["2-1"])
            self.assertTrue(reloaded["snapshot"]["exists"])
            self.assertFalse(reloaded["snapshot"]["stale"])
            self.assertEqual(reloaded["snapshotProjection"]["episodeId"], "EP02")
            self.assertEqual(read_json(base / "asset_usage.json", {})["schemaVersion"], "asset-usage/v1")

    def test_rejects_assignment_to_unknown_version(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            for kind in ("characters", "scenes", "props"):
                write_json(base / "true_sources" / f"{kind}.json", [])
            with patch("server.assets.production.get_project_base", return_value=base), patch(
                "server.assets.production.read_checked_episode_texts", return_value=EPISODES
            ):
                with self.assertRaisesRegex(ValueError, "不存在的资产版本"):
                    save_asset_production_documents(base, "P1", [
                        {
                            "episodeId": "EP01",
                            "sceneId": "1-1",
                            "kind": "characters",
                            "assetId": "MISSING",
                            "versionId": "MISSING-V1",
                        }
                    ], [], "EP01")

    def test_marks_snapshot_stale_after_usage_change(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            write_json(base / "true_sources" / "characters.json", [
                {"id": "CHAR-TT_v01", "asset_id": "CHAR-TT", "version_id": "CHAR-TT_v01", "name": "团团"}
            ])
            write_json(base / "true_sources" / "scenes.json", [])
            write_json(base / "true_sources" / "props.json", [])
            assignment = {
                "assignmentId": "USE-1",
                "episodeId": "EP01",
                "sceneId": "1-1",
                "kind": "characters",
                "assetId": "CHAR-TT",
                "versionId": "CHAR-TT_v01",
            }
            with patch("server.assets.production.get_project_base", return_value=base), patch(
                "server.assets.production.read_checked_episode_texts", return_value=EPISODES
            ):
                save_asset_production_documents(base, "P1", [assignment], [], "EP01")
                compile_episode_asset_snapshot(base, "P1", "EP01")
                changed = {**assignment, "note": "人工修正备注"}
                save_asset_production_documents(base, "P1", [changed], [], "EP01")
                result = read_asset_production_slice(base, "P1", "EP01")
            self.assertTrue(result["snapshot"]["stale"])
            self.assertEqual(result["projection"]["assets"]["characters"][0]["notes"], ["人工修正备注"])
            self.assertEqual(result["snapshotProjection"]["assets"]["characters"][0]["notes"], [])

    def test_suggests_exact_script_matches_and_reports_version_conflicts(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            write_json(base / "true_sources" / "characters.json", [
                {
                    "id": "CHAR-TT_v01",
                    "asset_id": "CHAR-TT",
                    "version_id": "CHAR-TT_v01",
                    "name": "团团",
                    "base_name": "团团",
                    "version_name": "村居版",
                },
                {
                    "id": "CHAR-TT_v02",
                    "asset_id": "CHAR-TT",
                    "version_id": "CHAR-TT_v02",
                    "name": "团团",
                    "base_name": "团团",
                    "version_name": "郡主版",
                },
                {
                    "id": "CHAR-LR_v01",
                    "asset_id": "CHAR-LR",
                    "version_id": "CHAR-LR_v01",
                    "name": "灵儿",
                    "aliases": ["灵儿姐姐"],
                },
                {
                    "id": "CHAR-YEYE_v01",
                    "asset_id": "CHAR-YEYE",
                    "version_id": "CHAR-YEYE_v01",
                    "name": "爷爷",
                },
            ])
            write_json(base / "true_sources" / "scenes.json", [])
            write_json(base / "true_sources" / "props.json", [
                {"id": "PROP-XL_v01", "asset_id": "PROP-XL", "version_id": "PROP-XL_v01", "name": "千年雪莲"}
            ])
            suggestion_episodes = [{
                "episodeId": "EP01",
                "title": "第一集",
                "text": "第一集\n1-1 后山树林 日 外\n人物：团团、灵儿\n团团：我要把雪莲带回去救爷爷。\n△灵儿姐姐指向千年雪莲。",
            }]
            with patch("server.assets.production.get_project_base", return_value=base), patch(
                "server.assets.production.read_checked_episode_texts", return_value=suggestion_episodes
            ):
                result = suggest_episode_asset_usage(base, "P1", "EP01")

            suggested = {(row["kind"], row["assetId"], row["sceneId"]) for row in result["suggestions"]}
            self.assertIn(("characters", "CHAR-LR", "1-1"), suggested)
            self.assertIn(("props", "PROP-XL", "1-1"), suggested)
            self.assertNotIn(("characters", "CHAR-YEYE", "1-1"), suggested)
            self.assertEqual(result["conflicts"][0]["assetId"], "CHAR-TT")
            self.assertEqual(len(result["conflicts"][0]["candidateVersions"]), 2)

    def test_orders_multiple_state_changes_inside_one_scene(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            write_json(base / "true_sources" / "characters.json", [
                {"id": "CHAR-TT_v01", "asset_id": "CHAR-TT", "version_id": "CHAR-TT_v01", "name": "团团"}
            ])
            write_json(base / "true_sources" / "scenes.json", [])
            write_json(base / "true_sources" / "props.json", [])
            assignment = {
                "episodeId": "EP01", "sceneId": "1-1", "kind": "characters",
                "assetId": "CHAR-TT", "versionId": "CHAR-TT_v01",
            }
            events = [
                {
                    "eventId": "STATE-2", "episodeId": "EP01", "sceneId": "1-1", "kind": "characters",
                    "assetId": "CHAR-TT", "versionId": "CHAR-TT_v01", "intrinsicState": "伤口愈合",
                    "sequence": 20, "sourceQuote": "伤口逐渐愈合",
                },
                {
                    "eventId": "STATE-1", "episodeId": "EP01", "sceneId": "1-1", "kind": "characters",
                    "assetId": "CHAR-TT", "versionId": "CHAR-TT_v01", "intrinsicState": "右膝擦伤",
                    "sequence": 10, "sourceQuote": "膝盖蹭破皮",
                },
            ]
            with patch("server.assets.production.get_project_base", return_value=base), patch(
                "server.assets.production.read_checked_episode_texts", return_value=EPISODES
            ):
                save_asset_production_documents(base, "P1", [assignment], events, "EP01")
                snapshot = compile_episode_asset_snapshot(base, "P1", "EP01")

            ordered = snapshot["assets"]["characters"][0]["stateEvents"]
            self.assertEqual([row["sequence"] for row in ordered], [10, 20])
            self.assertEqual(ordered[0]["sourceQuote"], "膝盖蹭破皮")


if __name__ == "__main__":
    unittest.main()
