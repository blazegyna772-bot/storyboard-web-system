from __future__ import annotations

import unittest
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from server.episode_panels.service import episode_panels_path
from server.panel_media.service import generate_panel_storyboard_images, get_panel_media_path, store_panel_media, update_panel_media_metadata
from server.storage.json_io import write_json


class PanelMediaServiceTests(unittest.TestCase):
    def test_upload_appends_versions_without_replacing_history(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(episode_panels_path(base, "EP01"), {
                "schemaVersion": "episode-panels/v1",
                "episodeId": "EP01",
                "panels": [{
                    "panelId": "EP01-SC01-VB001",
                    "paperwork": "正文",
                    "estimatedSeconds": 8,
                    "media": {"images": [], "videos": [], "audio": []},
                }],
            })
            with patch("server.panel_media.service.get_project_base", return_value=base):
                first = store_panel_media(base, "P", "EP01", "EP01-SC01-VB001", "video", "first.mp4", "video/mp4", b"first")
                second = store_panel_media(base, "P", "EP01", "EP01-SC01-VB001", "video", "second.mp4", "video/mp4", b"second")
                videos = second["document"]["panels"][0]["media"]["videos"]
                self.assertEqual([row["label"] for row in videos], ["视频第1版", "视频第2版"])
                updated = update_panel_media_metadata(base, "P", "EP01", "EP01-SC01-VB001", first["item"]["mediaId"], "导演备选", "保留前半段")
                self.assertEqual(updated["panels"][0]["media"]["videos"][0]["note"], "保留前半段")

    def test_media_path_cannot_escape_project_media_directory(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            outside = base / "outside.mp4"
            outside.write_bytes(b"x")
            with patch("server.panel_media.service.get_project_base", return_value=base):
                with self.assertRaises(FileNotFoundError):
                    get_panel_media_path(base, "P", "outside.mp4")

    def test_generated_storyboard_image_is_appended_to_panel_history(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(episode_panels_path(base, "EP01"), {
                "schemaVersion": "episode-panels/v1",
                "episodeId": "EP01",
                "panels": [{
                    "panelId": "EP01-SC01-VB001",
                    "paperwork": "正文",
                    "imagePrompt": "雨夜城门",
                    "estimatedSeconds": 8,
                    "media": {"images": [], "videos": [], "audio": []},
                }],
            })
            generated = [{"bytes": b"\x89PNG\r\n\x1a\nimage", "mimeType": "image/png"}]
            with patch("server.panel_media.service.get_project_base", return_value=base), patch(
                "server.panel_media.service.generate_image_bytes", return_value=generated,
            ) as provider:
                result = asyncio.run(generate_panel_storyboard_images(base, "P", "EP01", "EP01-SC01-VB001"))
            provider.assert_awaited_once_with("雨夜城门")
            image = result["document"]["panels"][0]["media"]["images"][0]
            self.assertEqual(image["role"], "storyboard")
            self.assertEqual(image["source"], "generated")
            self.assertTrue((base / image["path"]).is_file())


if __name__ == "__main__":
    unittest.main()
