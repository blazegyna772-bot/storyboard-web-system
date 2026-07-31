from __future__ import annotations

import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from fastapi import HTTPException

from server.story_workflow.models import RunWorkflowNodeBody, WorkflowArtifact
from server.story_workflow.service import (
    build_series_constraints,
    chapter_partition_stats,
    clean_storyboard_source_metadata_in_output,
    compact_asset_index_rows,
    count_storyboard_blocks,
    filter_video_blocks_for_request,
    load_current_chapter_summary_for_context,
    merge_video_prompt_output,
    mark_scoped_workflow_artifact_stale,
    normalize_chapter_summary_output,
    normalize_episode_scene_output,
    normalize_planning_output,
    normalize_storyboard_design_output,
    normalize_video_prompt_output,
    previous_video_block_context,
    production_chapter_map_text,
    remove_stale_chapter_summaries,
    render_template,
    require_node,
    require_node_dependencies,
    require_prompt_variables,
    summarize_variables_for_log,
    strip_storyboard_source_metadata,
    write_integrated_scene_summary_outputs,
    write_scoped_workflow_output,
)


def episode_rows(count: int) -> list[dict[str, str]]:
    return [
        {"episodeId": f"EP{index:02d}", "title": f"第{index}集", "text": f"第{index}集正文"}
        for index in range(1, count + 1)
    ]


def artifact(node_id: str, output: dict) -> WorkflowArtifact:
    node = require_node(node_id)
    return WorkflowArtifact(nodeId=node.id, title=node.title, status="done", output=output)


def story_map_payload(chapter_map: list[dict]) -> dict:
    return {
        "series_narrative": "全剧围绕主角身份变化推进。",
        "genre_analysis": "古装情感短剧。",
        "world_setting_analysis": "架空古代府邸环境。",
        "art_direction_analysis": "以克制的府邸秩序和人物身份差异建立视觉层级。",
        "director_direction_analysis": "强调近景表演和关系压迫感。",
        "style_pack_guidance": "优先选择克制写实的古装风格包。",
        "chapter_map": chapter_map,
    }


class StoryPlanningOutputTests(unittest.TestCase):
    def test_story_map_assigns_ids_and_requires_complete_continuous_coverage(self):
        episodes = episode_rows(6)
        output = normalize_planning_output("story_map", story_map_payload([
            {"episode_range": "EP01-EP03", "chapter_note": "前段", "visual_note": "前段主场域"},
            {"episode_range": "EP04-EP06", "chapter_note": "后段", "visual_note": "后段主场域"},
        ]), episodes)

        self.assertEqual(output["chapter_map"][0]["chapter_id"], "chapter_01")
        self.assertEqual(output["chapter_map"][1]["chapter_id"], "chapter_02")

        with self.assertRaisesRegex(ValueError, "遗漏 EP03"):
            normalize_planning_output("story_map", story_map_payload([
                {"episode_range": "EP01-EP02", "chapter_note": "前段", "visual_note": "前段主场域"},
                {"episode_range": "EP04-EP06", "chapter_note": "后段", "visual_note": "后段主场域"},
            ]), episodes)

        with self.assertRaisesRegex(ValueError, "重复 EP03"):
            normalize_planning_output("story_map", story_map_payload([
                {"episode_range": "EP01-EP03", "chapter_note": "前段", "visual_note": "前段主场域"},
                {"episode_range": "EP03-EP06", "chapter_note": "后段", "visual_note": "后段主场域"},
            ]), episodes)

    def test_downstream_story_map_input_excludes_human_style_analysis(self):
        result = production_chapter_map_text({
            "story_map": artifact("story_map", story_map_payload([
                {
                    "chapter_id": "chapter_01",
                    "episode_range": "EP01-EP06",
                    "chapter_note": "单章",
                    "visual_note": "统一主场域",
                },
            ])),
        })

        self.assertIn('"chapter_map"', result)
        self.assertIn('"visual_note"', result)
        self.assertNotIn("genre_analysis", result)
        self.assertNotIn("director_direction_analysis", result)
        self.assertNotIn("style_pack_guidance", result)

    def test_new_story_map_removes_only_stale_chapter_context_files(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            chapter_dir = base / "chapter_summary"
            chapter_dir.mkdir()
            for name in (
                "chapter_summary_01.json",
                "chapter_summary_01.meta.json",
                "chapter_summary_02.json",
                "chapter_summary_02.meta.json",
                "unrelated.json",
            ):
                (chapter_dir / name).write_text("{}", encoding="utf-8")

            remove_stale_chapter_summaries(base, {
                "chapter_map": [{"chapter_id": "chapter_01"}],
            })

            self.assertTrue((chapter_dir / "chapter_summary_01.json").exists())
            self.assertTrue((chapter_dir / "chapter_summary_01.meta.json").exists())
            self.assertFalse((chapter_dir / "chapter_summary_02.json").exists())
            self.assertFalse((chapter_dir / "chapter_summary_02.meta.json").exists())
            self.assertTrue((chapter_dir / "unrelated.json").exists())

    def test_old_planning_fields_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "输出字段不符合当前结构"):
            normalize_planning_output("character_summary", {
                "character_flows": [{"character": "阿青", "states": []}],
                "review_notes": [],
            }, episode_rows(4))

    def test_chapter_context_scope_must_stay_inside_current_chapter(self):
        episodes = episode_rows(6)
        with self.assertRaisesRegex(ValueError, "范围超出当前章节"):
            normalize_chapter_summary_output({
                "chapter_id": "chapter_01",
                "episode_range": "EP01-EP03",
                "production_context": [
                    {"target": "阿青", "scope": "EP03-EP04", "note": "跨出当前章节"},
                ],
            }, {
                "chapter_id": "chapter_01",
                "episode_range": "EP01-EP03",
                "episode_ids": ["EP01", "EP02", "EP03"],
            }, episodes)

    def test_chapter_receives_all_series_constraints(self):
        artifacts = {
            "character_summary": artifact("character_summary", {
                "character_constraints": [
                    {"target": "阿青", "scope": "EP01-EP02", "note": "当前章相关"},
                    {"target": "王妃", "scope": "EP05-EP06", "note": "其他章"},
                ],
            }),
            "continuity": artifact("continuity", {
                "visual_continuity": [
                    {"target": "花盆", "scope": "EP02-EP04", "note": "与当前章相交"},
                ],
            }),
        }
        result = build_series_constraints(artifacts)

        self.assertEqual([item["target"] for item in result["character_constraints"]], ["阿青", "王妃"])
        self.assertEqual([item["target"] for item in result["visual_continuity"]], ["花盆"])

    def test_chapter_node_rejects_old_dependency_outputs(self):
        dependencies = {
            "story_map": artifact("story_map", story_map_payload([])),
            "character_summary": artifact("character_summary", {"character_flows": []}),
            "continuity": artifact("continuity", {"visual_continuity": []}),
        }
        with self.assertRaisesRegex(ValueError, "全集角色生产约束"):
            require_node_dependencies(require_node("chapter_summary"), dependencies)

    def test_planning_inputs_are_rendered_in_prompt_template(self):
        template = Path("rulepacks/default/story_workflow_story_map/prompt.md").read_text(encoding="utf-8")
        prompt = render_template(template, {
            "目标章节数": "4",
            "章节划分统计": "全文：1000字\nEP01：1000字",
            "全集剧本": "第1集正文",
        })
        self.assertIn("第1集正文", prompt)
        self.assertNotIn("{{", prompt)

    def test_story_map_prompt_honors_user_target_chapter_count(self):
        prompt = Path("rulepacks/default/story_workflow_story_map/prompt.md").read_text(encoding="utf-8")

        self.assertIn("用户指定目标章节数时，严格按指定数量划分", prompt)
        self.assertIn("用户未指定章节数时", prompt)
        self.assertNotIn("指定目标章节数的优先级低于", prompt)

    def test_chapter_partition_stats_lists_total_and_each_episode(self):
        stats = chapter_partition_stats(episode_rows(2))
        self.assertIn("全文：10字", stats)
        self.assertIn("EP01：5字", stats)
        self.assertIn("EP02：5字", stats)

    def test_story_map_input_summary_displays_target_value_directly(self):
        summary = summarize_variables_for_log({
            "全集剧本": "第1集正文",
            "目标章节数": "未指定",
            "章节划分统计": "全文：5字",
        }, require_node("story_map"))

        self.assertIn("目标章节数:未指定", summary)
        self.assertNotIn("目标章节数:3字", summary)

    def test_asset_index_keeps_base_asset_id_separate_from_version_id(self):
        with TemporaryDirectory() as temporary_dir:
            path = Path(temporary_dir) / "characters.json"
            path.write_text(json.dumps([{
                "id": "CHAR-AQ_v02",
                "asset_id": "CHAR-AQ",
                "version_id": "CHAR-AQ_v02",
                "name": "阿青-囚服版",
                "base_name": "阿青",
            }], ensure_ascii=False), encoding="utf-8")

            rows = compact_asset_index_rows(path, "角色")

            self.assertEqual(rows[0]["asset_id"], "CHAR-AQ")
            self.assertEqual(rows[0]["version_id"], "CHAR-AQ_v02")

    def test_planning_prompt_rejects_missing_required_variables(self):
        with self.assertRaises(HTTPException) as raised:
            require_prompt_variables(require_node("chapter_summary"), "{{当前章节剧本}}")
        self.assertIn("当前章节编号", str(raised.exception.detail))
        self.assertIn("全集生产约束", str(raised.exception.detail))


class StoryboardPipelineTests(unittest.TestCase):
    def test_storyboard_source_metadata_is_removed_without_touching_body_markers(self):
        source_text = "\n".join([
            "第1集：重逢",
            "1-2 【内 大殿角落 日】",
            "人物：沈知微、顾明远",
            "场景数：2场",
            "情绪定位：压抑",
            "核心冲突：旧情未断",
            "△沈知微跟着走出大殿。",
            "顾明远 OS：这是木簪。",
            "——本集完——",
        ])

        cleaned = strip_storyboard_source_metadata(source_text)

        self.assertEqual(cleaned, "△沈知微跟着走出大殿。\n顾明远 OS：这是木簪。\n——本集完——")

        existing_output = clean_storyboard_source_metadata_in_output({
            "video_blocks": [{
                "block_id": "VB001",
                "source_text": "人物：沈知微、顾明远\n△沈知微跟着走出大殿。",
                "end_state": "二人离席",
            }],
        })
        self.assertEqual(existing_output["video_blocks"][0]["source_text"], "△沈知微跟着走出大殿。")

    def test_storyboard_block_count_reads_all_scoped_outputs(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            storyboard_dir = base / "storyboard_design"
            storyboard_dir.mkdir()
            (storyboard_dir / "EP01_SC01.json").write_text(json.dumps({
                "video_blocks": [{"block_id": "VB001"}, {"block_id": "VB002"}],
            }), encoding="utf-8")
            (storyboard_dir / "EP01_SC02.json").write_text(json.dumps({
                "video_blocks": [{"block_id": "VB001"}],
            }), encoding="utf-8")
            (storyboard_dir / "EP01_SC02.meta.json").write_text(json.dumps({
                "status": "done",
            }), encoding="utf-8")

            self.assertEqual(count_storyboard_blocks(base), 3)

    def test_episode_context_loads_existing_chapter_artifact_for_selected_episode(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            chapter_dir = base / "chapter_summary"
            chapter_dir.mkdir()
            (chapter_dir / "chapter_summary_01.json").write_text(json.dumps({
                "chapter_id": "chapter_01",
                "episode_range": "EP01-EP02",
                "production_context": [{"target": "阿青", "scope": "EP01-EP02", "note": "连续状态"}],
            }, ensure_ascii=False), encoding="utf-8")
            (chapter_dir / "chapter_summary_01.meta.json").write_text(json.dumps({
                "nodeId": "chapter_summary",
                "title": "章节生产上下文",
                "chapterId": "chapter_01",
                "status": "done",
            }, ensure_ascii=False), encoding="utf-8")
            artifacts = {
                "story_map": artifact("story_map", story_map_payload([{
                    "chapter_id": "chapter_01",
                    "episode_range": "EP01-EP02",
                    "chapter_note": "前章",
                    "visual_note": "前章",
                }])),
            }

            context = load_current_chapter_summary_for_context(
                base,
                artifacts,
                episode_rows(2),
                RunWorkflowNodeBody(nodeId="episode_summary", episodeId="EP01"),
            )

            self.assertEqual(context["chapter_summary"].status, "done")
            self.assertEqual(context["chapter_summary"].output["chapter_id"], "chapter_01")

    def test_integrated_episode_output_requires_every_scene_once(self):
        variables = {
            "当前集编号": "EP01",
            "当前集场次列表": "SC01：第一场\nSC02：第二场",
        }
        parsed = {
            "episode_id": "EP01",
            "scene_summaries": [
                {"scene_id": "SC02", "scene_flow": {"narrative": "第二场"}},
                {"scene_id": "SC01", "scene_flow": {"narrative": "第一场"}},
            ],
        }

        _, scene_output = normalize_episode_scene_output(parsed, variables)

        self.assertEqual([item["scene_id"] for item in scene_output["scene_summaries"]], ["SC01", "SC02"])
        with self.assertRaisesRegex(ValueError, "遗漏 SC02"):
            normalize_episode_scene_output({
                "episode_id": "EP01",
                "scene_summaries": [{"scene_id": "SC01", "scene_flow": {"narrative": "第一场"}}],
            }, variables)

    def test_integrated_episode_writes_each_scene_to_its_own_artifact(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            write_integrated_scene_summary_outputs(
                base,
                "EP01",
                {
                    "scene_summaries": [
                        {"episode_id": "EP01", "scene_id": "SC01", "scene_flow": {"narrative": "第一场"}},
                        {"episode_id": "EP01", "scene_id": "SC02", "scene_flow": {"narrative": "第二场"}},
                    ],
                },
                "2026-01-01T00:00:00+00:00",
                "集场一体输入",
                "完整模型输出",
            )

            first = json.loads((base / "scene_summary" / "EP01_SC01.json").read_text(encoding="utf-8"))
            second = json.loads((base / "scene_summary" / "EP01_SC02.json").read_text(encoding="utf-8"))
            self.assertEqual(first["scene_id"], "SC01")
            self.assertEqual(second["scene_id"], "SC02")
            self.assertNotIn("scene_summaries", first)

    def test_changed_upstream_marks_scoped_downstream_artifact_stale_without_deleting_output(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            existing = WorkflowArtifact(
                nodeId="video_prompt",
                title="视频提示词",
                status="done",
                output={"episode_id": "EP01", "scene_id": "SC01", "video_prompts": [{"block_id": "VB001", "prompt": "旧提示词"}]},
                rawText="旧模型输出",
            )
            write_scoped_workflow_output(base, existing, "EP01", "SC01")

            mark_scoped_workflow_artifact_stale(base, "video_prompt", "EP01", "SC01", "分块规划已更新。")

            output = json.loads((base / "video_prompt" / "EP01_SC01.json").read_text(encoding="utf-8"))
            meta = json.loads((base / "video_prompt" / "EP01_SC01.meta.json").read_text(encoding="utf-8"))
            self.assertEqual(output["video_prompts"][0]["prompt"], "旧提示词")
            self.assertEqual(meta["status"], "error")
            self.assertEqual(meta["error"], "分块规划已更新。")

    def test_storyboard_design_normalizes_current_scope_and_rejects_invalid_duration(self):
        output = normalize_storyboard_design_output({
            "episode_id": "错误集",
            "scene_id": "错误场",
            "video_blocks": [{
                "block_id": "VB001",
                "source_text": "原文",
                "estimated_seconds": 12,
                "end_state": "人物停在门口",
                "flow_overrides": {"asset_refs": [{"asset_id": "CHAR-A", "version_id": "CHAR-A_v01"}]},
            }],
        }, {"当前集编号": "EP03", "当前场编号": "SC02"})

        self.assertEqual(output["episode_id"], "EP03")
        self.assertEqual(output["scene_id"], "SC02")
        self.assertEqual(output["block_max_seconds"], 15)
        with self.assertRaisesRegex(ValueError, "1-15 秒"):
            normalize_storyboard_design_output({
                "video_blocks": [{
                    "block_id": "VB001",
                    "source_text": "原文",
                    "estimated_seconds": 16,
                    "end_state": "结束",
                }],
            }, {"当前集编号": "EP01", "当前场编号": "SC01"})

    def test_invalid_requested_video_block_does_not_fall_back_to_full_scene(self):
        output = {
            "episode_id": "EP01",
            "scene_id": "SC01",
            "video_blocks": [{"block_id": "VB001"}, {"block_id": "VB002"}],
        }

        with self.assertRaisesRegex(ValueError, "请求的视频块不存在"):
            filter_video_blocks_for_request({}, output, RunWorkflowNodeBody(nodeId="video_prompt", blockId="VB999"))

    def test_previous_block_context_is_available_without_previous_prompt(self):
        output = {
            "video_blocks": [
                {"block_id": "VB001", "end_state": "阿青站在门内", "flow_overrides": {"space_state": "门内"}},
                {"block_id": "VB002", "end_state": "阿青走出门"},
            ],
        }

        context = previous_video_block_context(output, "VB002")

        self.assertEqual(context["block_id"], "VB001")
        self.assertEqual(context["end_state"], "阿青站在门内")

    def test_video_prompt_uses_block_asset_refs_and_targeted_merge_preserves_other_blocks(self):
        plan = json.dumps({
            "episode_id": "EP01",
            "scene_id": "SC01",
            "video_blocks": [{
                "block_id": "VB002",
                "flow_overrides": {
                    "asset_refs": [{"display_name": "阿青", "asset_id": "CHAR-A", "version_id": "CHAR-A_v01"}],
                },
            }],
        }, ensure_ascii=False)
        normalized = normalize_video_prompt_output({
            "video_prompts": [{
                "block_id": "VB002",
                "prompt": "新版提示词",
                "asset_refs": [{"display_name": "错误资产", "asset_id": "FAKE", "version_id": "FAKE_v01"}],
            }],
        }, plan)
        existing = artifact("video_prompt", {
            "episode_id": "EP01",
            "scene_id": "SC01",
            "video_prompts": [
                {"block_id": "VB001", "prompt": "人工保留提示词", "asset_refs": []},
                {"block_id": "VB002", "prompt": "旧提示词", "asset_refs": []},
                {"block_id": "VB999", "prompt": "旧分块残留", "asset_refs": []},
            ],
        })

        merged = merge_video_prompt_output(existing, normalized, valid_block_ids=["VB001", "VB002"])

        self.assertEqual(normalized["video_prompts"][0]["asset_refs"][0]["asset_id"], "CHAR-A")
        self.assertEqual(merged["video_prompts"][0]["prompt"], "人工保留提示词")
        self.assertEqual(merged["video_prompts"][1]["prompt"], "新版提示词")
        self.assertEqual([item["block_id"] for item in merged["video_prompts"]], ["VB001", "VB002"])


if __name__ == "__main__":
    unittest.main()
