from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from server.episode_panels.service import episode_panels_path
from server.jianying_export.service import export_jianying_draft, preview_jianying_export
from server.storage.json_io import write_json


class JianyingExportTests(unittest.TestCase):
    def test_preview_blocks_existing_target_and_missing_media(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            output = base / "drafts"
            (output / "EP01").mkdir(parents=True)
            write_json(episode_panels_path(base, "EP01"), {
                "schemaVersion": "episode-panels/v1",
                "episodeId": "EP01",
                "panels": [{"panelId": "P01", "estimatedSeconds": 5, "media": {"videos": [{"mediaId": "V1", "path": "media/missing.mp4", "durationUs": 5_000_000, "createdAt": "1"}]}}],
            })
            with patch("server.jianying_export.service.get_project_base", return_value=base), patch("server.delivery.service.get_project_base", return_value=base):
                preview = preview_jianying_export(base, "PRJ", "EP01", str(output), "EP01")
            self.assertFalse(preview["ready"])
            self.assertEqual(len(preview["missingMedia"]), 1)
            self.assertTrue(any("已经存在" in item for item in preview["blockers"]))

    @unittest.skipUnless(shutil.which("ffmpeg") and __import__("importlib").util.find_spec("pyJianYingDraft"), "requires ffmpeg and pyJianYingDraft")
    def test_real_draft_contains_parallel_tracks_for_panel_history(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            media_dir = base / "media" / "panels" / "EP01" / "P01" / "video"
            media_dir.mkdir(parents=True)
            first = media_dir / "v1.mp4"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=32x32:d=1", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-y", str(first)], check=True)
            second = media_dir / "v2.mp4"
            shutil.copy2(first, second)
            write_json(episode_panels_path(base, "EP01"), {
                "schemaVersion": "episode-panels/v1",
                "episodeId": "EP01",
                "panels": [{"panelId": "P01", "estimatedSeconds": 1, "media": {"videos": [
                    {"mediaId": "V1", "path": first.relative_to(base).as_posix(), "durationUs": 1_000_000, "createdAt": "1"},
                    {"mediaId": "V2", "path": second.relative_to(base).as_posix(), "durationUs": 1_000_000, "createdAt": "2"},
                ]}}],
            })
            output = base / "drafts"
            with patch("server.jianying_export.service.get_project_base", return_value=base), patch("server.delivery.service.get_project_base", return_value=base):
                result = export_jianying_draft(base, "PRJ", "EP01", str(output), "EP01", 1920, 1080, 30)
            content = json.loads(Path(result["contentPath"]).read_text(encoding="utf-8"))
            video_tracks = [track for track in content["tracks"] if track["type"] == "video"]
            self.assertEqual(len(video_tracks), 2)
            self.assertEqual({track["segments"][0]["target_timerange"]["start"] for track in video_tracks}, {0})
            self.assertEqual(result["copiedMediaCount"], 2)


if __name__ == "__main__":
    unittest.main()
