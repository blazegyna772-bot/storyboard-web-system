from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from server.script_check.service import (
    adopt_project_script_format,
    dialogue_text_matches,
    extract_formatted_script,
    format_episode_sources,
    inspect_formatted_episode,
    load_project_result_from_base,
    retry_project_script_episode,
    save_project_script_draft,
    source_hash,
    split_script_episodes,
    use_source_episodes_as_truth,
)
from server.storage.json_io import write_json


class ScriptCheckServiceTests(unittest.TestCase):
    def test_extracts_complete_script_without_json_or_code_fence(self):
        result = extract_formatted_script({
            "choices": [{
                "finish_reason": "stop",
                "message": {"content": "```text\n第1集\n\n1-1 【内 房间 日】\n```"},
            }],
        })

        self.assertEqual(result, "第1集\n1-1 【内 房间 日】")

    def test_truncated_output_is_rejected_for_only_that_episode(self):
        with self.assertRaisesRegex(ValueError, "达到上限"):
            extract_formatted_script({
                "choices": [{"finish_reason": "length", "message": {"content": "第1集"}}],
            })

    def test_split_script_episodes_recognizes_colon_headings(self):
        self.assertEqual(
            split_script_episodes("第一集: 重逢\n内容一\n第二集：暗救\n内容二"),
            ["第一集: 重逢\n内容一", "第二集：暗救\n内容二"],
        )

    def test_program_checks_accept_semantic_formatting(self):
        source = "第1集\n1-1 房间 日 内\n人物：张三\n张三走来：你好,小李?"
        formatted = "第1集\n1-1 【内 房间 日】\n人物：张三\n△张三走来。\n张三：你好，小李？"

        self.assertEqual(inspect_formatted_episode(source, formatted), [])

    def test_program_checks_treat_chinese_and_arabic_episode_numbers_as_equal(self):
        source = "第一集：重逢\n人物：张三\n张三：你好"
        formatted = "第1集：重逢\n人物：张三\n张三：你好"

        self.assertEqual(inspect_formatted_episode(source, formatted), [])

    def test_program_checks_allow_metadata_removal_but_preserve_episode_title(self):
        source = "第一集：重逢 时长：1.5分钟\n场景数：2场\n情绪定位：压抑\n核心冲突：故人重逢\n人物：张三\n张三：你好"
        formatted = "第1集：重逢\n人物：张三\n张三：你好"

        self.assertEqual(inspect_formatted_episode(source, formatted), [])

    def test_program_checks_report_missing_episode_title(self):
        issues = inspect_formatted_episode(
            "第一集：重逢 时长：1.5分钟\n人物：张三\n张三：你好",
            "第1集\n人物：张三\n张三：你好",
        )

        self.assertIn("分集集名缺失或变化", issues)

    def test_program_checks_require_arabic_episode_number_in_result(self):
        issues = inspect_formatted_episode(
            "第一集\n人物：张三\n张三：你好",
            "第一集\n人物：张三\n张三：你好",
        )

        self.assertIn("分集集号未使用阿拉伯数字", issues)

    def test_program_checks_compare_extended_chinese_episode_numbers(self):
        source = "第一百零二集\n人物：张三\n张三：你好"
        formatted = "第102集\n人物：张三\n张三：你好"

        self.assertEqual(inspect_formatted_episode(source, formatted), [])

    def test_dialogue_check_ignores_punctuation_and_one_character_typo(self):
        self.assertTrue(dialogue_text_matches("你好,小李?", "你好，小李？"))
        self.assertTrue(dialogue_text_matches("那支木他还记得", "那支木簪他还记得"))
        self.assertTrue(dialogue_text_matches(
            "就是不知您心尖尖上的柳顾念看到这个之前未婚妻给的定情玉佩会不会介意",
            "就是不知您心尖尖上的柳如烟看到这个之前未婚妻给的定情玉佩会不会介意",
        ))
        self.assertFalse(dialogue_text_matches("你好", "再见"))
        self.assertFalse(dialogue_text_matches("今晚行动", "明晚撤退"))

    def test_program_checks_report_dialogue_change_without_throwing(self):
        source = "第1集\n人物：张三\n张三：今晚行动。"
        formatted = "第1集\n人物：张三\n张三：明晚撤退。"

        issues = inspect_formatted_episode(source, formatted)

        self.assertIn("台词文字、顺序或说话人发生变化", issues)

    def test_program_allows_semantic_os_vo_correction(self):
        source = "第1集\n人物：顾明远\n顾明远：(VO) 这是我亲手雕的木簪。"
        formatted = "第1集\n人物：顾明远\n顾明远 OS：这是我亲手雕的木簪。"

        self.assertEqual(inspect_formatted_episode(source, formatted), [])

    def test_program_still_rejects_dialogue_change_during_os_vo_correction(self):
        source = "第1集\n人物：顾明远\n顾明远：(VO) 这是我亲手雕的木簪。"
        formatted = "第1集\n人物：顾明远\n顾明远 OS：这不是我的木簪。"

        self.assertIn("台词文字、顺序或说话人发生变化", inspect_formatted_episode(source, formatted))

    def test_program_does_not_treat_speaker_led_action_as_dialogue_continuation(self):
        source = "第1集\n人物：顾明远、顾明堂\n顾明远：知微入宫，和这有关？\n顾明堂沉默。\n顾明远：大哥！"
        formatted = "第1集\n人物：顾明远、顾明堂\n顾明远：知微入宫，和这有关？\n△顾明堂沉默。\n顾明远：大哥！"

        self.assertEqual(inspect_formatted_episode(source, formatted), [])

    def test_program_still_checks_real_wrapped_dialogue_continuation(self):
        source = "第1集\n人物：张三\n张三：这句话很长，\n所以换了一行继续说。"
        formatted = "第1集\n人物：张三\n张三：这句话很长，所以换了一行继续说。"

        self.assertEqual(inspect_formatted_episode(source, formatted), [])

    def test_program_checks_report_invalid_scene_format(self):
        issues = inspect_formatted_episode(
            "第1集\n1-1 房间 日 内",
            "第1集\n1-1 房间 日 内",
        )

        self.assertIn("场次标题格式不合规", issues)

    def test_program_checks_report_unsplit_action_and_dialogue(self):
        issues = inspect_formatted_episode(
            "第1集\n人物：张三\n张三走来：你好",
            "第1集\n人物：张三\n张三走来：你好",
        )

        self.assertIn("台词、动作或 OS/VO 行格式不合规", issues)

    def test_program_checks_report_missing_scene(self):
        issues = inspect_formatted_episode(
            "第1集\n1-1 房间 日 内\n1-2 院子 日 外",
            "第1集\n1-1 【内 房间 日】",
        )

        self.assertIn("校检稿场次数量减少", issues)

    def test_program_checks_report_new_duplicate_line(self):
        source = "第1集\n△张三推开房门。"
        formatted = "第1集\n△张三推开房门。\n△张三推开房门。"

        self.assertIn("校检稿出现新增重复段落", inspect_formatted_episode(source, formatted))

    def test_each_episode_continues_when_one_llm_call_fails(self):
        sources = [
            {"episodeId": "EP01", "title": "第1集", "text": "第1集\n1-1 房间 日 内"},
            {"episodeId": "EP02", "title": "第2集", "text": "第2集\n2-1 院子 日 外"},
        ]
        response = {
            "choices": [{"finish_reason": "stop", "message": {"content": "第1集\n1-1 【内 房间 日】"}}],
        }
        mocked_call = AsyncMock(side_effect=[response, RuntimeError("provider failed")])
        with (
            patch("server.script_check.service.read_active_prompt_by_path", return_value=("{{分集剧本}}", "prompt-1")),
            patch("server.script_check.service.call_llm", new=mocked_call),
            patch("server.script_check.service.append_llm_log"),
        ):
            result = asyncio.run(format_episode_sources(sources))

        self.assertEqual(len(result.episodes), 2)
        self.assertEqual(result.episodes[0].status, "pass")
        self.assertEqual(result.episodes[1].status, "fail")
        self.assertEqual(result.episodes[1].formattedScript, sources[1]["text"])
        self.assertIn("provider failed", result.episodes[1].llmError)
        request = mocked_call.await_args_list[0].args[0]
        self.assertFalse(request.jsonMode)
        self.assertEqual(request.maxTokens, 12000)

    def test_adopt_persists_reviewed_draft_even_if_program_warns(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text("第1集\n人物：张三\n张三：你好", encoding="utf-8")
            with (
                patch("server.script_check.service.resolve_project_base", return_value=base),
                patch("server.script_check.service.append_llm_log"),
            ):
                result = adopt_project_script_format(
                    "PRJ-1",
                    [{"episodeId": "EP01", "script": "第1集\n人物：张三\n张三：完全不同的台词"}],
                    "prompt-1",
                )

            self.assertEqual(result.status, "fail")
            self.assertTrue(result.savedAt)
            self.assertEqual(
                (base / "artifacts" / "script_check" / "episodes" / "EP01.txt").read_text(encoding="utf-8"),
                "第1集\n人物：张三\n张三：完全不同的台词",
            )

    def test_adopt_preserves_unresolved_llm_error(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source = "第1集\n人物：张三\n张三：你好"
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text(source, encoding="utf-8")
            with (
                patch("server.script_check.service.resolve_project_base", return_value=base),
                patch("server.script_check.service.append_llm_log"),
            ):
                result = adopt_project_script_format(
                    "PRJ-1",
                    [{"episodeId": "EP01", "script": source, "llmError": "资源不足，稍后再试"}],
                    "prompt-1",
                )
                loaded = load_project_result_from_base(base)

            self.assertEqual(result.episodes[0].llmError, "资源不足，稍后再试")
            self.assertEqual(result.episodes[0].validationIssues[0], "LLM 输出异常")
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.episodes[0].llmError, "资源不足，稍后再试")

    def test_retry_formats_only_requested_episode(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            episodes_dir = base / "input" / "episodes"
            episodes_dir.mkdir(parents=True)
            episodes_dir.joinpath("EP01.txt").write_text("第1集\n1-1 房间 日 内", encoding="utf-8")
            episodes_dir.joinpath("EP02.txt").write_text("第2集\n2-1 院子 日 外", encoding="utf-8")
            mocked_call = AsyncMock(return_value={
                "choices": [{"finish_reason": "stop", "message": {"content": "第2集\n2-1 【外 院子 日】"}}],
            })
            with (
                patch("server.script_check.service.resolve_project_base", return_value=base),
                patch("server.script_check.service.read_active_prompt_by_path", return_value=("{{分集剧本}}", "prompt-1")),
                patch("server.script_check.service.call_llm", new=mocked_call),
                patch("server.script_check.service.append_llm_log"),
            ):
                result = asyncio.run(retry_project_script_episode("PRJ-1", "EP02"))

            self.assertEqual(result.episodeId, "EP02")
            self.assertEqual(result.status, "pass")
            self.assertEqual(mocked_call.await_count, 1)
            self.assertIn("第2集", mocked_call.await_args.args[0].messages[0].content)

    def test_manual_save_rechecks_without_blocking_user(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text("第1集\n人物：张三\n张三：你好", encoding="utf-8")
            with (
                patch("server.script_check.service.resolve_project_base", return_value=base),
                patch("server.script_check.service.append_llm_log"),
            ):
                adopt_project_script_format("PRJ-1", [{"episodeId": "EP01", "script": source_path.read_text(encoding="utf-8")}])
                saved = save_project_script_draft("PRJ-1", "EP01", "第1集\n人物：张三\n张三：您好")

            self.assertEqual(saved.status, "pass")
            self.assertTrue(saved.episodes[0].manuallyEdited)
            self.assertTrue(saved.episodes[0].changed)

    def test_source_change_invalidates_saved_truth(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text("第1集\n张三：你好", encoding="utf-8")
            with (
                patch("server.script_check.service.resolve_project_base", return_value=base),
                patch("server.script_check.service.append_llm_log"),
            ):
                use_source_episodes_as_truth("PRJ-1")
            self.assertIsNotNone(load_project_result_from_base(base))

            source_path.write_text("第1集\n张三：再见", encoding="utf-8")
            self.assertIsNone(load_project_result_from_base(base))

    def test_load_rechecks_stale_validation_issues_with_current_rules(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text("第1集\n人物：顾明远\n顾明远：(VO) 这是我的木簪。", encoding="utf-8")
            with (
                patch("server.script_check.service.resolve_project_base", return_value=base),
                patch("server.script_check.service.append_llm_log"),
            ):
                adopt_project_script_format(
                    "PRJ-1",
                    [{"episodeId": "EP01", "script": "第1集\n人物：顾明远\n顾明远 OS：这是我的木簪。"}],
                )
            metadata_path = base / "artifacts" / "script_check" / "result.json"
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            metadata["episodes"][0]["validationIssues"] = ["旧规则误报"]
            metadata_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")

            loaded = load_project_result_from_base(base)

            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.status, "pass")
            self.assertEqual(loaded.episodes[0].validationIssues, [])

    def test_skip_check_copies_source_to_unified_truth_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source = "第1集\n张三：你好"
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text(source, encoding="utf-8")
            with (
                patch("server.script_check.service.resolve_project_base", return_value=base),
                patch("server.script_check.service.append_llm_log"),
            ):
                result = use_source_episodes_as_truth("PRJ-1")

            self.assertFalse(result.checkPerformed)
            self.assertEqual(result.sourceMode, "original")
            self.assertEqual((base / "artifacts" / "script_check" / "episodes" / "EP01.txt").read_text(encoding="utf-8"), source)

    def test_load_preserves_mixed_checked_and_new_source_episode_states(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source_dir = base / "input" / "episodes"
            checked_dir = base / "artifacts" / "script_check" / "episodes"
            source_dir.mkdir(parents=True)
            checked_dir.mkdir(parents=True)
            source_one = "第1集\n人物：张三\n张三：你好"
            source_two = "第2集\n2-1 房间 日 内"
            source_dir.joinpath("EP01.txt").write_text(source_one, encoding="utf-8")
            source_dir.joinpath("EP02.txt").write_text(source_two, encoding="utf-8")
            checked_dir.joinpath("EP01.txt").write_text("第1集\n人物：张三\n张三：您好", encoding="utf-8")
            checked_dir.joinpath("EP02.txt").write_text(source_two, encoding="utf-8")
            write_json(base / "artifacts" / "script_check" / "result.json", {
                "status": "pass", "validationIssues": [], "sourceMode": "formatted", "checkPerformed": False,
                "promptId": "prompt-1", "savedAt": "2026-07-25T00:00:00+08:00", "episodes": [
                    {"episodeId": "EP01", "title": "第一集", "status": "pass", "changed": True,
                     "validationIssues": [], "llmError": "", "sourceHash": source_hash(source_one),
                     "manuallyEdited": True, "sourceMode": "formatted", "checkPerformed": True},
                    {"episodeId": "EP02", "title": "第二集", "status": "pass", "changed": False,
                     "validationIssues": [], "llmError": "", "sourceHash": source_hash(source_two),
                     "manuallyEdited": False, "sourceMode": "original", "checkPerformed": False},
                ],
            })

            loaded = load_project_result_from_base(base)

            self.assertIsNotNone(loaded)
            self.assertTrue(loaded.episodes[0].checkPerformed)
            self.assertTrue(loaded.episodes[0].manuallyEdited)
            self.assertFalse(loaded.episodes[1].checkPerformed)
            self.assertEqual(loaded.episodes[1].validationIssues, [])
            self.assertFalse(loaded.checkPerformed)


if __name__ == "__main__":
    unittest.main()
