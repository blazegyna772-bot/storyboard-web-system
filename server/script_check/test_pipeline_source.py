from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from server.script_check.models import ScriptFormatCheckResult, ScriptFormatEpisodeResult
from server.script_check.service import persist_project_result, read_checked_episode_texts, read_checked_script_text
from server.story_workflow.service import get_workflow_state, workflow_chapter_ids


class CheckedScriptPipelineSourceTests(unittest.TestCase):
    def test_downstream_readers_use_checked_script_instead_of_original(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir) / "project"
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text("第1集\n1-1 房间 日 内\n人物：张三\n张三走来：你好", encoding="utf-8")
            checked = "第1集\n1-1 【内 房间 日】\n人物：张三\n△张三走来。\n张三：你好"
            persist_project_result(base, ScriptFormatCheckResult(
                status="fail",
                originalScript=source_path.read_text(encoding="utf-8"),
                formattedScript=checked,
                savedAt="2026-07-25T00:00:00+00:00",
                episodes=[ScriptFormatEpisodeResult(
                    episodeId="EP01",
                    title="第1集",
                    status="fail",
                    originalScript=source_path.read_text(encoding="utf-8"),
                    formattedScript=checked,
                )],
            ))

            self.assertEqual(read_checked_script_text(base), checked)
            with (
                patch("server.story_workflow.service.require_active_root", return_value=base.parent),
                patch("server.story_workflow.service.read_project", return_value=SimpleNamespace()),
                patch("server.story_workflow.service.project_dir", return_value=base),
            ):
                state = get_workflow_state("PRJ-1")

            self.assertEqual(state.episodes[0].episodeId, "EP01")
            self.assertEqual(state.episodes[0].title, "第1集")
            self.assertEqual(state.episodes[0].scenes[0].title, "1-1 【内 房间 日】")

            with (
                patch("server.story_workflow.service.require_active_root", return_value=base.parent),
                patch("server.story_workflow.service.read_project", return_value=SimpleNamespace()),
                patch("server.story_workflow.service.project_dir", return_value=base),
            ):
                self.assertEqual(workflow_chapter_ids("PRJ-1"), ["chapter_01"])

    def test_checked_source_is_required_for_downstream_pipeline(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text("第1集\n张三：你好", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "请先完成剧本格式化校检"):
                read_checked_episode_texts(base)


if __name__ == "__main__":
    unittest.main()
