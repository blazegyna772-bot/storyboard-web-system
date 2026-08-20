from __future__ import annotations

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from server.agent_runtime.series_context_mcp import episode_batch, search_text, series_artifact, series_manifest
from server.storage.json_io import write_json


class SeriesContextMcpTests(unittest.TestCase):
    def test_only_reads_allowlisted_locked_context(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            episode_dir = root / "artifacts" / "script_check" / "episodes"
            episode_dir.mkdir(parents=True)
            (episode_dir / "EP01.txt").write_text("第1集\n1-1 【内 房间 日】\n△动作", encoding="utf-8")
            write_json(root / "artifacts" / "series" / "asset-catalog.json", {"characters": [{"asset_id": "CHAR-01"}]})
            write_json(root / "artifacts" / "series" / "continuity-sheet.json", {"scenes": []})
            write_json(root / "artifacts" / "series" / "revision-base.json", {"summary": "previous candidate"})
            with patch.dict(os.environ, {"STORYBOARD_AGENT_CONTEXT_ROOT": str(root), "STORYBOARD_AGENT_STAGE": "series-assets"}):
                manifest = series_manifest(root)
                scripts = episode_batch(root, {"episode_ids": ["EP01"]})
                assets = series_artifact(root, {"artifact": "asset-catalog"})
                continuity = series_artifact(root, {"artifact": "continuity-sheet"})
                revision = series_artifact(root, {"artifact": "revision-base"})
            self.assertEqual(manifest["episodeCount"], 1)
            self.assertEqual(scripts["episodes"][0]["episodeId"], "EP01")
            self.assertEqual(assets["value"]["characters"][0]["asset_id"], "CHAR-01")
            self.assertEqual(continuity["artifact"], "continuity-sheet")
            self.assertEqual(revision["value"]["summary"], "previous candidate")

    def test_rejects_non_episode_paths(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "artifacts" / "script_check" / "episodes").mkdir(parents=True)
            with self.assertRaises(ValueError):
                episode_batch(root, {"episode_ids": ["../secret"]})

    def test_manifest_hashes_raw_bytes_and_reports_formal_artifacts(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            episode = root / "artifacts" / "script_check" / "episodes" / "EP01.txt"
            episode.parent.mkdir(parents=True)
            episode.write_bytes("第1集\r\n1-1 【内 房间 日】\r\n△动作".encode("utf-8"))
            artifact = root / "artifacts" / "series" / "screenplay-analysis.json"
            write_json(artifact, {"summary": "confirmed"})

            manifest = series_manifest(root)
            locked = series_artifact(root, {"artifact": "screenplay-analysis"})

            import hashlib
            self.assertEqual(manifest["episodes"][0]["sha256"], hashlib.sha256(episode.read_bytes()).hexdigest())
            self.assertTrue(manifest["formalArtifacts"]["screenplay-analysis"])
            self.assertEqual(locked["value"]["summary"], "confirmed")

    def test_screenplay_manifest_exposes_only_episode_reading_index(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            episode = root / "artifacts" / "script_check" / "episodes" / "EP01.txt"
            episode.parent.mkdir(parents=True)
            episode.write_text("第1集\n正文", encoding="utf-8")
            write_json(root / "project.json", {
                "projectId": "P",
                "name": "不应进入专业输入的项目名",
                "options": {"visualStandard": "3d_guoman", "aspectRatio": "9:16"},
            })

            with patch.dict(os.environ, {"STORYBOARD_AGENT_CONTEXT_ROOT": str(root), "STORYBOARD_AGENT_STAGE": "series-screenplay"}):
                manifest = series_manifest(root)

            self.assertEqual(set(manifest), {"stage", "episodeCount", "episodes"})
            self.assertEqual(manifest["episodes"], [{
                "episodeId": "EP01",
                "sourceRef": "artifacts/script_check/episodes/EP01.txt",
            }])

    def test_rejects_unknown_artifact(self):
        with TemporaryDirectory() as temporary:
            with self.assertRaises(ValueError):
                series_artifact(Path(temporary), {"artifact": "unknown"})

    def test_targeted_search_returns_matching_lines_without_full_episode_payload(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            episode_dir = root / "artifacts" / "script_check" / "episodes"
            episode_dir.mkdir(parents=True)
            (episode_dir / "EP01.txt").write_text("第1集\n1-1 【内 房间 日】\n团团拿出玉佩", encoding="utf-8")
            (episode_dir / "EP02.txt").write_text("第2集\n2-1 【外 院落 日】\n没有相关内容", encoding="utf-8")

            result = search_text(root, {"queries": ["玉佩"], "episode_ids": []})

            self.assertEqual(result["queries"]["玉佩"][0]["episodeId"], "EP01")
            self.assertIn("团团拿出玉佩", result["queries"]["玉佩"][0]["text"])


if __name__ == "__main__":
    unittest.main()
