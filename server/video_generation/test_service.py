from __future__ import annotations

import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from server.episode_panels.service import episode_panels_path
from server.storage.json_io import write_json
from server.video_generation.service import create_video_task, load_video_tasks, register_video_provider, retry_video_task, unregister_video_provider


class SuccessfulProvider:
    id = "test-success"

    async def submit(self, request):
        return {"status": "completed", "providerTaskId": "REMOTE-1", "results": [{"bytes": b"video", "contentType": "video/mp4", "filename": "result.mp4"}]}

    async def poll(self, task):
        return {"status": "completed", "results": []}


class FailingThenSuccessfulProvider:
    id = "test-retry"

    def __init__(self):
        self.calls = 0

    async def submit(self, request):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("temporary failure")
        return {"status": "completed", "results": [{"bytes": b"video", "contentType": "video/mp4"}]}

    async def poll(self, task):
        return {"status": "processing"}


class VideoGenerationServiceTests(unittest.TestCase):
    def make_project(self, base: Path):
        write_json(episode_panels_path(base, "EP01"), {
            "schemaVersion": "episode-panels/v1",
            "episodeId": "EP01",
            "panels": [{
                "panelId": "EP01-SC01-VB001",
                "paperwork": "正文",
                "videoPrompt": "人物穿过雨夜城门",
                "estimatedSeconds": 8,
                "media": {"images": [], "videos": [], "audio": []},
            }],
        })

    def test_completed_provider_result_is_archived_as_panel_video(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            self.make_project(base)
            register_video_provider(SuccessfulProvider())
            try:
                with patch("server.video_generation.service.get_project_base", return_value=base), patch("server.panel_media.service.get_project_base", return_value=base):
                    result = asyncio.run(create_video_task(base, "P", "EP01", "EP01-SC01-VB001", 8, "test-success"))
                self.assertEqual(result["task"]["status"], "completed")
                self.assertEqual(len(result["task"]["mediaIds"]), 1)
                panel = __import__("json").loads(episode_panels_path(base, "EP01").read_text(encoding="utf-8"))["panels"][0]
                self.assertEqual(panel["media"]["videos"][0]["source"], "generated:test-success")
            finally:
                unregister_video_provider("test-success")

    def test_failed_task_can_retry_without_creating_parallel_truth(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            self.make_project(base)
            provider = FailingThenSuccessfulProvider()
            register_video_provider(provider)
            try:
                with patch("server.video_generation.service.get_project_base", return_value=base), patch("server.panel_media.service.get_project_base", return_value=base):
                    first = asyncio.run(create_video_task(base, "P", "EP01", "EP01-SC01-VB001", 8, "test-retry"))
                    retried = asyncio.run(retry_video_task(base, "P", "EP01", first["task"]["taskId"]))
                    stored = load_video_tasks(base, "P", "EP01")
                self.assertEqual(first["task"]["status"], "failed")
                self.assertEqual(retried["task"]["status"], "completed")
                self.assertEqual(retried["task"]["attempt"], 2)
                self.assertEqual(len(stored["tasks"]), 1)
            finally:
                unregister_video_provider("test-retry")


if __name__ == "__main__":
    unittest.main()
