from __future__ import annotations

import hashlib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from server.episode_context.service import (
    build_episode_context_document,
    episode_context_stale_reason,
    render_story_context_text,
    story_arc_for_episode,
)
from server.storage.json_io import write_json


class EpisodeContextCompilerTests(unittest.TestCase):
    def test_compiler_filters_global_constraints_to_current_episode(self):
        payload = {
            "projectId": "PRJ-1",
            "episode": {"episodeId": "EP02", "title": "第二集", "text": "第二集正文"},
            "chapter": {
                "chapter_id": "chapter_01",
                "episode_range": "EP01-EP03",
                "chapter_note": "身份冲突升级",
                "visual_note": "冷色府邸",
            },
            "storyArc": {"arc_id": "ARC01", "title": "身份试探", "episode_ids": ["EP01", "EP02", "EP03"]},
            "sources": {
                "story_map": {"output": {
                    "series_narrative": "身份错位贯穿全剧",
                    "art_direction_analysis": "古装写实",
                    "world_setting_analysis": "架空府邸",
                }, "meta": {"updatedAt": "1", "confirmedAt": "2"}},
                "screenplay_analysis": {"output": {
                    "story_arcs": [{"arc_id": "ARC01", "title": "身份试探", "episode_ids": ["EP01", "EP02", "EP03"], "synopsis": "身份冲突逐步建立。"}],
                }, "meta": {}, "contentDigest": "screenplay-1"},
                "project_direction": {"output": {
                    "direction_brief": "克制近景",
                    "arc_guidance": [
                        {"arc_id": "ARC01", "guidance": "团团在试探中保留退路，王妃维持公开威压。"},
                    ],
                }, "meta": {}, "contentDigest": "direction-1"},
                "project_art_direction": {"output": {
                    "schema_version": "series-project-art-direction/v3",
                    "art_direction_brief": "府邸秩序严整，身份层级通过材质与色彩区分。",
                }, "meta": {}, "contentDigest": "art-1"},
                "character_summary": {"output": {"character_constraints": [
                    {"target": "团团", "scope": "EP01-EP03", "note": "保持村居版"},
                    {"target": "王妃", "scope": "EP04", "note": "后章出现"},
                ]}, "meta": {"updatedAt": "1", "confirmedAt": "2"}},
                "continuity": {"output": {"visual_continuity": [
                    {"target": "木簪", "scope": "EP02-EP05", "note": "仍在手中"},
                ]}, "meta": {"updatedAt": "1", "confirmedAt": "2"}},
                "chapter_summary": {"output": {"production_context": [
                    {"target": "空间", "scope": "EP01-EP02", "note": "人物由左向右进入"},
                ]}, "meta": {"updatedAt": "1", "confirmedAt": "2"}},
            },
            "assetSnapshot": {"sourceDigest": "asset-1", "compiledAt": "3", "assets": {"characters": [{"displayName": "团团"}]}},
            "projectVisual": {"id": "3d_guoman", "label": "3D 国漫", "adapters": {"storyboard": "3D 国漫故事板"}},
        }

        result = build_episode_context_document(payload)

        self.assertEqual([row["target"] for row in result["storyContext"]["characterConstraints"]], ["团团"])
        self.assertEqual([row["target"] for row in result["storyContext"]["continuityConstraints"]], ["木簪"])
        self.assertEqual(result["storyContext"]["arcGuidance"], "团团在试探中保留退路，王妃维持公开威压。")
        self.assertIn("【导演总指导】克制近景", result["storyContextText"])
        self.assertIn("【美术总指导】府邸秩序严整", result["storyContextText"])
        self.assertIn("【项目视觉制式】3D 国漫", result["storyContextText"])
        self.assertIn("【本章导演指导：ARC01 · 身份试探】", result["storyContextText"])
        self.assertIn("【章节共享信息】", result["storyContextText"])

    def test_snapshot_stale_check_covers_script_sources_and_assets(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            workflow = base / "artifacts" / "story_workflow"
            refs = {}
            for node_id in ("story_map", "character_summary", "continuity"):
                meta = {"reviewStatus": "confirmed", "updatedAt": f"{node_id}-1", "confirmedAt": f"{node_id}-2"}
                write_json(workflow / f"{node_id}.meta.json", meta)
                refs[node_id] = {"updatedAt": meta["updatedAt"], "confirmedAt": meta["confirmedAt"]}
            chapter_meta = {"reviewStatus": "confirmed", "updatedAt": "chapter-1", "confirmedAt": "chapter-2"}
            write_json(workflow / "chapter_summary" / "chapter_summary_01.meta.json", chapter_meta)
            refs["chapter_summary"] = {"updatedAt": "chapter-1", "confirmedAt": "chapter-2"}
            write_json(base / "artifacts" / "episode_assets" / "EP01.json", {"sourceDigest": "asset-1"})
            direction_path = base / "artifacts" / "series" / "project-direction.json"
            screenplay_analysis_path = base / "artifacts" / "series" / "screenplay-analysis.json"
            write_json(screenplay_analysis_path, {"schema_version": "series-screenplay-analysis/v2", "story_arcs": [{"arc_id": "ARC01", "episode_ids": ["EP01"]}]})
            screenplay_analysis_digest = hashlib.sha256(screenplay_analysis_path.read_bytes()).hexdigest()
            write_json(direction_path, {"schema_version": "series-project-direction/v3", "direction_brief": "克制", "arc_guidance": [{"arc_id": "ARC01", "guidance": "保持克制。"}]})
            direction_digest = hashlib.sha256(direction_path.read_bytes()).hexdigest()
            art_path = base / "artifacts" / "series" / "project-art-direction.json"
            write_json(art_path, {"schema_version": "series-project-art-direction/v3", "art_direction_brief": "克制层级"})
            art_digest = hashlib.sha256(art_path.read_bytes()).hexdigest()
            script = "正式剧本"
            snapshot = {
                "episodeId": "EP01",
                "scriptDigest": hashlib.sha256(script.encode("utf-8")).hexdigest(),
                "sourceRefs": refs,
                "assetSnapshotRef": {"sourceDigest": "asset-1"},
                "storyContext": {"chapterId": "chapter_01"},
            }
            snapshot["sourceRefs"]["project_direction"] = {"contentDigest": direction_digest}
            snapshot["sourceRefs"]["screenplay_analysis"] = {"contentDigest": screenplay_analysis_digest}
            snapshot["sourceRefs"]["project_art_direction"] = {"contentDigest": art_digest}

            self.assertEqual(episode_context_stale_reason(base, snapshot, script), "")
            self.assertIn("剧本", episode_context_stale_reason(base, snapshot, "变更后的剧本"))
            write_json(workflow / "continuity.meta.json", {"reviewStatus": "unreviewed"})
            self.assertIn("连续性", episode_context_stale_reason(base, snapshot, script))

    def test_render_keeps_section_heading_for_list_context(self):
        text = render_story_context_text({
            "seriesNarrative": "",
            "chapterNarrative": "",
            "directorGuidance": "",
            "artGuidance": "",
            "worldGuidance": "",
            "visualGuidance": "",
            "characterConstraints": [{"target": "团团", "scope": "EP01", "note": "村居版"}],
            "continuityConstraints": [],
            "chapterContexts": [],
        })
        self.assertTrue(text.startswith("【角色约束】\n- 团团"))

    def test_story_arc_lookup_rejects_overlapping_arc_coverage(self):
        analysis = {"story_arcs": [
            {"arc_id": "ARC01", "episode_ids": ["EP01"]},
            {"arc_id": "ARC02", "episode_ids": ["EP01"]},
        ]}

        with self.assertRaisesRegex(ValueError, "同时属于多个"):
            story_arc_for_episode(analysis, "EP01")


if __name__ == "__main__":
    unittest.main()
