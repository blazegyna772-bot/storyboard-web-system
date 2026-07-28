from __future__ import annotations

import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from fastapi import HTTPException

from server.story_workflow.models import WorkflowArtifact
from server.story_workflow.service import (
    build_series_constraints,
    chapter_partition_stats,
    normalize_chapter_summary_output,
    normalize_planning_output,
    production_chapter_map_text,
    remove_stale_chapter_summaries,
    render_template,
    require_node,
    require_node_dependencies,
    require_prompt_variables,
    summarize_variables_for_log,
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

    def test_planning_prompt_rejects_missing_required_variables(self):
        with self.assertRaises(HTTPException) as raised:
            require_prompt_variables(require_node("chapter_summary"), "{{当前章节剧本}}")
        self.assertIn("当前章节编号", str(raised.exception.detail))
        self.assertIn("全集生产约束", str(raised.exception.detail))


if __name__ == "__main__":
    unittest.main()
