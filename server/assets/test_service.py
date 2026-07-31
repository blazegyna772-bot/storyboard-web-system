from __future__ import annotations

import asyncio
import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from server.assets.service import (
    asset_chapter_context_text,
    asset_extract_fingerprint,
    empty_asset_bundle,
    extract_chapter_asset_records,
    generate_character_asset_prompts,
    merge_chapter_asset_record,
    merge_reviewed_true_sources,
    normalize_chapter_asset_rows,
    validate_true_source_ids,
    write_asset_bundle,
)
from server.storage.json_io import write_json


class ChapterAssetContextTests(unittest.TestCase):
    def test_reads_only_current_chapter_production_context(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            chapter_dir = base / "artifacts" / "story_workflow" / "chapter_summary"
            write_json(chapter_dir / "chapter_summary_01.json", {
                "chapter_id": "chapter_01",
                "episode_range": "EP01-EP03",
                "production_context": [
                    {"target": "阿青", "scope": "EP01-EP03", "note": "本章角色结论"},
                ],
            })
            write_json(chapter_dir / "chapter_summary_02.json", {
                "chapter_id": "chapter_02",
                "episode_range": "EP04-EP06",
                "production_context": [
                    {"target": "花盆", "scope": "EP04-EP06", "note": "其他章节结论"},
                ],
            })

            result = asset_chapter_context_text(base, "chapter_01")

            self.assertIn("本章角色结论", result)
            self.assertNotIn("其他章节结论", result)

    def test_missing_required_chapter_context_is_rejected(self):
        with TemporaryDirectory() as temporary_dir:
            with self.assertRaisesRegex(ValueError, "请先生成 chapter_01"):
                asset_chapter_context_text(Path(temporary_dir), "chapter_01", required=True)

    def test_mismatched_chapter_context_scope_is_rejected(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            write_json(base / "artifacts" / "story_workflow" / "chapter_summary" / "chapter_summary_01.json", {
                "chapter_id": "chapter_02",
                "episode_range": "EP01-EP02",
                "production_context": [],
            })

            with self.assertRaisesRegex(ValueError, "编号不匹配"):
                asset_chapter_context_text(base, "chapter_01", required=True, expected_episode_ids=["EP01"])


class ChapterAssetMergeTests(unittest.TestCase):
    def test_character_design_context_is_kept_in_records_only(self):
        records = normalize_chapter_asset_rows([{
            "action": "create_asset",
            "name": "顾明远-默认版",
            "version_of": "顾明远",
            "design_context": "与顾明堂是兄弟，造型应保留家族共同特征并体现性格差异。",
        }], "characters", "chapter_01")

        self.assertEqual(records[0]["design_context"], "与顾明堂是兄弟，造型应保留家族共同特征并体现性格差异。")
        merged = merge_chapter_asset_record("characters", records[0], [], "chapter_01")
        self.assertNotIn("design_context", merged["true_source"])

    def test_checkpoint_fingerprint_tracks_prompt_visible_existing_asset_details(self):
        prompt = {"content": "{{已有资产索引}}", "version": {"id": "v1"}}
        chapters = [{
            "chapter_ref": {"chapter_id": "chapter_01", "episode_ids": ["EP01"]},
            "script": "正文",
            "context": "上下文",
        }]
        original = [{
            "asset_id": "CHAR-AQ",
            "version_id": "CHAR-AQ_v01",
            "name": "阿青-默认版",
            "base_name": "阿青",
            "appearance": "人工描述一",
        }]
        edited = [{**original[0], "appearance": "人工描述二"}]

        first = asset_extract_fingerprint("characters", prompt, chapters, original, "preserve")
        second = asset_extract_fingerprint("characters", prompt, chapters, edited, "preserve")

        self.assertNotEqual(first, second)

    def test_use_existing_requires_real_asset_and_version_ids(self):
        with self.assertRaisesRegex(ValueError, "必须填写 asset_id 和 version_id"):
            merge_chapter_asset_record("characters", {
                "action": "use_existing",
                "display_name": "阿青-默认版",
                "version_of": "阿青",
                "version_name": "默认版",
            }, [], "chapter_01")

    def test_use_existing_can_reference_previous_official_true_source(self):
        existing = [{
            "id": "CHAR-AQ_v01",
            "asset_id": "CHAR-AQ",
            "version_id": "CHAR-AQ_v01",
            "name": "阿青-默认版",
            "base_name": "阿青",
            "version_name": "默认版",
            "status": "draft",
        }]

        merged = merge_chapter_asset_record("characters", {
            "action": "use_existing",
            "display_name": "阿青-默认版",
            "asset_id": "CHAR-AQ",
            "version_id": "CHAR-AQ_v01",
            "appearance": "本次重新分析的外观",
        }, [], "chapter_01", existing)

        self.assertEqual(merged["record"]["asset_id"], "CHAR-AQ")
        self.assertEqual(merged["record"]["version_id"], "CHAR-AQ_v01")
        self.assertEqual(merged["true_source"]["id"], "CHAR-AQ_v01")
        self.assertEqual(merged["true_source"]["appearance"], "本次重新分析的外观")

    def test_create_version_can_inherit_previous_official_asset(self):
        existing = [{
            "id": "CHAR-AQ_v01",
            "asset_id": "CHAR-AQ",
            "version_id": "CHAR-AQ_v01",
            "name": "阿青-默认版",
            "base_name": "阿青",
            "version_name": "默认版",
        }]

        merged = merge_chapter_asset_record("characters", {
            "action": "create_version",
            "display_name": "阿青-囚服版",
            "version_of": "阿青",
            "version_name": "囚服版",
        }, [], "chapter_02", existing)

        self.assertEqual(merged["record"]["asset_id"], "CHAR-AQ")
        self.assertEqual(merged["record"]["version_id"], "CHAR-AQ_v02")

    def test_reextract_reuses_previous_asset_and_version_identity(self):
        previous = [{
            "id": "CHAR-AQ_v01",
            "asset_id": "CHAR-AQ",
            "version_id": "CHAR-AQ_v01",
            "name": "阿青-默认版",
            "base_name": "阿青",
            "version_name": "默认版",
        }]
        merged = merge_chapter_asset_record("characters", {
            "action": "create_asset",
            "display_name": "阿青-默认版",
            "name": "阿青-默认版",
            "version_of": "阿青",
            "version_name": "默认版",
            "appearance": "青年女性",
            "outfit": "常服",
        }, [], "chapter_01", previous)

        self.assertEqual(merged["record"]["asset_id"], "CHAR-AQ")
        self.assertEqual(merged["record"]["version_id"], "CHAR-AQ_v01")

    def test_preserve_merge_keeps_images_and_old_unmatched_assets_but_uses_new_analysis(self):
        extracted = [{
            "id": "CHAR-AQ_v01",
            "asset_id": "CHAR-AQ",
            "version_id": "CHAR-AQ_v01",
            "name": "阿青-默认版",
            "appearance": "模型新描述",
            "status": "draft",
        }]
        existing = [
            {
                "id": "CHAR-AQ_v01",
                "asset_id": "CHAR-AQ",
                "version_id": "CHAR-AQ_v01",
                "name": "阿青-默认版",
                "appearance": "人工确认描述",
                "selected_image": "/selected/aq.png",
                "status": "confirmed",
            },
            {
                "id": "CHAR_MANUAL_0001",
                "asset_id": "CHAR_MANUAL",
                "version_id": "CHAR_MANUAL_0001",
                "name": "手工角色",
                "status": "draft",
            },
        ]

        result = merge_reviewed_true_sources(extracted, existing)

        self.assertEqual(result[0]["appearance"], "模型新描述")
        self.assertEqual(result[0]["selected_image"], "/selected/aq.png")
        self.assertEqual(result[0]["status"], "draft")
        self.assertEqual(result[1]["name"], "手工角色")

    def test_legacy_true_source_id_is_kept_as_compatible_base_identity(self):
        rows = [{"id": "CHAR_LEGACY_0001", "name": "旧角色"}]

        validate_true_source_ids("characters", rows)

        self.assertEqual(rows[0]["asset_id"], "CHAR_LEGACY_0001")
        self.assertEqual(rows[0]["version_id"], "CHAR_LEGACY_0001")

    def test_manual_save_rejects_missing_asset_identity(self):
        bundle = empty_asset_bundle()
        bundle.trueSources["props"] = [{"name": "无 ID 道具"}]

        with TemporaryDirectory() as temporary_dir, \
             patch("server.assets.service.get_project_base", return_value=Path(temporary_dir)):
            with self.assertRaisesRegex(ValueError, "缺少 asset_id 或 version_id"):
                write_asset_bundle(Path(temporary_dir), "P1", bundle)

    def test_manual_save_validates_all_kinds_before_writing(self):
        bundle = empty_asset_bundle()
        bundle.trueSources["characters"] = [{
            "asset_id": "CHAR-AQ",
            "version_id": "CHAR-AQ_v01",
            "name": "阿青",
        }]
        bundle.trueSources["scenes"] = [
            {"asset_id": "SCENE-HALL", "version_id": "SCENE-HALL_v01", "name": "大殿"},
            {"asset_id": "SCENE-HALL-2", "version_id": "SCENE-HALL_v01", "name": "偏殿"},
        ]

        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            with patch("server.assets.service.get_project_base", return_value=base):
                with self.assertRaisesRegex(ValueError, "重复 version_id"):
                    write_asset_bundle(base, "P1", bundle)

            self.assertFalse((base / "true_sources" / "characters.json").exists())


class ChapterAssetExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_selected_character_prompt_rerun_uses_group_context_and_updates_only_targets(self):
        with TemporaryDirectory() as temporary_dir:
            base = prepare_asset_project(Path(temporary_dir))
            write_json(base / "project.json", {"options": {"aspectRatio": "9:16"}})
            write_json(base / "records" / "characters_extract.json", [
                {
                    "chapter_id": "chapter_01",
                    "asset_id": "CHAR-A",
                    "version_id": "CHAR-A_v01",
                    "name": "顾明远-默认版",
                    "design_context": "顾明堂的兄长，沉稳克制",
                },
                {
                    "chapter_id": "chapter_01",
                    "asset_id": "CHAR-B",
                    "version_id": "CHAR-B_v01",
                    "name": "顾明堂-默认版",
                    "design_context": "顾明远的弟弟，外放冲动",
                },
            ])
            write_json(base / "true_sources" / "characters.json", [
                {
                    "id": "CHAR-A_v01",
                    "asset_id": "CHAR-A",
                    "version_id": "CHAR-A_v01",
                    "name": "顾明远-默认版",
                    "visual_design": "旧设计 A",
                    "image_prompt": "旧提示词 A",
                },
                {
                    "id": "CHAR-B_v01",
                    "asset_id": "CHAR-B",
                    "version_id": "CHAR-B_v01",
                    "name": "顾明堂-默认版",
                    "visual_design": "已认可设计 B",
                    "image_prompt": "已认可提示词 B",
                },
            ])
            captured_prompts: list[str] = []

            async def fake_call_llm(request):
                captured_prompts.append(request.messages[0].content)
                return {
                    "choices": [{"message": {"content": json.dumps({
                        "characters": [{
                            "asset_id": "CHAR-A",
                            "version_id": "CHAR-A_v01",
                            "visual_design": "新设计 A",
                            "image_prompt": "新提示词 A",
                        }],
                    }, ensure_ascii=False)}}],
                }

            with patch("server.assets.service.get_project_base", return_value=base), \
                 patch("server.assets.service.read_prompt", return_value={"content": "{{现有角色设计结果}}\n{{用户修改意见}}\n{{目标角色版本}}", "version": {"id": "test-prompt"}}), \
                 patch("server.assets.service.call_llm", side_effect=fake_call_llm):
                result = await generate_character_asset_prompts(
                    Path(temporary_dir),
                    "P1",
                    ["CHAR-A_v01"],
                    {"CHAR-A_v01": "减少华丽感"},
                )

            rows = result.bundle.trueSources["characters"]
            self.assertEqual(rows[0]["visual_design"], "新设计 A")
            self.assertEqual(rows[0]["image_prompt"], "新提示词 A")
            self.assertEqual(rows[1]["visual_design"], "已认可设计 B")
            self.assertIn("已认可提示词 B", captured_prompts[0])
            self.assertIn("减少华丽感", captured_prompts[0])
            self.assertEqual(result.generatedVersionIds, ["CHAR-A_v01"])

    async def test_single_kind_runs_chapters_in_order_without_calling_other_kinds(self):
        with TemporaryDirectory() as temporary_dir:
            base = prepare_asset_project(Path(temporary_dir))
            calls: list[tuple[str, str]] = []

            async def fake_call_llm(request):
                kind, chapter_id = request_identity(request)
                calls.append((kind, chapter_id))
                return llm_asset_response(kind)

            with patch("server.assets.service.get_project_base", return_value=base), \
                 patch("server.assets.service.read_checked_episode_texts", return_value=checked_episode_rows()), \
                 patch("server.assets.service.read_prompt", side_effect=fake_prompt), \
                 patch("server.assets.service.call_llm", side_effect=fake_call_llm):
                result = await extract_chapter_asset_records(Path(temporary_dir), "P1", "characters")

            self.assertEqual(calls, [("characters", "chapter_01"), ("characters", "chapter_02")])
            self.assertEqual(result.execution.resumedChapters, [])
            self.assertEqual(result.execution.executedChapters, ["chapter_01", "chapter_02"])

    async def test_different_kinds_can_be_started_concurrently_without_shared_file_conflict(self):
        with TemporaryDirectory() as temporary_dir:
            base = prepare_asset_project(Path(temporary_dir))
            calls: list[tuple[str, str]] = []

            async def fake_call_llm(request):
                identity = request_identity(request)
                calls.append(identity)
                await asyncio.sleep(0)
                return llm_asset_response(identity[0])

            with patch("server.assets.service.get_project_base", return_value=base), \
                 patch("server.assets.service.read_checked_episode_texts", return_value=checked_episode_rows()), \
                 patch("server.assets.service.read_prompt", side_effect=fake_prompt), \
                 patch("server.assets.service.call_llm", side_effect=fake_call_llm):
                await asyncio.gather(
                    extract_chapter_asset_records(Path(temporary_dir), "P1", "characters"),
                    extract_chapter_asset_records(Path(temporary_dir), "P1", "props"),
                )

            self.assertEqual([chapter for kind, chapter in calls if kind == "characters"], ["chapter_01", "chapter_02"])
            self.assertEqual([chapter for kind, chapter in calls if kind == "props"], ["chapter_01", "chapter_02"])
            self.assertFalse((base / "records" / "chapter_asset_extract.json").exists())

    async def test_failed_kind_resumes_from_its_last_completed_chapter(self):
        with TemporaryDirectory() as temporary_dir:
            base = prepare_asset_project(Path(temporary_dir))
            original_records = [{"id": "old-record", "name": "旧正式记录"}]
            original_true_sources = [{
                "id": "PROP-OLD_v01",
                "asset_id": "PROP-OLD",
                "version_id": "PROP-OLD_v01",
                "name": "旧正式道具",
                "status": "confirmed",
            }]
            write_json(base / "records" / "props_extract.json", original_records)
            write_json(base / "true_sources" / "props.json", original_true_sources)
            first_calls: list[tuple[str, str]] = []

            async def fail_props_second_chapter(request):
                kind, chapter_id = request_identity(request)
                first_calls.append((kind, chapter_id))
                if kind == "props" and chapter_id == "chapter_02":
                    raise ValueError("模拟失败")
                return llm_asset_response(kind)

            with patch("server.assets.service.get_project_base", return_value=base), \
                 patch("server.assets.service.read_checked_episode_texts", return_value=checked_episode_rows()), \
                 patch("server.assets.service.read_prompt", side_effect=fake_prompt), \
                 patch("server.assets.service.call_llm", side_effect=fail_props_second_chapter):
                with self.assertRaisesRegex(ValueError, "按章道具资产提取 chapter_02 失败"):
                    await extract_chapter_asset_records(Path(temporary_dir), "P1", "props")

            self.assertEqual(json.loads((base / "records" / "props_extract.json").read_text(encoding="utf-8")), original_records)
            self.assertEqual(json.loads((base / "true_sources" / "props.json").read_text(encoding="utf-8")), original_true_sources)

            second_calls: list[tuple[str, str]] = []

            async def resume_call(request):
                identity = request_identity(request)
                second_calls.append(identity)
                return llm_asset_response(identity[0])

            with patch("server.assets.service.get_project_base", return_value=base), \
                 patch("server.assets.service.read_checked_episode_texts", return_value=checked_episode_rows()), \
                 patch("server.assets.service.read_prompt", side_effect=fake_prompt), \
                 patch("server.assets.service.call_llm", side_effect=resume_call):
                result = await extract_chapter_asset_records(Path(temporary_dir), "P1", "props")

            self.assertEqual(second_calls, [("props", "chapter_02")])
            self.assertEqual(result.execution.resumedChapters, ["chapter_01"])
            self.assertEqual(result.execution.executedChapters, ["chapter_02"])
            checkpoint_dir = base / "records" / "chapter_asset_checkpoints"
            self.assertFalse(any(checkpoint_dir.glob("*.json")))

    async def test_overwrite_mode_ignores_existing_assets(self):
        with TemporaryDirectory() as temporary_dir:
            base = prepare_asset_project(Path(temporary_dir))
            write_json(base / "true_sources" / "characters.json", [{
                "id": "CHAR-OLD_v01",
                "asset_id": "CHAR-OLD",
                "version_id": "CHAR-OLD_v01",
                "name": "旧角色",
                "selected_image": "/selected/old.png",
                "status": "confirmed",
            }])

            async def empty_response(request):
                kind, _ = request_identity(request)
                return llm_asset_response(kind)

            with patch("server.assets.service.get_project_base", return_value=base), \
                 patch("server.assets.service.read_checked_episode_texts", return_value=checked_episode_rows()), \
                 patch("server.assets.service.read_prompt", side_effect=fake_prompt), \
                 patch("server.assets.service.call_llm", side_effect=empty_response):
                await extract_chapter_asset_records(Path(temporary_dir), "P1", "characters", mode="overwrite")

            self.assertEqual(json.loads((base / "true_sources" / "characters.json").read_text(encoding="utf-8")), [])


def prepare_asset_project(base: Path) -> Path:
    episodes_dir = base / "artifacts" / "script_check" / "episodes"
    episodes_dir.mkdir(parents=True)
    (episodes_dir / "EP01.txt").write_text("第1集\n正文一", encoding="utf-8")
    (episodes_dir / "EP02.txt").write_text("第2集\n正文二", encoding="utf-8")
    workflow_dir = base / "artifacts" / "story_workflow"
    write_json(workflow_dir / "story_map.json", {
        "chapter_map": [
            {"chapter_id": "chapter_01", "episode_range": "EP01"},
            {"chapter_id": "chapter_02", "episode_range": "EP02"},
        ],
    })
    for index in (1, 2):
        write_json(workflow_dir / "chapter_summary" / f"chapter_summary_{index:02d}.json", {
            "chapter_id": f"chapter_{index:02d}",
            "episode_range": f"EP{index:02d}",
            "production_context": [],
        })
    return base


def checked_episode_rows() -> list[dict[str, str]]:
    return [
        {"episodeId": "EP01", "title": "第1集", "text": "第1集\n正文一"},
        {"episodeId": "EP02", "title": "第2集", "text": "第2集\n正文二"},
    ]


def fake_prompt(prompt_id: str) -> dict:
    return {
        "content": "{{当前章节编号}}\n{{当前章节剧本}}\n{{章节生产上下文}}\n{{已有资产索引}}",
        "version": {"id": f"test-{prompt_id}"},
    }


def request_identity(request) -> tuple[str, str]:
    kind = str(request.stageId).removeprefix("asset_extract_chapter_")
    system_prompt = request.messages[0].content
    match = re.search(r"chapter_\d+", system_prompt)
    return kind, match.group(0) if match else ""


def llm_asset_response(kind: str) -> dict:
    return {
        "choices": [{"message": {"content": json.dumps({kind: []}, ensure_ascii=False)}}],
    }


if __name__ == "__main__":
    unittest.main()
