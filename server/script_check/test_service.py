from __future__ import annotations

import asyncio
import unittest
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

from server.script_check.models import ScriptFormatCheckResult, ScriptFormatEdit, ScriptFormatEpisodeResult
from server.script_check.service import (
    add_temporary_line_numbers,
    adopt_project_script_format,
    apply_edits,
    build_mandatory_review_list,
    check_project_script_format,
    extract_response_content,
    load_project_result_from_base,
    parse_llm_json,
    persist_project_result,
    save_project_script_draft,
    split_script_chunks,
    use_source_episodes_as_truth,
    validate_dialogue_fidelity,
    validate_edits,
)


class ScriptCheckServiceTests(unittest.TestCase):
    def test_temporary_line_numbers_include_blank_lines(self):
        self.assertEqual(
            add_temporary_line_numbers("第1集\n\n1-1 室内 日"),
            "[L000001] 第1集\n[L000002] \n[L000003] 1-1 室内 日",
        )

    def test_valid_edit_is_applied_without_touching_other_lines(self):
        script = "第1集\n1-1 场景：室内 日\n张三：你好"
        edits = validate_edits(
            script,
            {
                "status": "fail",
                "edits": [
                    {
                        "start_line": "L000002",
                        "end_line": "L000002",
                        "source_text": "1-1 场景：室内 日",
                        "replacement": "1-1 【内 室内 日】",
                    }
                ],
            },
        )
        self.assertEqual(apply_edits(script, edits), "第1集\n1-1 【内 室内 日】\n张三：你好")

    def test_source_text_is_derived_from_numbered_source(self):
        edits = validate_edits(
            '原文带"引号',
            {
                "status": "fail",
                "edits": [{"start_line": "L000001", "end_line": "L000001", "replacement": '原文带"引号。'}],
            },
        )

        self.assertEqual(edits[0].sourceText, '原文带"引号')

    def test_overlapping_edits_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "重叠"):
            validate_edits(
                "A\nB",
                {
                    "status": "fail",
                    "edits": [
                        {"start_line": "L000001", "end_line": "L000001", "source_text": "A", "replacement": "AA"},
                        {"start_line": "L000001", "end_line": "L000002", "source_text": "A\nB", "replacement": "AB"},
                    ],
                },
            )

    def test_redundant_contained_edit_is_collapsed(self):
        edits = validate_edits(
            "A\nB",
            {
                "status": "fail",
                "edits": [
                    {"start_line": "L000001", "end_line": "L000001", "replacement": "AA"},
                    {"start_line": "L000001", "end_line": "L000002", "replacement": "AA\nBB"},
                ],
            },
        )

        self.assertEqual(len(edits), 1)
        self.assertEqual((edits[0].startLine, edits[0].endLine), ("L000001", "L000002"))

    def test_pass_requires_empty_edits(self):
        self.assertEqual(validate_edits("原文", {"status": "pass", "edits": []}), [])

    def test_dialogue_fidelity_allows_format_only_split(self):
        source = "人物：团团\n团团露出笑容：七级……（团团停顿）糊涂！"
        replacement = "人物：团团\n△团团露出笑容。\n团团：七级……\n△团团停顿。\n团团：糊涂！"

        validate_dialogue_fidelity(source, replacement)

    def test_dialogue_fidelity_rejects_changed_dialogue(self):
        with self.assertRaisesRegex(ValueError, "改变了台词"):
            validate_dialogue_fidelity(
                "人物：团团\n团团：七级糊涂！",
                "人物：团团\n团团：七级浮屠！",
            )

    def test_dialogue_fidelity_rejects_changed_speaker_or_voice_mode(self):
        with self.assertRaisesRegex(ValueError, "改变了台词"):
            validate_dialogue_fidelity(
                "人物：团团、灵儿\n团团OS：不能说。",
                "人物：团团、灵儿\n灵儿：不能说。",
            )

    def test_dialogue_fidelity_rejects_removed_parenthetical_action(self):
        with self.assertRaisesRegex(ValueError, "括号内容"):
            validate_dialogue_fidelity(
                "人物：团团\n团团：七级……（团团停顿）糊涂！",
                "人物：团团\n团团：七级……糊涂！",
            )

    def test_dialogue_fidelity_recognizes_dialogue_after_inline_action(self):
        validate_dialogue_fidelity(
            "人物：沈知微\n△沈知微甩开顾明远。沈知微：（撒娇）皇上喜欢怎么就怎么。",
            "人物：沈知微\n△沈知微甩开顾明远。\n沈知微：（撒娇）皇上喜欢怎么就怎么。",
        )

    def test_dialogue_fidelity_ignores_explicit_action_after_dialogue(self):
        validate_dialogue_fidelity(
            "人物：沈知微、顾明远\n沈知微：你退下。 △顾明远低头。",
            "人物：沈知微、顾明远\n沈知微：你退下。\n△顾明远低头。",
        )

    def test_dialogue_fidelity_recognizes_wrapped_dialogue(self):
        validate_dialogue_fidelity(
            "人物：沈知微\n沈知微：顾小将军不\n懂？",
            "人物：沈知微\n沈知微：顾小将军不懂？",
        )

    def test_dialogue_fidelity_recognizes_parenthesized_voice_mode(self):
        validate_dialogue_fidelity(
            "人物：沈知微\n沈知微：（VO）只有我知道。",
            "人物：沈知微\n沈知微 VO：只有我知道。",
        )

    def test_dialogue_fidelity_does_not_treat_metadata_as_speaker(self):
        validate_dialogue_fidelity(
            "人物：沈知微、顾明远\n钩子：那支木他还记得。",
            "人物：沈知微、顾明远\n钩子：那支木簪他还记得。",
        )
        validate_dialogue_fidelity(
            "第一集：重逢时长：1 .5分钟",
            "第一集：重逢\n时长：1.5分钟",
        )

    def test_chunks_preserve_text_and_global_line_numbers(self):
        script = "第1集\n" + "A" * 10 + "\n第2集\n" + "B" * 10
        chunks = split_script_chunks(script, max_chars=15)
        self.assertEqual("\n".join(chunk for _, chunk in chunks), script)
        self.assertEqual([start for start, _ in chunks], [1, 3])
        self.assertTrue(add_temporary_line_numbers(chunks[1][1], chunks[1][0]).startswith("[L000003] 第2集"))

    def test_colon_episode_headings_are_separate_chunks(self):
        script = "第一集: 重逢\n内容一\n第二集：暗救\n内容二"

        chunks = split_script_chunks(script, max_chars=1000)

        self.assertEqual(chunks, [(1, "第一集: 重逢\n内容一"), (3, "第二集：暗救\n内容二")])

    def test_each_episode_is_a_separate_chunk_even_when_they_fit_together(self):
        script = "第1集\n张三：你好\n第2集\n李四：你好"
        chunks = split_script_chunks(script, max_chars=1000)

        self.assertEqual(chunks, [
            (1, "第1集\n张三：你好"),
            (3, "第2集\n李四：你好"),
        ])

    def test_edits_are_sorted_before_validation(self):
        edits = validate_edits(
            "A\nB",
            {
                "status": "fail",
                "edits": [
                    {"start_line": "L000002", "end_line": "L000002", "replacement": "BB"},
                    {"start_line": "L000001", "end_line": "L000001", "replacement": "AA"},
                ],
            },
        )

        self.assertEqual([edit.startLine for edit in edits], ["L000001", "L000002"])

    def test_invalid_json_with_literal_quote_inside_string_is_repaired(self):
        parsed = parse_llm_json(
            '{"status":"fail","edits":[{"start_line":"L000001",'
            '"end_line":"L000001","replacement":"占据"救命恩人"位置"}]}'
        )

        self.assertEqual(parsed["edits"][0]["replacement"], '占据"救命恩人"位置')

    def test_review_list_marks_mixed_dialogue_without_flagging_legal_prefixes(self):
        script = "\n".join([
            "人物：团团、狼",
            "团团：你好",
            "狼（无奈）：罢了",
            "团团转身：走吧",
            "狼失望os：怎么会这样",
            "狼OS：心里话",
            "团团：等等（回头）你说什么",
        ])

        review_list = build_mandatory_review_list(script, start_line=10)

        self.assertNotIn("[L000011]", review_list)
        self.assertNotIn("[L000012]", review_list)
        self.assertIn("[L000013]", review_list)
        self.assertIn("[L000014]", review_list)
        self.assertIn("[L000015]", review_list)
        self.assertIn("[L000016]", review_list)
        self.assertIn("只补空格，不得生成动作行", review_list)

    def test_reasoning_only_response_reports_output_failure(self):
        with self.assertRaisesRegex(ValueError, "达到上限"):
            extract_response_content({
                "choices": [{
                    "finish_reason": "length",
                    "message": {"content": "", "reasoning_content": "thinking"},
                }],
            })

    def test_project_result_is_stored_separately_from_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text("第1集\n人物：张三\n张三走来：你好", encoding="utf-8")
            result = ScriptFormatCheckResult(
                status="fail",
                originalScript="第1集\n人物：张三\n张三走来：你好",
                formattedScript="第1集\n人物：张三\n△张三走来。\n张三：你好",
                promptId="prompt-1",
                savedAt="2026-07-25T00:00:00+00:00",
                episodes=[ScriptFormatEpisodeResult(
                    episodeId="EP01",
                    title="第1集",
                    status="fail",
                    originalScript="第1集\n人物：张三\n张三走来：你好",
                    formattedScript="第1集\n人物：张三\n△张三走来。\n张三：你好",
                    edits=[ScriptFormatEdit(
                        startLine="L000003",
                        endLine="L000003",
                        sourceText="张三走来：你好",
                        replacement="△张三走来。\n张三：你好",
                    )],
                )],
            )

            persist_project_result(base, result)
            loaded = load_project_result_from_base(base)

            self.assertEqual(source_path.read_text(encoding="utf-8"), "第1集\n人物：张三\n张三走来：你好")
            self.assertEqual((base / "artifacts" / "script_check" / "episodes" / "EP01.txt").read_text(encoding="utf-8"), "第1集\n人物：张三\n△张三走来。\n张三：你好")
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.episodes[0].formattedScript, "第1集\n人物：张三\n△张三走来。\n张三：你好")

            source_path.write_text("第1集\n人物：张三\n张三：再见", encoding="utf-8")
            self.assertIsNone(load_project_result_from_base(base))

    def test_project_check_returns_preview_without_persisting_truth(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source = "第1集\n人物：张三\n张三走来：你好"
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text(source, encoding="utf-8")
            checked = ScriptFormatCheckResult(
                status="fail",
                originalScript=source,
                formattedScript="第1集\n人物：张三\n△张三走来。\n张三：你好",
                promptId="prompt-1",
                edits=[ScriptFormatEdit(
                    startLine="L000003",
                    endLine="L000003",
                    sourceText="张三走来：你好",
                    replacement="△张三走来。\n张三：你好",
                )],
            )

            with (
                patch("server.script_check.service.resolve_project_base", return_value=base),
                patch("server.script_check.service.check_script_format", new=AsyncMock(return_value=checked)),
            ):
                result = asyncio.run(check_project_script_format("PRJ-1"))

            self.assertEqual(result.savedAt, "")
            self.assertEqual(result.episodes[0].formattedScript, checked.formattedScript)
            self.assertFalse((base / "artifacts" / "script_check" / "result.json").exists())
            self.assertFalse((base / "artifacts" / "script_check" / "episodes" / "EP01.txt").exists())

    def test_adopt_project_check_persists_all_reviewed_drafts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source = "第1集\n人物：张三\n张三走来：你好"
            formatted = "第1集\n人物：张三\n△张三走来。\n张三：你好"
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text(source, encoding="utf-8")

            with (
                patch("server.script_check.service.resolve_project_base", return_value=base),
                patch("server.script_check.service.append_llm_log"),
            ):
                result = adopt_project_script_format(
                    "PRJ-1",
                    [{"episodeId": "EP01", "script": formatted}],
                    "prompt-1",
                )

            self.assertTrue(result.savedAt)
            self.assertEqual(result.sourceMode, "formatted")
            self.assertEqual(
                (base / "artifacts" / "script_check" / "episodes" / "EP01.txt").read_text(encoding="utf-8"),
                formatted,
            )

    def test_manual_save_only_updates_formatted_episode(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text("第1集\n人物：张三\n张三走来：你好", encoding="utf-8")
            persist_project_result(base, ScriptFormatCheckResult(
                status="fail",
                originalScript="第1集\n人物：张三\n张三走来：你好",
                formattedScript="第1集\n人物：张三\n△张三走来。\n张三：你好",
                savedAt="2026-07-25T00:00:00+00:00",
                episodes=[ScriptFormatEpisodeResult(
                    episodeId="EP01",
                    title="第1集",
                    status="fail",
                    originalScript="第1集\n人物：张三\n张三走来：你好",
                    formattedScript="第1集\n人物：张三\n△张三走来。\n张三：你好",
                )],
            ))

            with patch("server.script_check.service.resolve_project_base", return_value=base):
                saved = save_project_script_draft("PRJ-1", "EP01", "第1集\n\n人物：张三\n△张三走来。\n\n张三：你好")

            self.assertEqual(source_path.read_text(encoding="utf-8"), "第1集\n人物：张三\n张三走来：你好")
            self.assertEqual(saved.episodes[0].formattedScript, "第1集\n人物：张三\n△张三走来。\n张三：你好")
            self.assertTrue(saved.episodes[0].manuallyEdited)

    def test_manual_save_rejects_dialogue_changes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text("第1集\n人物：张三\n张三：你好", encoding="utf-8")
            persist_project_result(base, ScriptFormatCheckResult(
                status="pass",
                originalScript="第1集\n人物：张三\n张三：你好",
                formattedScript="第1集\n人物：张三\n张三：你好",
                savedAt="2026-07-25T00:00:00+00:00",
                episodes=[ScriptFormatEpisodeResult(
                    episodeId="EP01",
                    title="第1集",
                    status="pass",
                    originalScript="第1集\n人物：张三\n张三：你好",
                    formattedScript="第1集\n人物：张三\n张三：你好",
                )],
            ))

            with patch("server.script_check.service.resolve_project_base", return_value=base):
                with self.assertRaisesRegex(ValueError, "改变了台词"):
                    save_project_script_draft("PRJ-1", "EP01", "第1集\n人物：张三\n张三：您好")

    def test_original_source_mode_does_not_persist_llm_replacement(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            source = "第1集\n人物：张三\n张三走来：你好"
            source_path = base / "input" / "episodes" / "EP01.txt"
            source_path.parent.mkdir(parents=True)
            source_path.write_text(source, encoding="utf-8")
            persist_project_result(base, ScriptFormatCheckResult(
                status="fail",
                sourceMode="original",
                originalScript=source,
                formattedScript="第1集\n人物：张三\n△张三走来。\n张三：你好",
                episodes=[ScriptFormatEpisodeResult(
                    episodeId="EP01",
                    title="第1集",
                    status="fail",
                    originalScript=source,
                    formattedScript="第1集\n人物：张三\n△张三走来。\n张三：你好",
                    edits=[ScriptFormatEdit(
                        startLine="L000003",
                        endLine="L000003",
                        sourceText="张三走来：你好",
                        replacement="△张三走来。\n张三：你好",
                    )],
                )],
            ))

            truth_path = base / "artifacts" / "script_check" / "episodes" / "EP01.txt"
            result_metadata = (base / "artifacts" / "script_check" / "result.json").read_text(encoding="utf-8")
            loaded = load_project_result_from_base(base)
            self.assertEqual(truth_path.read_text(encoding="utf-8"), source)
            self.assertNotIn("△张三走来。", result_metadata)
            self.assertNotIn("张三：你好", result_metadata)
            self.assertEqual(loaded.sourceMode, "original")
            self.assertTrue(loaded.checkPerformed)
            self.assertEqual(loaded.status, "fail")
            self.assertEqual(loaded.episodes[0].formattedScript, source)
            self.assertEqual(loaded.episodes[0].edits, [])

    def test_skip_check_copies_source_to_unified_truth_path(self):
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
                result = use_source_episodes_as_truth("PRJ-1")
                first_save = save_project_script_draft("PRJ-1", "EP01", source)
                second_save = save_project_script_draft("PRJ-1", "EP01", source)

            truth_path = base / "artifacts" / "script_check" / "episodes" / "EP01.txt"
            self.assertFalse(result.checkPerformed)
            self.assertEqual(result.sourceMode, "original")
            self.assertFalse(first_save.checkPerformed)
            self.assertFalse(second_save.checkPerformed)
            self.assertEqual(second_save.sourceMode, "formatted")
            self.assertEqual(truth_path.read_text(encoding="utf-8"), source)


if __name__ == "__main__":
    unittest.main()
