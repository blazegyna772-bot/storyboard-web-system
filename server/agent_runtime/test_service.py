from __future__ import annotations

import asyncio
import json
import os
import shutil
import unittest
from jsonschema import Draft202012Validator
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from server.agent_runtime.service import (
    CODEX_EVENT_STREAM_LIMIT,
    acknowledge_current_asset_catalog,
    apply_asset_catalog_chat_updates,
    apply_continuity_resolutions,
    codex_capabilities,
    codex_output_schema,
    compact_event,
    create_agent_run,
    create_agent_chat_session,
    append_agent_chat_message,
    build_agent_chat_prompt,
    build_agent_chat_turn_prompt,
    build_series_agent_prompt,
    chat_formal_context,
    chat_context_sources,
    derive_runtime_coverage,
    derive_live_progress,
    execute_agent_chat_turn,
    execute_agent_run,
    get_agent_run,
    get_formal_series_artifact,
    get_series_pipeline_state,
    isolated_codex_environment,
    load_host_provider_profile,
    load_stored_agent_provider_profile,
    list_agent_chat_sessions,
    merge_continuity_candidate_revision,
    normalize_candidate_output,
    review_agent_run,
    sanitize_sensitive_message,
    save_formal_project_art_direction,
    save_formal_project_direction,
    save_formal_screenplay_analysis,
    series_agent_generation_schema,
    validate_agent_output,
    validate_run_parameters,
)
from server.agent_runtime.series_pipeline import compile_continuity_view, contract_payload, materialize_asset_catalog, materialize_series_update, normalized_scene_manifest, resolve_run_scope, resolve_stage_sources, source_manifest_digest, stage_schema, validate_asset_candidate_warnings, validate_stage_output
from server.storage.json_io import read_json, write_json


class FakeVersionProcess:
    returncode = 0

    async def communicate(self):
        return b"codex-cli test", b""


async def mock_version_process(*args, **kwargs):
    return FakeVersionProcess()


class FakeAgentStdin:
    def write(self, value):
        self.value = value

    async def drain(self):
        return None

    def close(self):
        return None


class FailingAgentStdout:
    async def readline(self):
        raise asyncio.LimitOverrunError("event exceeds the configured stream limit", 0)


class FailingAgentProcess:
    def __init__(self):
        self.stdin = FakeAgentStdin()
        self.stdout = FailingAgentStdout()
        self.returncode = None
        self.terminated = False
        self.killed = False

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def kill(self):
        self.killed = True
        self.returncode = -9

    async def wait(self):
        return self.returncode


class BufferedAgentStdout:
    def __init__(self, events):
        self.lines = [
            (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")
            for event in events
        ]

    async def readline(self):
        return self.lines.pop(0) if self.lines else b""


class SuccessfulAgentProcess:
    def __init__(self, events):
        self.stdin = FakeAgentStdin()
        self.stdout = BufferedAgentStdout(events)
        self.returncode = None

    async def wait(self):
        self.returncode = 0
        return 0


async def no_codex_features(*args, **kwargs):
    return set()


def write_checked_episode(base: Path, episode_id: str, *scenes: tuple[str, str]) -> Path:
    episode_number = int(episode_id.removeprefix("EP"))
    rows = [f"第{episode_number}集"]
    for scene_number, (setting, body) in enumerate(scenes or (("房间", "△动作"),), start=1):
        rows.extend([f"{episode_number}-{scene_number} 【内 {setting} 日】", body])
    path = base / "artifacts" / "script_check" / "episodes" / f"{episode_id}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(rows), encoding="utf-8")
    return path


class AgentRuntimeTests(unittest.TestCase):
    def test_new_chat_contract_ignores_legacy_sessions(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            legacy = base / "artifacts" / "agent_chat" / "chat-legacy"
            current = base / "artifacts" / "agent_chat" / "chat-current"
            legacy.mkdir(parents=True)
            current.mkdir(parents=True)
            write_json(legacy / "session.json", {"schemaVersion": "series-agent-chat/v1", "sessionId": "chat-legacy", "updatedAt": "2026-01-02"})
            write_json(current / "session.json", {"schemaVersion": "series-agent-chat/v2", "sessionId": "chat-current", "updatedAt": "2026-01-01"})
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                sessions = list_agent_chat_sessions(base, "P")
            self.assertEqual([row["sessionId"] for row in sessions], ["chat-current"])

    def test_chat_prompt_injects_formal_artifact_without_requiring_mcp_read(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", minimal_screenplay_output())
            prompt = build_agent_chat_prompt(
                {"projectId": "P", "stage": "series-screenplay", "messages": [{"role": "user", "content": "补一句"}], "context": {}},
                chat_formal_context(base, "series-screenplay"),
            )
            self.assertIn("App 已锁定的当前正式阶段产物", prompt)
            self.assertIn("小禾在房间里决定离开", prompt)
            self.assertIn("无需先调用 `read_series_artifact`", prompt)

    def test_chat_turn_prompt_only_sends_new_user_message_after_resume(self):
        prompt = build_agent_chat_turn_prompt({
            "context": {"focusLabel": "全剧梗概"},
            "messages": [
                {"role": "user", "content": "旧问题"},
                {"role": "assistant", "content": "旧回答"},
                {"role": "user", "content": "新问题"},
            ],
        })
        self.assertIn("新问题", prompt)
        self.assertNotIn("旧问题", prompt)
    def test_series_prompt_names_every_required_formal_artifact(self):
        prompt = build_series_agent_prompt(
            "series-assets",
            {"sources": [], "revision": {"mode": "formal_revision", "baseArtifact": "asset-catalog"}},
            "只补充遗漏资产",
            Path("candidate-output.json"),
            "RUN-1",
            {},
        )

        self.assertIn("`screenplay-analysis`", prompt)
        self.assertIn("`project-art-direction`", prompt)
        self.assertIn("每一项都属于运行覆盖硬门禁", prompt)

    def test_series_prompt_uses_thin_agent_route_and_skill_contract(self):
        prompt = build_series_agent_prompt(
            "series-screenplay",
            {"sources": [], "revision": {"mode": "initial"}, "scope": {"taskEpisodeIds": ["EP01"]}},
            "",
            Path("candidate-output.json"),
            "RUN-1",
            {},
        )

        self.assertIn("screenplay-analyst.yaml / series-analysis", prompt)
        self.assertIn('"skills": [', prompt)
        self.assertNotIn('"responsibilities":', prompt)
        self.assertNotIn('"boundaries":', prompt)
        self.assertIn("不改写、续写或优化剧本", prompt)
        self.assertIn("首次通读每集一次", prompt)

    def test_capabilities_report_project_chat_sessions(self):
        provider_profile = {
            "providerName": "app-provider",
            "provider": {"base_url": "https://app.invalid/v1", "env_key": "STORYBOARD_AGENT_API_KEY"},
            "model": "test-model",
            "apiKey": "app-secret",
        }
        with patch("server.agent_runtime.service.resolve_codex_executable", return_value="codex"), patch(
            "server.agent_runtime.service.load_host_provider_profile", return_value=provider_profile
        ), patch("server.agent_runtime.service.asyncio.create_subprocess_exec", new=mock_version_process):
            capabilities = asyncio.run(codex_capabilities())
        self.assertTrue(capabilities["runnable"])
        self.assertTrue(capabilities["interactiveSessions"])
        self.assertTrue(capabilities["providerConfigured"])

    def test_capabilities_require_app_provider_even_when_codex_exists(self):
        with patch("server.agent_runtime.service.resolve_codex_executable", return_value="codex"), patch(
            "server.agent_runtime.service.load_host_provider_profile",
            side_effect=RuntimeError("尚未配置 App Agent Provider。"),
        ):
            capabilities = asyncio.run(codex_capabilities())
        self.assertTrue(capabilities["codexFound"])
        self.assertFalse(capabilities["runnable"])
        self.assertFalse(capabilities["providerConfigured"])
        self.assertIn("App Agent Provider", capabilities["blockedReason"])

    def test_chat_session_persists_messages_and_read_only_rules(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                session = create_agent_chat_session(base, "P", "series-assets", "资产讨论")
                updated = append_agent_chat_message(base, "P", session["sessionId"], "这个版本为什么存在？", {
                    "projectName": "试跑项目",
                    "stage": "series-assets",
                    "stageLabel": "全集资产",
                    "assetId": "CHAR-001",
                    "versionId": "CHAR-001-V01",
                    "focusLabel": "故事世界",
                    "focusPath": "series_analysis.story_world",
                })
            prompt = build_agent_chat_prompt(updated)
        self.assertEqual(updated["status"], "queued")
        self.assertEqual(updated["messages"][0]["role"], "user")
        self.assertIn("这个版本为什么存在", prompt)
        self.assertIn("场记阶段不得修改正式产物", prompt)
        self.assertIn("不得修改或生成 asset_id", prompt)
        self.assertIn("CHAR-001-V01", prompt)
        self.assertIn("故事世界", prompt)
        self.assertIn("series_analysis.story_world", prompt)

    def test_asset_chat_updates_business_content_without_touching_ids_or_images(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "artifacts" / "series" / "asset-catalog.json", {
                "project_id": "P",
                "assets": {
                    "characters": [{
                        "asset_id": "CHAR-0001", "name": "团团", "aliases": [], "basic_description": "幼女", "sources": [],
                        "versions": [{
                            "version_id": "CHAR-0001-V01", "name": "默认版", "brief_description": "旧简述", "design_description": "旧设计", "version_trigger": "", "sources": [],
                            "reference_images": [{"id": "IMG-1", "label": "正式图", "url": "/ref.png", "path": "assets/candidates/characters/CHAR-0001_ref.png"}],
                            "selected_reference_image": "/ref.png",
                        }],
                    }],
                    "scenes": [], "props": [],
                },
            })
            with patch("server.agent_runtime.service.get_project_base", return_value=base), patch("server.assets.series_catalog.get_project_base", return_value=base):
                applied = apply_asset_catalog_chat_updates(base, "P", [
                    {"scope": "asset", "key": "CHAR-0001", "field": "name", "value": "团团郡主"},
                    {"scope": "version", "key": "CHAR-0001-V01", "field": "design_description", "value": "新的生产设计说明"},
                ])
            catalog = read_json(base / "artifacts" / "series" / "asset-catalog.json", {})
            asset = catalog["assets"]["characters"][0]
            version = asset["versions"][0]
            self.assertEqual(applied, ["CHAR-0001 的名称", "CHAR-0001-V01 的生产设计说明"])
            self.assertEqual(asset["asset_id"], "CHAR-0001")
            self.assertEqual(version["version_id"], "CHAR-0001-V01")
            self.assertEqual(version["reference_images"][0]["id"], "IMG-1")
            self.assertEqual(version["selected_reference_image"], "/ref.png")

    def test_chat_context_uses_locked_script_instead_of_input_draft(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P"})
            input_path = base / "input" / "episodes" / "EP01.txt"
            input_path.parent.mkdir(parents=True)
            input_path.write_text("原始分集稿", encoding="utf-8")
            checked_path = write_checked_episode(base, "EP01")

            sources = chat_context_sources(base)

            self.assertIn(checked_path, sources)
            self.assertNotIn(input_path, sources)

    def test_screenplay_chat_can_apply_a_targeted_update_without_reanalysis(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目"})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", minimal_screenplay_output())
            isolated_home = base / "isolated-home"
            isolated_home.mkdir()

            async def spawn_process(*args, **kwargs):
                output_path = Path(args[args.index("--output-last-message") + 1])
                write_json(output_path, {
                    "reply": "已按你的要求修正第一集梗概。",
                    "updates": [{"scope": "episode", "key": "EP01", "field": "synopsis", "value": "修正后的第一集梗概。"}],
                })
                return SuccessfulAgentProcess([])

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                session = create_agent_chat_session(base, "P", "series-screenplay", "修正分析")
                append_agent_chat_message(base, "P", session["sessionId"], "把第一集梗概改准确", {})
                with patch("server.agent_runtime.service.isolated_codex_environment", return_value=(isolated_home, {}, {})), patch(
                    "server.agent_runtime.service.codex_feature_names", new=no_codex_features
                ), patch("server.agent_runtime.service.asyncio.create_subprocess_exec", new=spawn_process):
                    asyncio.run(execute_agent_chat_turn(base, "P", session["sessionId"], "codex"))

            artifact = read_json(base / "artifacts" / "series" / "screenplay-analysis.json", {})
            session_record = read_json(base / "artifacts" / "agent_chat" / session["sessionId"] / "session.json", {})
            self.assertEqual(artifact["episode_summaries"][0]["synopsis"], "修正后的第一集梗概。")
            self.assertEqual(session_record["messages"][-1]["appliedUpdates"], ["EP01 的梗概"])
            self.assertEqual(session_record["status"], "idle")

    def test_direction_chat_can_apply_a_targeted_update(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目"})
            write_checked_episode(base, "EP01")
            analysis = minimal_screenplay_output()
            analysis["story_arcs"] = [{"arc_id": "ARC01", "title": "开端", "episode_ids": ["EP01"], "synopsis": "开端。"}]
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", analysis)
            write_json(base / "artifacts" / "series" / "project-direction.json", {
                "schema_version": "series-project-direction/v3",
                "direction_brief": "原导演总指导。",
                "arc_guidance": [{"arc_id": "ARC01", "guidance": "原篇章指导。"}],
            })
            isolated_home = base / "isolated-home"
            isolated_home.mkdir()

            async def spawn_process(*args, **kwargs):
                output_path = Path(args[args.index("--output-last-message") + 1])
                write_json(output_path, {
                    "reply": "已修正第一篇章的导演指导。",
                    "updates": [{"scope": "story_arc", "key": "ARC01", "field": "guidance", "value": "修正后的篇章指导。"}],
                })
                return SuccessfulAgentProcess([])

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                session = create_agent_chat_session(base, "P", "series-direction", "修正导演指导")
                append_agent_chat_message(base, "P", session["sessionId"], "把 ARC01 的指导改准确", {})
                with patch("server.agent_runtime.service.isolated_codex_environment", return_value=(isolated_home, {}, {})), patch(
                    "server.agent_runtime.service.codex_feature_names", new=no_codex_features
                ), patch("server.agent_runtime.service.asyncio.create_subprocess_exec", new=spawn_process):
                    asyncio.run(execute_agent_chat_turn(base, "P", session["sessionId"], "codex"))

            artifact = read_json(base / "artifacts" / "series" / "project-direction.json", {})
            self.assertEqual(artifact["arc_guidance"][0]["guidance"], "修正后的篇章指导。")
            self.assertEqual(read_json(base / "artifacts" / "series" / "project-direction.meta.json", {})["modifiedBy"], "agent-chat")

    def test_art_direction_chat_can_replace_the_formal_brief(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {"visualStandard": "3d_guoman"}})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", minimal_screenplay_output())
            write_json(base / "artifacts" / "series" / "project-art-direction.json", {
                "schema_version": "series-project-art-direction/v3",
                "art_direction_brief": "原美术总指导。",
            })
            write_json(base / "artifacts" / "series" / "project-direction.json", {"direction_brief": "不可读取。"})
            isolated_home = base / "isolated-home"
            isolated_home.mkdir()

            async def spawn_process(*args, **kwargs):
                workspace = Path(kwargs["cwd"])
                self.assertFalse((workspace / "series_context" / "artifacts" / "series" / "project-direction.json").exists())
                output_path = Path(args[args.index("--output-last-message") + 1])
                write_json(output_path, {
                    "reply": "已更新正式项目美术总指导。",
                    "updates": [{"scope": "series", "key": "", "field": "art_direction_brief", "value": "【时代与地域】遵循明确时代和地域依据。\n【视觉秩序】统一轮廓、材质与色彩层级。"}],
                })
                return SuccessfulAgentProcess([])

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                session = create_agent_chat_session(base, "P", "series-art", "修正美术指导")
                append_agent_chat_message(base, "P", session["sessionId"], "把正式美术总指导改成这两项", {})
                with patch("server.agent_runtime.service.isolated_codex_environment", return_value=(isolated_home, {}, {})), patch(
                    "server.agent_runtime.service.codex_feature_names", new=no_codex_features
                ), patch("server.agent_runtime.service.asyncio.create_subprocess_exec", new=spawn_process):
                    asyncio.run(execute_agent_chat_turn(base, "P", session["sessionId"], "codex"))

            artifact = read_json(base / "artifacts" / "series" / "project-art-direction.json", {})
            self.assertIn("【时代与地域】", artifact["art_direction_brief"])
            self.assertEqual(read_json(base / "artifacts" / "series" / "project-art-direction.meta.json", {})["modifiedBy"], "agent-chat")

    def test_manual_screenplay_edit_keeps_formal_result_valid(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目"})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.meta.json", {"status": "ready", "revision": 2})
            artifact = minimal_screenplay_output()
            artifact["series_analysis"]["themes"] = ["成长", "选择"]

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                saved = save_formal_screenplay_analysis(base, "P", artifact)

            meta = read_json(base / "artifacts" / "series" / "screenplay-analysis.meta.json", {})
            self.assertEqual(saved["series_analysis"]["themes"], ["成长", "选择"])
            self.assertEqual(meta["status"], "ready")
            self.assertEqual(meta["revision"], 3)
            self.assertEqual(meta["modifiedBy"], "user")

    def test_live_progress_reports_real_episode_reads_and_targeted_verification(self):
        with TemporaryDirectory() as temporary:
            events = Path(temporary) / "events.jsonl"
            rows = [
                {"type": "item.completed", "item": {"type": "mcp_tool_call", "tool": "read_episode_batch", "arguments": {"episode_ids": ["EP01", "EP02"]}}},
                {"type": "item.completed", "item": {"type": "mcp_tool_call", "tool": "read_series_artifact", "arguments": {"artifact": "asset-catalog"}}},
                {"type": "item.started", "item": {"type": "mcp_tool_call", "tool": "search_series_text", "arguments": {"queries": ["玉佩"]}}},
                {"type": "item.completed", "item": {"type": "mcp_tool_call", "tool": "search_series_text", "arguments": {"queries": ["玉佩"]}}},
            ]
            events.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8")
            progress = derive_live_progress(events, {
                "status": "running",
                "context": {"sources": [
                    {"path": "artifacts/script_check/episodes/EP01.txt"},
                    {"path": "artifacts/script_check/episodes/EP02.txt"},
                    {"path": "artifacts/series/asset-catalog.json"},
                ]},
            })
            self.assertEqual(progress["phase"], "verification")
            self.assertEqual(progress["episodesRead"], 2)
            self.assertEqual(progress["artifactReads"], ["asset-catalog"])
            self.assertEqual(progress["currentAction"], "执行剧本定向核验")

    def test_run_uses_large_event_limit_and_stops_process_after_stream_failure(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "artifacts" / "delivery" / "EP01.edit-manifest.json", {"episodeId": "EP01"})
            isolated_home = base / "isolated-home"
            isolated_home.mkdir()
            spawned: dict[str, object] = {}

            async def spawn_process(*args, **kwargs):
                spawned["kwargs"] = kwargs
                spawned["process"] = FailingAgentProcess()
                return spawned["process"]

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "delivery-review", "EP01", "", "")
                with patch("server.agent_runtime.service.isolated_codex_environment", return_value=(isolated_home, {}, {})), patch(
                    "server.agent_runtime.service.codex_feature_names", new=no_codex_features
                ), patch("server.agent_runtime.service.asyncio.create_subprocess_exec", new=spawn_process):
                    asyncio.run(execute_agent_run(base, "P", "delivery-review", run["runId"], "codex"))
                detail = get_agent_run(base, "P", "delivery-review", run["runId"])

            self.assertEqual(spawned["kwargs"]["limit"], CODEX_EVENT_STREAM_LIMIT)
            self.assertTrue(spawned["process"].terminated)
            self.assertFalse(spawned["process"].killed)
            self.assertEqual(detail["status"], "execution_failed")
            self.assertIn("event exceeds the configured stream limit", detail["error"])

    def test_successful_series_run_auto_materializes_without_review_document(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {"visualStandard": "3d_guoman"}})
            write_checked_episode(base, "EP01", ("房间", "△小禾决定离开。"))
            isolated_home = base / "isolated-home"
            isolated_home.mkdir()
            output = minimal_screenplay_output()
            output.pop("schema_version")
            events = [
                mcp_event("get_series_manifest", {}),
                mcp_event("read_episode_batch", {"episode_ids": ["EP01"]}),
            ]

            async def spawn_process(*args, **kwargs):
                output_path = Path(args[args.index("--output-last-message") + 1])
                write_json(output_path, output)
                return SuccessfulAgentProcess(events)

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-screenplay", "", "", "")
                with patch("server.agent_runtime.service.isolated_codex_environment", return_value=(isolated_home, {}, {})), patch(
                    "server.agent_runtime.service.codex_feature_names", new=no_codex_features
                ), patch("server.agent_runtime.service.asyncio.create_subprocess_exec", new=spawn_process):
                    asyncio.run(execute_agent_run(base, "P", "series-screenplay", run["runId"], "codex"))
                detail = get_agent_run(base, "P", "series-screenplay", run["runId"])

            self.assertEqual(detail["status"], "completed")
            self.assertEqual(detail["reviewStatus"], "confirmed")
            self.assertEqual(detail["formalizationMode"], "automatic")
            self.assertTrue((base / "artifacts" / "series" / "screenplay-analysis.json").is_file())
            self.assertFalse((base / "artifacts" / "agent_runs" / "series-screenplay" / run["runId"] / "review.md").exists())

    def test_run_locks_source_hashes_and_never_becomes_formal_automatically(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "artifacts" / "episode_context" / "EP01.json", {"episodeId": "EP01", "storyContext": {"summary": "上下文"}})
            write_json(base / "artifacts" / "episode_panels" / "EP01.json", {"episodeId": "EP01", "panels": []})
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "episode-review", "EP01", "", "检查连续性")
                detail = get_agent_run(base, "P", "episode-review", run["runId"])
            self.assertEqual(run["reviewStatus"], "unreviewed")
            self.assertEqual(len(detail["context"]["sources"]), 2)
            self.assertTrue(all(len(row["sha256"]) == 64 for row in detail["context"]["sources"]))
            self.assertIn('"episodeId": "EP01"', detail["prompt"])
            self.assertIn("shell_tool", detail["runtimeSecurity"]["disabledFeatures"])
            self.assertEqual(detail["runtimeSecurity"]["agentTools"], "none")
            locked_source = base / "artifacts" / "agent_runs" / "episode-review" / run["runId"] / "workspace" / "artifacts" / "episode_context" / "EP01.json"
            self.assertTrue(locked_source.is_file())
            original_locked_content = locked_source.read_text(encoding="utf-8")
            write_json(base / "artifacts" / "episode_context" / "EP01.json", {"changed": True})
            self.assertEqual(locked_source.read_text(encoding="utf-8"), original_locked_content)

    def test_series_screenplay_run_uses_raw_locked_scripts_and_production_contract(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            write_checked_episode(base, "EP01")
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-screenplay", "", "", "完整分析故事")
                detail = get_agent_run(base, "P", "series-screenplay", run["runId"])
            self.assertIn("get_series_manifest", detail["prompt"])
            self.assertIn("read_episode_batch", detail["prompt"])
            self.assertIn("全集剧本分析", detail["prompt"])
            self.assertIn("故事理解", detail["prompt"])
            self.assertNotIn("第一集", detail["prompt"])
            self.assertEqual(detail["runtimeSecurity"]["agentTools"], "series-context-mcp")
            self.assertEqual(detail["parameters"], {})
            self.assertIn('"current_episode_ids": [', detail["prompt"])
            self.assertNotIn("output_language", detail["context"]["professionalTask"])
            self.assertNotIn("projectLanguage", detail["context"])
            self.assertNotIn('"task_id":', detail["prompt"])
            task_schema_path = Path(__file__).resolve().parents[2] / "production-system" / "skills" / "screenplay-analysis" / "references" / "screenplay-analysis-task.schema.json"
            task_schema = json.loads(task_schema_path.read_text(encoding="utf-8"))
            self.assertEqual(list(Draft202012Validator(task_schema).iter_errors(detail["context"]["professionalTask"])), [])
            locked_script = base / "artifacts" / "agent_runs" / "series-screenplay" / run["runId"] / "workspace" / "artifacts" / "script_check" / "episodes" / "EP01.txt"
            self.assertTrue(locked_script.is_file())
            locked_project = base / "artifacts" / "agent_runs" / "series-screenplay" / run["runId"] / "workspace" / "project.json"
            self.assertFalse(locked_project.exists())
            self.assertNotIn("project.json", [row["path"] for row in detail["context"]["sources"]])

    def test_candidate_revision_locks_previous_candidate_and_requires_instruction(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            write_checked_episode(base, "EP01")
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                original = create_agent_run(base, "P", "series-screenplay", "", "", "")
                original_directory = base / "artifacts" / "agent_runs" / "series-screenplay" / original["runId"]
                write_json(original_directory / "candidate-output.json", {"story_overview": "旧候选"})
                original["status"] = "completed"
                write_json(original_directory / "run.json", original)
                with self.assertRaisesRegex(ValueError, "必须填写明确的修订要求"):
                    create_agent_run(base, "P", "series-screenplay", "", "", "", base_run_id=original["runId"])
                revision = create_agent_run(base, "P", "series-screenplay", "", "", "修正故事概要", base_run_id=original["runId"])
                detail = get_agent_run(base, "P", "series-screenplay", revision["runId"])

            self.assertEqual(detail["runMode"], "candidate_revision")
            self.assertEqual(detail["baseRunId"], original["runId"])
            self.assertEqual(detail["context"]["professionalTask"]["mode"], "revision")
            self.assertEqual(detail["context"]["professionalTask"]["prior_analysis_ref"], "artifacts/series/revision-base.json")
            self.assertEqual(detail["context"]["professionalTask"]["prior_episode_ids"], [])
            self.assertEqual(detail["context"]["professionalTask"]["project_requirements"], "修正故事概要")
            self.assertTrue((base / "artifacts" / "agent_runs" / "series-screenplay" / revision["runId"] / "workspace" / "artifacts" / "series" / "revision-base.json").is_file())
            self.assertIn("read_series_artifact` 读取 `revision-base", detail["prompt"])
            self.assertIn("不得为了处理不同字段反复整份读取", detail["prompt"])

    def test_formal_revision_uses_current_artifact_as_baseline(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", {"project_id": "P"})
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                revision = create_agent_run(base, "P", "series-screenplay", "", "", "把题材标签改为古装奇幻")
                detail = get_agent_run(base, "P", "series-screenplay", revision["runId"])

            self.assertEqual(detail["runMode"], "formal_revision")
            self.assertEqual(detail["baseArtifact"], "screenplay-analysis")
            self.assertEqual(detail["context"]["professionalTask"]["mode"], "revision")
            self.assertEqual(detail["context"]["professionalTask"]["prior_analysis_ref"], "artifacts/series/screenplay-analysis.json")
            self.assertEqual(detail["context"]["professionalTask"]["prior_episode_ids"], [])
            self.assertEqual(detail["context"]["professionalTask"]["project_requirements"], "把题材标签改为古装奇幻")
            self.assertIn("read_series_artifact` 读取 `screenplay-analysis", detail["prompt"])

    def test_fresh_restart_excludes_current_artifact_and_uses_initial_contract(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            write_checked_episode(base, "EP01")
            current = base / "artifacts" / "series" / "screenplay-analysis.json"
            write_json(current, {"project_id": "P", "series_analysis": {"full_story_synopsis": "旧结果"}})
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                restarted = create_agent_run(base, "P", "series-screenplay", "", "", "", fresh_start=True)
                detail = get_agent_run(base, "P", "series-screenplay", restarted["runId"])

            self.assertTrue(detail["freshStart"])
            self.assertEqual(detail["runMode"], "initial")
            self.assertEqual(detail["context"]["professionalTask"]["mode"], "initial")
            self.assertNotIn("artifacts/series/screenplay-analysis.json", [row["path"] for row in detail["context"]["sources"]])
            self.assertFalse((base / "artifacts" / "agent_runs" / "series-screenplay" / restarted["runId"] / "workspace" / "artifacts" / "series" / "screenplay-analysis.json").exists())

    def test_asset_fresh_restart_excludes_current_catalog(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {"visualStandard": "3d_guoman"}})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", {"schema_version": "series-screenplay-analysis/v2"})
            write_json(base / "artifacts" / "series" / "project-art-direction.json", {"schema_version": "series-project-art-direction/v3"})
            write_json(base / "artifacts" / "series" / "asset-catalog.json", {"schema_version": "series-asset-catalog/v1", "assets": {}})
            write_json(base / "artifacts" / "series" / "continuity-sheet.json", {"scenes": []})
            write_json(base / "asset_usage.json", {"assignments": []})
            write_json(base / "asset_states.json", {"events": []})
            write_json(base / "artifacts" / "episode_assets" / "EP01.json", {"assets": {}})
            (base / "assets" / "candidates" / "characters").mkdir(parents=True)
            (base / "assets" / "candidates" / "characters" / "old.png").write_bytes(b"old")
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                session = create_agent_chat_session(base, "P", "series-assets", "旧资产讨论")
                restarted = create_agent_run(base, "P", "series-assets", "", "", "", fresh_start=True)
                detail = get_agent_run(base, "P", "series-assets", restarted["runId"])

            self.assertTrue(detail["freshStart"])
            self.assertEqual(detail["runMode"], "initial")
            self.assertNotIn("artifacts/series/asset-catalog.json", [row["path"] for row in detail["context"]["sources"]])
            self.assertFalse((base / "artifacts" / "agent_runs" / "series-assets" / restarted["runId"] / "workspace" / "artifacts" / "series" / "asset-catalog.json").exists())
            self.assertFalse((base / "artifacts" / "series" / "continuity-sheet.json").exists())
            self.assertFalse((base / "asset_usage.json").exists())
            self.assertFalse((base / "asset_states.json").exists())
            self.assertFalse((base / "artifacts" / "episode_assets").exists())
            self.assertFalse((base / "assets" / "candidates").exists())
            self.assertFalse((base / "artifacts" / "agent_chat" / session["sessionId"]).exists())

    def test_successful_fresh_restart_creates_replacement_chat_session(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            write_checked_episode(base, "EP01")
            isolated_home = base / "isolated-home"
            isolated_home.mkdir()
            output = minimal_screenplay_output()
            output.pop("schema_version")

            async def spawn_process(*args, **kwargs):
                output_path = Path(args[args.index("--output-last-message") + 1])
                write_json(output_path, output)
                return SuccessfulAgentProcess([
                    mcp_event("get_series_manifest", {}),
                    mcp_event("read_episode_batch", {"episode_ids": ["EP01"]}),
                ])

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-screenplay", "", "", "", fresh_start=True)
                with patch("server.agent_runtime.service.isolated_codex_environment", return_value=(isolated_home, {}, {})), patch(
                    "server.agent_runtime.service.codex_feature_names", new=no_codex_features
                ), patch("server.agent_runtime.service.asyncio.create_subprocess_exec", new=spawn_process):
                    asyncio.run(execute_agent_run(base, "P", "series-screenplay", run["runId"], "codex"))
                detail = get_agent_run(base, "P", "series-screenplay", run["runId"])

            session_id = detail.get("replacementChatSessionId", "")
            self.assertTrue(session_id)
            session = read_json(base / "artifacts" / "agent_chat" / session_id / "session.json", {})
            self.assertEqual(session["stage"], "series-screenplay")
            self.assertEqual(session["title"], "剧本分析讨论")

    def test_agent_environment_uses_app_provider_and_ignores_host_config(self):
        with TemporaryDirectory() as temporary:
            host_codex_home = Path(temporary) / "host-codex"
            host_codex_home.mkdir()
            (host_codex_home / "config.toml").write_text(
                '\n'.join(
                    [
                        'model_provider = "test-provider"',
                        'model = "test-model"',
                        '[model_providers.test-provider]',
                        'name = "test-provider"',
                        'base_url = "https://example.invalid/coding"',
                        'wire_api = "responses"',
                        'env_key = "TEST_PROVIDER_KEY"',
                        'requires_openai_auth = false',
                        '[mcp_servers.should_not_copy]',
                        'command = "forbidden"',
                    ]
                )
                + '\n',
                encoding="utf-8",
            )
            (host_codex_home / "skills" / "private-skill").mkdir(parents=True)
            with patch("server.agent_runtime.service.load_stored_agent_provider_profile", return_value=None), patch.dict(
                os.environ,
                {
                    "CODEX_HOME": str(host_codex_home),
                    "HOME": str(Path.home()),
                    "USERPROFILE": str(Path.home()),
                    "TEST_PROVIDER_KEY": "provider-secret",
                    "STORYBOARD_AGENT_API_KEY": "app-secret",
                    "STORYBOARD_AGENT_BASE_URL": "https://app.invalid/v1",
                    "STORYBOARD_AGENT_MODEL": "app-model",
                    "STORYBOARD_AGENT_PROVIDER_NAME": "app-provider",
                    "UNRELATED_PRIVATE_SECRET": "must-not-pass",
                },
                clear=True,
            ):
                isolated_home, environment, profile = isolated_codex_environment("codex.exe")
            try:
                isolated_codex_home = Path(environment["CODEX_HOME"])
                minimal_config = (isolated_codex_home / "config.toml").read_text(encoding="utf-8")
                self.assertNotEqual(isolated_codex_home, host_codex_home)
                self.assertFalse((isolated_codex_home / "skills").exists())
                self.assertNotIn("mcp_servers", minimal_config)
                self.assertNotIn("should_not_copy", minimal_config)
                self.assertEqual(environment["STORYBOARD_AGENT_API_KEY"], "app-secret")
                self.assertNotIn("TEST_PROVIDER_KEY", environment)
                self.assertNotIn("UNRELATED_PRIVATE_SECRET", environment)
                self.assertEqual(profile["providerName"], "app-provider")
                self.assertIn('base_url = "https://app.invalid/v1"', minimal_config)
                self.assertNotIn("https://example.invalid/coding", minimal_config)
            finally:
                shutil.rmtree(isolated_home, ignore_errors=True)

    def test_host_codex_provider_is_never_used_as_app_provider(self):
        with TemporaryDirectory() as temporary:
            host_codex_home = Path(temporary) / "host-codex"
            host_codex_home.mkdir()
            (host_codex_home / "config.toml").write_text(
                '\n'.join([
                    'model_provider = "host-provider"',
                    '[model_providers.host-provider]',
                    'base_url = "https://host.invalid/v1"',
                    'env_key = "HOST_PROVIDER_KEY"',
                ]) + '\n',
                encoding="utf-8",
            )
            with patch("server.agent_runtime.service.load_stored_agent_provider_profile", return_value=None), patch.dict(
                os.environ,
                {"CODEX_HOME": str(host_codex_home), "HOST_PROVIDER_KEY": "host-secret"},
                clear=True,
            ):
                with self.assertRaisesRegex(RuntimeError, "尚未配置 App Agent Provider"):
                    load_host_provider_profile()

    def test_series_context_mcp_is_required_in_isolated_config(self):
        with TemporaryDirectory() as temporary:
            host_codex_home = Path(temporary) / "host-codex"
            host_codex_home.mkdir()
            (host_codex_home / "config.toml").write_text(
                '\n'.join([
                    'model_provider = "test-provider"',
                    '[model_providers.test-provider]',
                    'name = "test-provider"',
                    'base_url = "https://example.invalid/coding"',
                    'wire_api = "responses"',
                    'env_key = "TEST_PROVIDER_KEY"',
                    'requires_openai_auth = false',
                ]) + '\n',
                encoding="utf-8",
            )
            context = Path(temporary) / "context"
            context.mkdir()
            with patch("server.agent_runtime.service.load_stored_agent_provider_profile", return_value=None), patch.dict(os.environ, {
                "CODEX_HOME": str(host_codex_home),
                "HOME": str(Path.home()),
                "USERPROFILE": str(Path.home()),
                "TEST_PROVIDER_KEY": "provider-secret",
                "STORYBOARD_AGENT_API_KEY": "app-secret",
                "STORYBOARD_AGENT_BASE_URL": "https://app.invalid/v1",
                "STORYBOARD_AGENT_MODEL": "app-model",
                "STORYBOARD_AGENT_PROVIDER_NAME": "app-provider",
            }, clear=True):
                isolated_home, environment, _ = isolated_codex_environment("codex.exe", stage="series-screenplay", context_root=context)
            try:
                config = (Path(environment["CODEX_HOME"]) / "config.toml").read_text(encoding="utf-8")
                self.assertIn("[mcp_servers.series_context]", config)
                self.assertIn("required = true", config)
                self.assertIn("startup_timeout_sec = 60", config)
                self.assertIn('PYTHONUTF8 = "1"', config)
                self.assertIn('PYTHONIOENCODING = "utf-8"', config)
                self.assertEqual(environment["PYTHONUTF8"], "1")
                self.assertEqual(environment["PYTHONIOENCODING"], "utf-8")
            finally:
                shutil.rmtree(isolated_home, ignore_errors=True)

    def test_app_provider_environment_overrides_host_codex_provider(self):
        with TemporaryDirectory() as temporary:
            host_codex_home = Path(temporary) / "host-codex"
            host_codex_home.mkdir()
            (host_codex_home / "config.toml").write_text(
                '\n'.join([
                    'model_provider = "host-provider"',
                    '[model_providers.host-provider]',
                    'name = "host-provider"',
                    'base_url = "https://host.invalid/v1"',
                    'wire_api = "responses"',
                    'env_key = "HOST_PROVIDER_KEY"',
                    'requires_openai_auth = true',
                ]) + '\n',
                encoding="utf-8",
            )
            with patch("server.agent_runtime.service.load_stored_agent_provider_profile", return_value=None), patch.dict(os.environ, {
                "CODEX_HOME": str(host_codex_home),
                "HOST_PROVIDER_KEY": "host-secret",
                "STORYBOARD_AGENT_API_KEY": "app-secret",
                "STORYBOARD_AGENT_BASE_URL": "https://app.invalid/v1",
                "STORYBOARD_AGENT_MODEL": "gpt-5.6-terra",
                "STORYBOARD_AGENT_WIRE_API": "responses",
                "STORYBOARD_AGENT_PROVIDER_NAME": "app-provider",
            }, clear=True):
                profile = load_host_provider_profile()
                self.assertEqual(profile["providerName"], "app-provider")
                self.assertEqual(profile["provider"]["base_url"], "https://app.invalid/v1")
                self.assertFalse(profile["provider"]["requires_openai_auth"])
                isolated_home, environment, _ = isolated_codex_environment("codex.exe")
            try:
                self.assertEqual(environment["STORYBOARD_AGENT_API_KEY"], "app-secret")
                self.assertNotIn("HOST_PROVIDER_KEY", environment)
            finally:
                shutil.rmtree(isolated_home, ignore_errors=True)

    def test_saved_app_provider_takes_priority_over_environment_and_host_provider(self):
        stored = {
            "providerName": "storyboard-app-provider",
            "provider": {
                "name": "Saved Provider",
                "base_url": "https://saved.example/v1",
                "wire_api": "responses",
                "env_key": "STORYBOARD_AGENT_API_KEY",
                "requires_openai_auth": False,
            },
            "model": "saved-model",
            "reasoningEffort": "high",
            "apiKey": "saved-secret",
        }
        with patch("server.agent_runtime.service.load_stored_agent_provider_profile", return_value=stored), patch.dict(
            os.environ,
            {"STORYBOARD_AGENT_API_KEY": "environment-secret"},
            clear=True,
        ):
            profile = load_host_provider_profile()
            isolated_home, environment, _ = isolated_codex_environment("codex.exe")
        try:
            self.assertEqual(profile["model"], "saved-model")
            self.assertEqual(environment["STORYBOARD_AGENT_API_KEY"], "saved-secret")
        finally:
            shutil.rmtree(isolated_home, ignore_errors=True)

    def test_only_validated_run_can_be_human_confirmed(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "artifacts" / "delivery" / "EP01.edit-manifest.json", {"episodeId": "EP01"})
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "delivery-review", "EP01", "", "")
                directory = base / "artifacts" / "agent_runs" / "delivery-review" / run["runId"]
                run["status"] = "completed"
                write_json(directory / "run.json", run)
                write_json(directory / "validation.json", {"status": "failed"})
                with self.assertRaises(ValueError):
                    review_agent_run(base, "P", "delivery-review", run["runId"], True)
                write_json(directory / "validation.json", {"status": "passed"})
                confirmed = review_agent_run(base, "P", "delivery-review", run["runId"], True)
            self.assertEqual(confirmed["reviewStatus"], "confirmed")

    def test_confirming_an_already_confirmed_run_is_idempotent(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "artifacts" / "delivery" / "EP01.edit-manifest.json", {"episodeId": "EP01"})
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "delivery-review", "EP01", "", "")
                directory = base / "artifacts" / "agent_runs" / "delivery-review" / run["runId"]
                run["status"] = "completed"
                run["reviewStatus"] = "confirmed"
                run["reviewedAt"] = "2026-08-11T13:54:37Z"
                write_json(directory / "run.json", run)
                write_json(directory / "validation.json", {"status": "passed"})

                confirmed = review_agent_run(base, "P", "delivery-review", run["runId"], True)

            self.assertEqual(confirmed["reviewStatus"], "confirmed")
            self.assertEqual(confirmed["reviewedAt"], "2026-08-11T13:54:37Z")

    def test_generic_agent_output_requires_evidence(self):
        failed = validate_agent_output({"summary": "ok", "suggestions": [{"target": "P01", "proposal": "改"}], "risks": []})
        passed = validate_agent_output({"summary": "ok", "suggestions": [{"target": "P01", "proposal": "改", "evidence": "原文"}], "risks": []})
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(passed["status"], "passed")

    def test_series_schemas_are_loaded_from_production_skills_and_dereferenced(self):
        screenplay = stage_schema("series-screenplay")
        assets = stage_schema("series-assets")
        self.assertEqual(screenplay["properties"]["schema_version"]["const"], "series-screenplay-analysis/v2")
        self.assertEqual(screenplay["$defs"]["story_arc"]["properties"]["arc_id"]["pattern"], "^ARC[0-9]{2,}$")
        self.assertNotIn("$ref", json.dumps(assets, ensure_ascii=False))
        self.assertNotIn("verification", assets["properties"])

    def test_stage_prompts_inline_specialized_business_rules(self):
        asset_contract = contract_payload("series-assets")
        continuity_contract = contract_payload("series-continuity")
        art_contract = contract_payload("series-art")

        self.assertIn("# 提取与版本规则", asset_contract)
        self.assertNotIn("# 提取与版本规则", art_contract)
        self.assertIn("# 场末连续性规则", continuity_contract)
        self.assertIn("# 继承与修订规则", continuity_contract)
        self.assertIn("# 后端消费契约", continuity_contract)

    def test_codex_schema_drops_provider_only_constraint_without_weakening_formal_schema(self):
        formal = stage_schema("series-screenplay")
        runtime = codex_output_schema(formal)

        self.assertIn("uniqueItems", json.dumps(formal, ensure_ascii=False))
        self.assertNotIn("uniqueItems", json.dumps(runtime, ensure_ascii=False))
        self.assertNotIn("type", formal["properties"]["schema_version"])
        self.assertEqual(runtime["properties"]["schema_version"]["type"], "string")

    def test_screenplay_generation_schema_excludes_program_owned_metadata(self):
        initial = series_agent_generation_schema("series-screenplay", "initial")
        incremental = series_agent_generation_schema("series-screenplay", "incremental")

        self.assertEqual(set(initial["properties"]), {"series_analysis", "episode_summaries", "story_arcs"})
        self.assertEqual(set(incremental["properties"]), {"series_analysis", "episode_summaries", "story_arcs"})
        self.assertNotIn("arc_id", initial["properties"]["story_arcs"]["items"]["properties"])
        self.assertNotIn("arc_id", incremental["properties"]["story_arcs"]["items"]["properties"])

    def test_art_generation_schema_excludes_program_owned_schema_version(self):
        runtime = series_agent_generation_schema("series-art", "initial")

        self.assertEqual(set(runtime["properties"]), {"art_direction_brief"})
        self.assertEqual(runtime["required"], ["art_direction_brief"])

    def test_asset_generation_schema_excludes_app_owned_metadata_and_reference_images(self):
        formal = stage_schema("series-assets")
        runtime = series_agent_generation_schema("series-assets", "initial")
        serialized = json.dumps(runtime, ensure_ascii=False)

        self.assertEqual(set(formal["properties"]), {"schema_version", "project_id", "mode", "source_context", "changes", "conflicts"})
        self.assertNotIn("assetDrafts", formal["properties"])
        self.assertNotIn("usageDrafts", formal["properties"])
        self.assertNotIn("stateDrafts", formal["properties"])
        self.assertEqual(set(runtime["properties"]), {"changes", "conflicts"})
        self.assertIn("reference_images", json.dumps(formal, ensure_ascii=False))
        self.assertNotIn("reference_images", serialized)
        self.assertNotIn("selected_reference_image", serialized)

    def test_asset_normalization_injects_locked_app_metadata(self):
        record = {
            "runId": "RUN-LOCKED",
            "projectId": "P",
            "runMode": "incremental",
            "instruction": "只补新增资产",
            "context": {
                "revision": {"mode": "incremental"},
                "scope": {"priorEpisodeIds": ["EP01"], "taskEpisodeIds": ["EP02"]},
            },
        }
        normalized = normalize_candidate_output(
            {"changes": {"characters": [], "scenes": [], "props": []}, "conflicts": []},
            "series-assets",
            record["context"],
            {},
            record,
        )

        self.assertEqual(normalized["schema_version"], "0.1")
        self.assertEqual(normalized["project_id"], "P")
        self.assertEqual(normalized["mode"], "incremental")
        self.assertEqual(normalized["source_context"], {
            "prior_coverage": ["EP01"],
            "current_coverage": ["EP02"],
            "screenplay_files": ["artifacts/script_check/episodes/EP02.txt"],
            "screenplay_analysis_ref": "artifacts/series/screenplay-analysis.json",
            "art_direction_ref": "artifacts/series/project-art-direction.json",
            "prior_catalog_ref": "artifacts/series/asset-catalog.json",
            "user_requirements": "只补新增资产",
        })

    def test_screenplay_normalization_injects_all_program_owned_metadata(self):
        professional = minimal_screenplay_output()
        professional.pop("schema_version")
        professional["story_arcs"][0].pop("arc_id")
        record = {
            "runId": "RUN-LOCKED",
            "projectId": "P",
            "runMode": "initial",
            "instruction": "完整分析",
            "parameters": {},
            "context": {
                "projectId": "P",
                "projectTitle": "测试项目",
                "revision": {"mode": "initial"},
                "scope": {"priorEpisodeIds": [], "taskEpisodeIds": ["EP01"]},
                "professionalTask": {"official_setting_refs": []},
            },
        }

        normalized = normalize_candidate_output(professional, "series-screenplay", record["context"], {}, record)

        self.assertEqual(normalized["schema_version"], "series-screenplay-analysis/v2")
        self.assertEqual(normalized["story_arcs"][0]["arc_id"], "ARC01")
        self.assertNotIn("project_id", normalized)
        self.assertNotIn("source_history", normalized)

    def test_incremental_screenplay_validation_requires_new_summaries_and_complete_story_arcs(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目"})
            write_checked_episode(base, "EP01")
            write_checked_episode(base, "EP02")
            current = minimal_screenplay_output()
            current["episode_summaries"] = [{"episode_id": "EP01", "title": "", "synopsis": "第一集。"}]
            current["story_arcs"] = [{"arc_id": "ARC01", "title": "开端", "episode_ids": ["EP01"], "synopsis": "开端。"}]
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", current)
            update = {
                "schema_version": "series-screenplay-analysis/v2",
                "artifact_type": "incremental_candidate",
                "series_analysis": current["series_analysis"],
                "episode_summaries": [{"episode_id": "EP02", "title": "", "synopsis": "第二集。"}],
                "story_arcs": [{"arc_id": "ARC01", "title": "延续", "episode_ids": ["EP02"], "synopsis": "延续。"}],
            }

            errors = validate_stage_output(update, "series-screenplay", base, "incremental", ["EP02"])

            self.assertTrue(any("剧情篇章" in error for error in errors))

            update["story_arcs"] = [{"arc_id": "ARC01", "title": "完整篇章", "episode_ids": ["EP01", "EP02"], "synopsis": "两集完整剧情。"}]
            self.assertEqual(validate_stage_output(update, "series-screenplay", base, "incremental", ["EP02"]), [])

    def test_incremental_screenplay_materialization_replaces_analysis_and_arcs_but_keeps_old_summaries(self):
        current = minimal_screenplay_output()
        current["episode_summaries"] = [{"episode_id": "EP01", "title": "第一集", "synopsis": "保留的旧分集梗概。"}]
        updated_analysis = {**current["series_analysis"], "full_story_synopsis": "补充后形成的完整全剧梗概。"}
        update = {
            "series_analysis": updated_analysis,
            "episode_summaries": [{"episode_id": "EP02", "title": "第二集", "synopsis": "新增的分集梗概。"}],
            "story_arcs": [{"arc_id": "ARC01", "title": "完整篇章", "episode_ids": ["EP01", "EP02"], "synopsis": "新的完整篇章。"}],
        }

        materialized = materialize_series_update("series-screenplay", current, update)
        self.assertEqual(materialized["series_analysis"], updated_analysis)
        self.assertEqual([row["episode_id"] for row in materialized["episode_summaries"]], ["EP01", "EP02"])
        self.assertEqual(materialized["episode_summaries"][0]["synopsis"], "保留的旧分集梗概。")
        self.assertEqual(materialized["story_arcs"], update["story_arcs"])

    def test_codex_schema_makes_optional_asset_fields_required_and_nullable_only_at_runtime(self):
        formal = stage_schema("series-assets")
        runtime = codex_output_schema(formal)
        formal_location = formal["$defs"]["source_location"]
        runtime_location = runtime["$defs"]["source_location"]

        self.assertEqual(formal_location["required"], ["source_ref"])
        self.assertEqual(set(runtime_location["required"]), {"source_ref", "episode_id", "scene_id"})
        self.assertEqual(runtime_location["properties"]["episode_id"]["type"], ["string", "null"])
        self.assertEqual(runtime_location["properties"]["scene_id"]["type"], ["string", "null"])
        self.assertIn("oneOf", formal["$defs"]["character_change"])
        self.assertNotIn("oneOf", runtime["$defs"]["character_change"])
        self.assertIn("anyOf", runtime["$defs"]["character_change"])
        self.assertIn("allOf", formal)
        self.assertNotIn("allOf", runtime)
        self.assertEqual(
            normalize_candidate_output(
                {"source_ref": "artifacts/script_check/episodes/EP01.txt", "episode_id": "EP01", "scene_id": None},
                "series-assets",
                {},
                {},
            ),
            {"source_ref": "artifacts/script_check/episodes/EP01.txt", "episode_id": "EP01"},
        )

    def test_candidate_normalization_preserves_required_nullable_continuity_fields(self):
        normalized = normalize_candidate_output(
            {
                "changes": {
                    "append_scenes": [{
                    "props": [{"state_at_end": {"holder_asset_id": None}}],
                    }],
                },
            },
            "series-continuity",
            {},
            {},
        )

        self.assertIsNone(normalized["changes"]["append_scenes"][0]["props"][0]["state_at_end"]["holder_asset_id"])

    def test_candidate_normalization_injects_direction_schema_version(self):
        normalized = normalize_candidate_output(
            {
                "direction_brief": "关系冲突保持克制观察。",
                "arc_guidance": [{"arc_id": "ARC01", "guidance": "关系仍处于试探阶段。"}],
            },
            "series-direction",
            {"revision": {"mode": "initial"}},
            {},
            {
                "runId": "RUN-LOCKED",
                "runMode": "initial",
                "instruction": "",
                "context": {"scope": {"taskEpisodeIds": ["EP01", "EP02"]}},
            },
        )

        self.assertEqual(normalized["schema_version"], "series-project-direction/v3")
        self.assertNotIn("source_history", normalized)

    def test_runtime_coverage_is_derived_from_completed_mcp_calls(self):
        with TemporaryDirectory() as temporary:
            events = Path(temporary) / "events.jsonl"
            rows = [
                mcp_event("get_series_manifest", {}),
                mcp_event("read_episode_batch", {"episode_ids": ["EP01", "EP02"]}),
                mcp_event("read_series_artifact", {"artifact": "screenplay-analysis"}),
            ]
            events.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
            context = {"sources": [
                {"path": "artifacts/script_check/episodes/EP01.txt", "sha256": "a" * 64},
                {"path": "artifacts/script_check/episodes/EP02.txt", "sha256": "b" * 64},
            ], "stage": "series-direction"}

            coverage = derive_runtime_coverage(events, context)

        self.assertTrue(coverage["complete"])
        self.assertEqual(coverage["readEpisodeIds"], ["EP01", "EP02"])
        self.assertEqual(coverage["analysisArtifacts"], ["screenplay-analysis"])

    def test_direction_runtime_coverage_needs_only_screenplay_analysis(self):
        with TemporaryDirectory() as temporary:
            events = Path(temporary) / "events.jsonl"
            events.write_text(json.dumps(mcp_event("read_series_artifact", {"artifact": "screenplay-analysis"})), encoding="utf-8")
            coverage = derive_runtime_coverage(events, {
                "stage": "series-direction",
                "sources": [{"path": "artifacts/series/screenplay-analysis.json", "sha256": "a" * 64}],
                "revision": {"mode": "initial"},
            })

        self.assertTrue(coverage["complete"])
        self.assertEqual(coverage["expectedEpisodeIds"], [])
        self.assertEqual(coverage["analysisArtifacts"], ["screenplay-analysis"])

    def test_successful_direction_run_auto_materializes_v3(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", minimal_screenplay_output())
            isolated_home = base / "isolated-home"
            isolated_home.mkdir()

            async def spawn_process(*args, **kwargs):
                output_path = Path(args[args.index("--output-last-message") + 1])
                write_json(output_path, {
                    "direction_brief": "始终从人物当下的行动目标组织观看。",
                    "arc_guidance": [{"arc_id": "ARC01", "guidance": "小禾尚未建立新生活，只能以离开旧生活为当前行动方向。"}],
                })
                return SuccessfulAgentProcess([
                    mcp_event("read_series_artifact", {"artifact": "screenplay-analysis"}),
                ])

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-direction", "", "", "")
                with patch("server.agent_runtime.service.isolated_codex_environment", return_value=(isolated_home, {}, {})), patch(
                    "server.agent_runtime.service.codex_feature_names", new=no_codex_features
                ), patch("server.agent_runtime.service.asyncio.create_subprocess_exec", new=spawn_process):
                    asyncio.run(execute_agent_run(base, "P", "series-direction", run["runId"], "codex"))
                detail = get_agent_run(base, "P", "series-direction", run["runId"])

            formal = read_json(base / "artifacts" / "series" / "project-direction.json", {})
            self.assertEqual(detail["reviewStatus"], "confirmed")
            self.assertEqual(detail["validation"]["status"], "passed")
            self.assertEqual(formal["schema_version"], "series-project-direction/v3")
            self.assertEqual(formal["arc_guidance"][0]["arc_id"], "ARC01")

    def test_art_runtime_coverage_allows_no_or_partial_targeted_screenplay_read(self):
        with TemporaryDirectory() as temporary:
            events = Path(temporary) / "events.jsonl"
            events.write_text("\n".join(json.dumps(row) for row in [
                mcp_event("read_series_artifact", {"artifact": "screenplay-analysis"}),
                mcp_event("read_episode_batch", {"episode_ids": ["EP02"]}),
            ]), encoding="utf-8")
            coverage = derive_runtime_coverage(events, {
                "stage": "series-art",
                "sources": [
                    {"path": "project.json", "sha256": "a" * 64},
                    {"path": "artifacts/series/screenplay-analysis.json", "sha256": "b" * 64},
                    {"path": "artifacts/script_check/episodes/EP01.txt", "sha256": "c" * 64},
                    {"path": "artifacts/script_check/episodes/EP02.txt", "sha256": "d" * 64},
                    {"path": "artifacts/script_check/episodes/EP03.txt", "sha256": "e" * 64},
                ],
                "revision": {"mode": "initial"},
            })

        self.assertTrue(coverage["complete"])
        self.assertEqual(coverage["expectedEpisodeIds"], ["EP01", "EP02", "EP03"])
        self.assertEqual(coverage["readEpisodeIds"], ["EP02"])
        self.assertEqual(coverage["analysisArtifacts"], ["screenplay-analysis"])

    def test_asset_candidate_revision_reads_baseline_without_rereading_episodes(self):
        with TemporaryDirectory() as temporary:
            events = Path(temporary) / "events.jsonl"
            rows = [
                mcp_event("get_series_manifest", {}),
                mcp_event("read_series_artifact", {"artifact": "screenplay-analysis"}),
                mcp_event("read_series_artifact", {"artifact": "project-art-direction"}),
                mcp_event("read_series_artifact", {"artifact": "revision-base"}),
            ]
            events.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
            coverage = derive_runtime_coverage(events, {
                "stage": "series-assets",
                "revision": {"mode": "candidate_revision"},
                "sources": [{"path": "artifacts/script_check/episodes/EP01.txt", "sha256": "a" * 64}],
            })

        self.assertTrue(coverage["complete"], coverage["errors"])
        self.assertEqual(coverage["readEpisodeIds"], [])
        self.assertIn("revision-base", coverage["analysisArtifacts"])

    def test_initial_asset_run_still_requires_locked_episode_reads(self):
        with TemporaryDirectory() as temporary:
            events = Path(temporary) / "events.jsonl"
            rows = [
                mcp_event("get_series_manifest", {}),
                mcp_event("read_series_artifact", {"artifact": "screenplay-analysis"}),
                mcp_event("read_series_artifact", {"artifact": "project-art-direction"}),
            ]
            events.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
            coverage = derive_runtime_coverage(events, {
                "stage": "series-assets",
                "revision": {"mode": "initial"},
                "sources": [{"path": "artifacts/script_check/episodes/EP01.txt", "sha256": "a" * 64}],
            })

        self.assertFalse(coverage["complete"])
        self.assertTrue(any("EP01" in error for error in coverage["errors"]))

    def test_structured_agent_progress_is_compacted(self):
        line = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": '{"status":"working"}'}})

        kind, message = compact_event(line)

        self.assertEqual(kind, "message")
        self.assertEqual(message, "Agent 已完成一轮结构化分析，正在继续处理")

    def test_direction_run_requires_and_locks_confirmed_screenplay_analysis(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            write_checked_episode(base, "EP01", ("茅草屋", "△动作"))
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", {"schema_version": "series-screenplay-analysis/v2"})

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-direction", "", "", "")
                detail = get_agent_run(base, "P", "series-direction", run["runId"])

            self.assertTrue(any(row["path"] == "artifacts/series/screenplay-analysis.json" for row in detail["context"]["sources"]))
            self.assertFalse(any(row["path"].endswith("EP01.txt") for row in detail["context"]["sources"]))
            self.assertNotIn("read_episode_batch", detail["prompt"])
            self.assertNotIn("公共风格库", detail["prompt"])
            self.assertNotIn("asset-catalog", json.dumps(detail["context"], ensure_ascii=False))
            task_schema_path = Path(__file__).resolve().parents[2] / "production-system" / "skills" / "project-direction" / "references" / "project-direction-task.schema.json"
            task_schema = json.loads(task_schema_path.read_text(encoding="utf-8"))
            self.assertEqual(list(Draft202012Validator(task_schema).iter_errors(detail["context"]["professionalTask"])), [])
            self.assertEqual(detail["context"]["professionalTask"], {
                "mode": "initial",
                "screenplay_analysis_ref": "artifacts/series/screenplay-analysis.json",
                "current_direction_ref": "",
                "user_requirements": "",
            })

    def test_direction_validation_requires_exact_story_arc_coverage(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P"})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", minimal_screenplay_output())
            candidate = {
                "schema_version": "series-project-direction/v3",
                "direction_brief": "通过人物距离和行动结果组织关系变化。",
                "arc_guidance": [{"arc_id": "ARC01", "guidance": "小禾仍以离开旧生活为当前行动方向。"}],
            }

            self.assertEqual(validate_stage_output(candidate, "series-direction", base), [])
            candidate["arc_guidance"][0]["arc_id"] = "ARC02"
            errors = validate_stage_output(candidate, "series-direction", base)

        self.assertTrue(any("顺序不重不漏" in error for error in errors))

    def test_art_run_locks_screenplay_for_targeted_checks_without_requiring_full_read(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {"visualStandard": "3d_guoman"}})
            write_checked_episode(base, "EP01", ("茅草屋", "△动作"))
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", {"schema_version": "series-screenplay-analysis/v2"})
            write_json(base / "artifacts" / "series" / "project-direction.json", {"schema_version": "project-direction/v1"})

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-art", "", "", "")
                detail = get_agent_run(base, "P", "series-art", run["runId"])

            paths = {row["path"] for row in detail["context"]["sources"]}
            self.assertIn("artifacts/series/screenplay-analysis.json", paths)
            self.assertIn("artifacts/script_check/episodes/EP01.txt", paths)
            self.assertNotIn("artifacts/series/project-direction.json", paths)
            self.assertIn("不得调用 `read_series_artifact` 读取 `project-direction`", detail["prompt"])
            self.assertIn("默认只调用 `read_series_artifact`", detail["prompt"])
            self.assertIn("search_series_text", detail["prompt"])
            self.assertIn("不得通读全集原文", detail["prompt"])
            self.assertIn("3D 国漫", detail["prompt"])
            self.assertEqual(detail["context"]["visualStandard"]["id"], "3d_guoman")
            task_schema_path = Path(__file__).resolve().parents[2] / "production-system" / "skills" / "project-art-direction" / "references" / "project-art-direction-task.schema.json"
            task_schema = json.loads(task_schema_path.read_text(encoding="utf-8"))
            self.assertEqual(list(Draft202012Validator(task_schema).iter_errors(detail["context"]["professionalTask"])), [])
            self.assertEqual(detail["context"]["professionalTask"]["screenplay_files"], ["artifacts/script_check/episodes/EP01.txt"])
            self.assertEqual(detail["context"]["professionalTask"]["current_art_direction_ref"], "")
            self.assertEqual(detail["formalizationMode"], "manual")

    def test_completed_art_run_waits_for_user_alignment(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {"visualStandard": "3d_guoman"}})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", minimal_screenplay_output())
            isolated_home = base / "isolated-home"
            isolated_home.mkdir()

            async def spawn_process(*args, **kwargs):
                output_path = Path(args[args.index("--output-last-message") + 1])
                write_json(output_path, {"art_direction_brief": "身份层级通过轮廓、材质和色彩秩序表达。"})
                return SuccessfulAgentProcess([
                    mcp_event("read_series_artifact", {"artifact": "screenplay-analysis"}),
                ])

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-art", "", "", "")
                with patch("server.agent_runtime.service.isolated_codex_environment", return_value=(isolated_home, {}, {})), patch(
                    "server.agent_runtime.service.codex_feature_names", new=no_codex_features
                ), patch("server.agent_runtime.service.asyncio.create_subprocess_exec", new=spawn_process):
                    asyncio.run(execute_agent_run(base, "P", "series-art", run["runId"], "codex"))
                detail = get_agent_run(base, "P", "series-art", run["runId"])

            self.assertEqual(detail["status"], "completed")
            self.assertEqual(detail["validation"]["status"], "passed", detail["validation"])
            self.assertEqual(detail["reviewStatus"], "unreviewed")
            self.assertEqual(detail["formalizationMode"], "manual")
            self.assertFalse((base / "artifacts" / "series" / "project-art-direction.json").is_file())
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                state = get_series_pipeline_state(base, "P")
            self.assertEqual(state["stages"]["series-art"]["status"], "awaiting_review")

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                confirmed = review_agent_run(base, "P", "series-art", run["runId"], True)
                state = get_series_pipeline_state(base, "P")

            self.assertEqual(confirmed["reviewStatus"], "confirmed")
            self.assertTrue((base / "artifacts" / "series" / "project-art-direction.json").is_file())
            self.assertEqual(state["stages"]["series-art"]["status"], "confirmed")
            self.assertFalse(state["stages"]["series-art"]["updateSuggested"])
            metadata = read_json(base / "artifacts" / "series" / "project-art-direction.meta.json", {})
            self.assertEqual(metadata["visualStandard"], "3d_guoman")

    def test_art_run_requires_visual_standard(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", minimal_screenplay_output())

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                with self.assertRaisesRegex(ValueError, "视觉制式"):
                    create_agent_run(base, "P", "series-art", "", "", "")

    def test_visual_standard_change_suggests_updating_confirmed_art_without_invalidating_it(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            project_path = base / "project.json"
            write_json(project_path, {"projectId": "P", "name": "测试项目", "options": {"visualStandard": "3d_guoman"}})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", minimal_screenplay_output())

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                saved = save_formal_project_art_direction(base, "P", {"art_direction_brief": "身份层级通过材质、轮廓和色彩秩序表达。"})
                before = get_series_pipeline_state(base, "P")
                write_json(project_path, {"projectId": "P", "name": "测试项目", "options": {"visualStandard": "live_action"}})
                after = get_series_pipeline_state(base, "P")

            self.assertEqual(saved["schema_version"], "series-project-art-direction/v3")
            self.assertEqual(before["stages"]["series-art"]["status"], "confirmed")
            self.assertEqual(after["stages"]["series-art"]["status"], "confirmed")
            self.assertFalse(before["stages"]["series-art"]["updateSuggested"])
            self.assertTrue(after["stages"]["series-art"]["updateSuggested"])

    def test_updated_screenplay_does_not_make_confirmed_art_block_assets(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "options": {"visualStandard": "3d_guoman"}})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", minimal_screenplay_output())
            write_json(base / "artifacts" / "series" / "project-art-direction.json", {
                "schema_version": "series-project-art-direction/v3",
                "art_direction_brief": "身份层级通过材质与轮廓表达。",
            })
            write_json(base / "artifacts" / "series" / "project-art-direction.meta.json", {
                "sourceManifestDigest": source_manifest_digest(base),
                "sourceArtifactDigests": {"screenplay-analysis": "old-digest"},
                "confirmedAt": "now",
            })
            write_checked_episode(base, "EP02")
            analysis_path = base / "artifacts" / "series" / "screenplay-analysis.json"
            analysis = minimal_screenplay_output()
            analysis["episode_summaries"].append({"episode_id": "EP02", "title": "第二集", "synopsis": "继续前进。"})
            write_json(analysis_path, analysis)
            write_json(base / "artifacts" / "series" / "screenplay-analysis.meta.json", {
                "sourceManifestDigest": source_manifest_digest(base),
                "confirmedAt": "now",
            })

            sources = resolve_stage_sources(base, "series-assets", ["EP01", "EP02"])
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                state = get_series_pipeline_state(base, "P")

            self.assertIn(base / "artifacts" / "series" / "project-art-direction.json", sources)
            self.assertEqual(state["stages"]["series-art"]["status"], "confirmed")
            self.assertTrue(state["stages"]["series-art"]["updateSuggested"])

    def test_user_can_keep_asset_catalog_after_reviewing_changed_upstream(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "options": {"visualStandard": "3d_guoman"}})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", minimal_screenplay_output())
            write_json(base / "artifacts" / "series" / "project-art-direction.json", {
                "schema_version": "series-project-art-direction/v3",
                "art_direction_brief": "身份层级通过材质与轮廓表达。",
            })
            write_json(base / "artifacts" / "series" / "asset-catalog.json", {
                "schema_version": "0.1", "project_id": "P", "source_history": [],
                "assets": {"characters": [], "scenes": [], "props": []},
                "confirmation": {"status": "confirmed", "confirmed_by": "user", "confirmed_at": "2026-01-01T00:00:00+00:00"},
            })
            write_json(base / "artifacts" / "series" / "asset-catalog.meta.json", {
                "sourceManifestDigest": "old",
                "sourceArtifactDigests": {"screenplay-analysis": "old", "project-art-direction": "old"},
                "confirmedAt": "2026-01-01T00:00:00+00:00",
            })

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                before = get_series_pipeline_state(base, "P")
                after = acknowledge_current_asset_catalog(base, "P")

            self.assertEqual(before["stages"]["series-assets"]["status"], "stale")
            self.assertEqual(after["stages"]["series-assets"]["status"], "confirmed")
            catalog = read_json(base / "artifacts" / "series" / "asset-catalog.json", {})
            self.assertEqual(catalog["assets"], {"characters": [], "scenes": [], "props": []})
            meta = read_json(base / "artifacts" / "series" / "asset-catalog.meta.json", {})
            self.assertEqual(meta["compatibilityReviews"][-1]["decision"], "keep_current_catalog")

    def test_new_episode_is_incremental_instead_of_formal_revision(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            write_checked_episode(base, "EP01")
            write_checked_episode(base, "EP02")
            current = minimal_screenplay_output()
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", current)

            scope = resolve_run_scope(base, "series-screenplay")
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-screenplay", "", "", "")
                detail = get_agent_run(base, "P", "series-screenplay", run["runId"])

            self.assertEqual(scope, {"mode": "incremental", "priorEpisodeIds": ["EP01"], "taskEpisodeIds": ["EP02"]})
            self.assertEqual(detail["runMode"], "incremental")
            self.assertTrue(any(row["path"] == "artifacts/script_check/episodes/EP02.txt" for row in detail["context"]["sources"]))
            self.assertFalse(any(row["path"] == "artifacts/script_check/episodes/EP01.txt" for row in detail["context"]["sources"]))
            self.assertEqual(detail["candidateOutput"], None)

    def test_incremental_scene_manifest_keeps_global_scene_order(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_checked_episode(base, "EP01", ("A", "△动作"), ("B", "△动作"))
            write_checked_episode(base, "EP02", ("C", "△动作"))

            rows = normalized_scene_manifest(base, ["EP02"])

            self.assertEqual(rows[0]["scene_id"], "EP02-SC01")
            self.assertEqual(rows[0]["scene_order"], 3)

    def test_scene_manifest_accepts_common_scene_header_variants(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            script = base / "artifacts" / "script_check" / "episodes" / "EP01.txt"
            script.parent.mkdir(parents=True)
            script.write_text(
                "第1集\n1-1 内 房间 日\n△动作\n1-2  后山树林  日  外\n△动作\n1-3【外 茅草屋 夜】\n△动作",
                encoding="utf-8",
            )
            rows = normalized_scene_manifest(base)
            self.assertEqual([row["scene_id"] for row in rows], ["EP01-SC01", "EP01-SC02", "EP01-SC03"])
            self.assertEqual(rows[1]["scene_title"], "1-2  后山树林  日  外")

            script.write_text("第1集\n1-1 内 房间 日\n△动作\n1-3 【内 院落 日】\n△动作", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "从 1 开始连续"):
                normalized_scene_manifest(base)

    def test_series_pipeline_state_requires_checked_script_source(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            (base / "input" / "episodes").mkdir(parents=True)
            (base / "input" / "episodes" / "EP01.txt").write_text("第一集", encoding="utf-8")
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                state = get_series_pipeline_state(base, "P")
            self.assertEqual(state["stages"]["series-screenplay"]["status"], "not_ready")
            self.assertEqual(state["stages"]["series-direction"]["status"], "not_ready")

            write_checked_episode(base, "EP01")
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                state = get_series_pipeline_state(base, "P")
            self.assertEqual(state["stages"]["series-screenplay"]["status"], "ready")

    def test_series_pipeline_state_reports_formal_production_counts(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "Test", "options": {}})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", {"story_arcs": [{}, {}]})
            write_json(base / "artifacts" / "series" / "asset-catalog.json", {
                "assets": {"characters": [{"asset_id": "C1"}], "scenes": [{"asset_id": "S1"}], "props": [{"asset_id": "P1"}]},
            })
            write_json(base / "artifacts" / "series" / "continuity-sheet.json", {"scenes": [{}, {}, {}]})

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                state = get_series_pipeline_state(base, "P")

            self.assertEqual(state["source"]["chapterCount"], 2)
            self.assertEqual(state["source"]["sceneCount"], 3)
            self.assertEqual(state["source"]["assetCount"], 3)

    def test_series_pipeline_state_exposes_new_episodes_for_asset_incremental_run(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "options": {"visualStandard": "3d_guoman"}})
            write_checked_episode(base, "EP01")
            write_checked_episode(base, "EP02")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", {"schema_version": "series-screenplay-analysis/v2"})
            write_json(base / "artifacts" / "series" / "project-art-direction.json", {"schema_version": "series-project-art-direction/v3"})
            write_json(base / "artifacts" / "series" / "asset-catalog.json", {
                "project_id": "P",
                "source_history": [{"episode_ids": ["EP01"]}],
                "assets": {"characters": [], "scenes": [], "props": []},
            })
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                state = get_series_pipeline_state(base, "P")
            self.assertEqual(state["stages"]["series-assets"]["pendingEpisodeIds"], ["EP02"])

    def test_formal_series_artifact_only_reads_known_formal_outputs(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            formal_path = base / "artifacts" / "series" / "continuity-sheet.json"
            write_json(formal_path, {"scenes": [
                {
                    "scene_id": "EP01-SC01",
                    "scene_order": 1,
                    "characters": [{
                        "asset_id": "CHAR-0001",
                        "version_id": "CHAR-0001-V01",
                        "state_at_end": {"intrinsic_state": "右肩包扎"},
                    }],
                },
                {
                    "scene_id": "EP01-SC02",
                    "scene_order": 2,
                    "characters": [{"asset_id": "CHAR-0001", "version_id": "CHAR-0001-V01"}],
                },
            ]})
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                artifact = get_formal_series_artifact(base, "P", "continuity-sheet")
                self.assertEqual(artifact["scenes"][0]["scene_id"], "EP01-SC01")
                self.assertEqual(artifact["scenes"][1]["characters"][0]["start_state"], {"intrinsic_state": "右肩包扎"})
                with self.assertRaises(ValueError):
                    get_formal_series_artifact(base, "P", "../../project")
            self.assertNotIn("start_state", formal_path.read_text(encoding="utf-8"))

    def test_series_pipeline_state_marks_invalid_completed_run_as_failed(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            write_checked_episode(base, "EP01")
            run_dir = base / "artifacts" / "agent_runs" / "series-screenplay" / "run-1"
            write_json(run_dir / "run.json", {"runId": "run-1", "stage": "series-screenplay", "status": "completed", "createdAt": "2026-01-01T00:00:00Z"})
            write_json(run_dir / "validation.json", {"status": "failed", "errors": ["bad output"]})
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                state = get_series_pipeline_state(base, "P")
            self.assertEqual(state["stages"]["series-screenplay"]["status"], "failed")

    def test_continuity_blocking_conflicts_remain_reviewable_but_not_materializable(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P"})
            candidate = {"project_id": "P", "conflicts": [{"blocking": True}]}

            with patch("server.agent_runtime.series_pipeline.Draft202012Validator.iter_errors", return_value=[]):
                errors = validate_stage_output(candidate, "series-continuity", base)

            self.assertEqual(errors, [])

    def test_blocking_asset_conflict_completes_without_auto_materialization(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {"visualStandard": "3d_guoman"}})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", {"schema_version": "series-screenplay-analysis/v2"})
            write_json(base / "artifacts" / "series" / "project-art-direction.json", {
                "schema_version": "series-project-art-direction/v3",
                "art_direction_brief": "以低饱和村居和清晰身份层级组织资产设计。",
            })
            template_path = Path(__file__).resolve().parents[2] / "production-system" / "skills" / "asset-extraction" / "assets" / "asset-extraction-candidate-template.json"
            output = json.loads(template_path.read_text(encoding="utf-8"))
            output["project_id"] = "P"
            output["conflicts"] = [{
                "conflict_id": "CONFLICT-001",
                "asset_type": "prop",
                "blocking": True,
                "target_refs": ["PROP-0001"],
                "finding": "同一称呼可能指向两件不同道具。",
                "impact": "错误归并会污染后续版本与连续性。",
                "recommendation": "保持未决，不自动建档。",
                "review_question": "该称呼指向哪件道具？",
                "source_locations": [{"source_ref": "artifacts/script_check/episodes/EP01.txt", "episode_id": "EP01", "scene_id": "EP01-SC01"}],
            }]
            isolated_home = base / "isolated-home"
            isolated_home.mkdir()
            events = [
                mcp_event("get_series_manifest", {}),
                mcp_event("read_episode_batch", {"episode_ids": ["EP01"]}),
                mcp_event("read_series_artifact", {"artifact": "screenplay-analysis"}),
                mcp_event("read_series_artifact", {"artifact": "project-art-direction"}),
            ]

            async def spawn_process(*args, **kwargs):
                output_path = Path(args[args.index("--output-last-message") + 1])
                write_json(output_path, output)
                return SuccessfulAgentProcess(events)

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-assets", "", "", "")
                with patch("server.agent_runtime.service.isolated_codex_environment", return_value=(isolated_home, {}, {})), patch(
                    "server.agent_runtime.service.codex_feature_names", new=no_codex_features
                ), patch("server.agent_runtime.service.asyncio.create_subprocess_exec", new=spawn_process):
                    asyncio.run(execute_agent_run(base, "P", "series-assets", run["runId"], "codex"))
                detail = get_agent_run(base, "P", "series-assets", run["runId"])

            self.assertEqual(detail["status"], "completed")
            self.assertEqual(detail["reviewStatus"], "unreviewed")
            self.assertEqual(detail["validation"]["status"], "passed")
            self.assertFalse((base / "artifacts" / "series" / "asset-catalog.json").exists())

    def test_successful_asset_run_auto_materializes_with_relative_candidate_ref(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "options": {"visualStandard": "3d_guoman"}})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", minimal_screenplay_output())
            write_json(base / "artifacts" / "series" / "project-art-direction.json", {
                "schema_version": "series-project-art-direction/v3",
                "art_direction_brief": "身份层级通过材质与轮廓表达。",
            })
            isolated_home = base / "isolated-home"
            isolated_home.mkdir()
            events = [
                mcp_event("get_series_manifest", {}),
                mcp_event("read_episode_batch", {"episode_ids": ["EP01"]}),
                mcp_event("read_series_artifact", {"artifact": "screenplay-analysis"}),
                mcp_event("read_series_artifact", {"artifact": "project-art-direction"}),
            ]

            async def spawn_process(*args, **kwargs):
                output_path = Path(args[args.index("--output-last-message") + 1])
                write_json(output_path, {"changes": {"characters": [], "scenes": [], "props": []}, "conflicts": []})
                return SuccessfulAgentProcess(events)

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-assets", "", "", "")
                with patch("server.agent_runtime.service.isolated_codex_environment", return_value=(isolated_home, {}, {})), patch(
                    "server.agent_runtime.service.codex_feature_names", new=no_codex_features
                ), patch("server.agent_runtime.service.asyncio.create_subprocess_exec", new=spawn_process):
                    asyncio.run(execute_agent_run(base, "P", "series-assets", run["runId"], "codex"))
                detail = get_agent_run(base, "P", "series-assets", run["runId"])

            catalog = read_json(base / "artifacts" / "series" / "asset-catalog.json", {})
            candidate_ref = catalog["source_history"][-1]["applied_candidate_ref"]
            self.assertEqual(detail["reviewStatus"], "confirmed")
            self.assertFalse(Path(candidate_ref).is_absolute())
            self.assertTrue(candidate_ref.startswith("artifacts/agent_runs/series-assets/"))

    def test_asset_source_references_must_match_project_episode_and_scene(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P"})
            write_checked_episode(base, "EP01")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", {})
            write_json(base / "artifacts" / "series" / "project-art-direction.json", {})
            candidate = {
                "schema_version": "0.1",
                "project_id": "P",
                "mode": "initial",
                "source_context": {
                    "prior_coverage": [],
                    "current_coverage": ["EP01"],
                    "screenplay_files": ["artifacts/script_check/episodes/EP01.txt"],
                    "screenplay_analysis_ref": "artifacts/series/screenplay-analysis.json",
                    "art_direction_ref": "artifacts/series/project-art-direction.json",
                    "prior_catalog_ref": "",
                    "user_requirements": "",
                },
                "changes": {"characters": [], "scenes": [], "props": []},
                "conflicts": [{
                    "conflict_id": "CONFLICT-001",
                    "asset_type": "prop",
                    "blocking": True,
                    "target_refs": ["未决道具"],
                    "finding": "称呼存在多解。",
                    "impact": "可能错误归并。",
                    "recommendation": "保持未决。",
                    "review_question": "具体指哪一件？",
                    "source_locations": [{
                        "source_ref": "artifacts/script_check/episodes/EP01.txt",
                        "episode_id": "EP01",
                        "scene_id": "EP01-SC01",
                    }],
                }],
            }

            self.assertEqual(validate_stage_output(candidate, "series-assets", base, task_episode_ids=["EP01"]), [])
            candidate["conflicts"][0]["source_locations"][0]["episode_id"] = "EP02"
            errors = validate_stage_output(candidate, "series-assets", base, task_episode_ids=["EP01"])
            self.assertTrue(any("episode_id 与来源文件不一致" in error for error in errors))
            candidate["conflicts"][0]["source_locations"][0].update({"episode_id": "EP01", "scene_id": "EP01-SC99"})
            errors = validate_stage_output(candidate, "series-assets", base, task_episode_ids=["EP01"])
            self.assertTrue(any("不存在的规范场次" in error for error in errors))

    def test_asset_warning_flags_independent_prop_as_character_held_item_without_blocking(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P"})
            write_json(base / "artifacts" / "series" / "asset-catalog.json", {
                "assets": {"characters": [], "scenes": [], "props": [{
                    "asset_id": "PROP-0001", "name": "玉佩", "aliases": ["玉坠"],
                }]},
            })
            candidate = {
                "changes": {
                    "characters": [{
                        "action": "create_asset",
                        "asset": {
                            "asset_id": "CHAR-0001",
                            "versions": [{
                                "version_id": "CHAR-0001-V01",
                                "brief_description": "胸前悬挂玉佩的幼童",
                                "design_description": "服装简朴，胸前以细绳悬挂玉佩。",
                            }],
                        },
                    }],
                    "scenes": [],
                    "props": [],
                },
            }
            warnings = validate_asset_candidate_warnings(candidate, base)
            self.assertGreaterEqual(len(warnings), 1)
            self.assertIn("玉佩", warnings[0])

    def test_continuity_missing_asset_conflict_cannot_group_independent_identities(self):
        schema = stage_schema("series-continuity")
        example_path = Path(__file__).resolve().parents[2] / "production-system" / "skills" / "series-continuity" / "references" / "series-continuity-candidate.example.json"
        candidate = json.loads(example_path.read_text(encoding="utf-8"))
        candidate["conflicts"] = [{
            "conflict_id": "CONT-CONFLICT-999",
            "conflict_type": "missing_asset",
            "blocking": True,
            "target_refs": ["maid-group", "guard-group"],
            "scene_ids": ["EP01-SC01"],
            "finding": "两个独立身份缺少正式资产。",
            "impact": "单选裁决无法分别绑定。",
            "recommendation": "拆成两条冲突。",
            "review_question": "分别补建两个正式资产吗？",
            "evidence": [{
                "source_type": "screenplay",
                "source_ref": "artifacts/script_check/episodes/EP01.txt",
                "episode_id": "EP01",
                "scene_id": "EP01-SC01",
                "note": "人物行分别列出两个身份。",
            }],
        }]

        errors = list(Draft202012Validator(schema).iter_errors(candidate))

        self.assertTrue(any(list(error.absolute_path) == ["conflicts", 0, "target_refs"] and "too long" in error.message for error in errors))

    def test_asset_candidate_contract_does_not_accept_legacy_style_package_refs(self):
        schema = stage_schema("series-assets")
        source_context = schema["$defs"]["source_context"]

        self.assertNotIn("asset_style_refs", source_context["properties"])
        self.assertNotIn("asset_style_refs", source_context["required"])

    def test_asset_task_contract_does_not_require_style_library(self):
        skill_root = Path(__file__).resolve().parents[2] / "production-system" / "skills" / "asset-extraction"
        schema = json.loads((skill_root / "references" / "asset-extraction-task.schema.json").read_text(encoding="utf-8"))
        template = json.loads((skill_root / "assets" / "asset-extraction-task-template.json").read_text(encoding="utf-8"))

        self.assertNotIn("style_library_manifest_ref", schema["properties"])
        self.assertEqual(
            set(schema["properties"]["prior_context"]["properties"]),
            {"prior_coverage", "prior_catalog_ref"},
        )
        self.assertEqual(
            set(template["prior_context"]),
            {"prior_coverage", "prior_catalog_ref"},
        )
        self.assertEqual(list(Draft202012Validator(schema).iter_errors(template)), [])

    def test_incremental_asset_update_preserves_existing_ids_and_images(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P"})
            write_json(base / "artifacts" / "series" / "asset-catalog.json", {
                "assets": {
                    "characters": [{"asset_id": "CHAR-0001", "name": "团团", "versions": [{"version_id": "CHAR-0001-V01", "name": "旧版"}]}],
                    "scenes": [],
                    "props": [],
                },
                "source_history": [],
            })
            existing = json.loads((base / "artifacts" / "series" / "asset-catalog.json").read_text(encoding="utf-8"))
            existing["assets"]["characters"][0]["versions"][0]["reference_images"] = [{"id": "IMG-1", "label": "正式图", "url": "/ref.png"}]
            existing["assets"]["characters"][0]["versions"][0]["selected_reference_image"] = "/ref.png"
            write_json(base / "artifacts" / "series" / "asset-catalog.json", existing)
            candidate = {
                "project_id": "P",
                "mode": "incremental",
                "source_context": {
                    "prior_coverage": ["EP01"],
                    "current_coverage": ["EP01"],
                    "screenplay_files": ["artifacts/script_check/episodes/EP01.txt"],
                },
                "changes": {"characters": [{"action": "update_version", "target_asset_id": "CHAR-0001", "target_version_id": "CHAR-0001-V01", "updates": {"name": "修订版"}}], "scenes": [], "props": []},
            }

            with patch("server.agent_runtime.series_pipeline.Draft202012Validator.iter_errors", return_value=[]):
                errors = validate_stage_output(candidate, "series-assets", base, task_episode_ids=["EP01"])

            self.assertEqual(errors, [])
            materialized = materialize_asset_catalog(candidate, json.loads((base / "artifacts" / "series" / "asset-catalog.json").read_text(encoding="utf-8")), "candidate.json", "now")
            version = materialized["assets"]["characters"][0]["versions"][0]
            self.assertEqual(version["name"], "修订版")
            self.assertEqual(version["reference_images"][0]["id"], "IMG-1")
            self.assertEqual(version["selected_reference_image"], "/ref.png")

    def test_incremental_asset_run_still_rejects_existing_asset_id(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P"})
            write_json(base / "artifacts" / "series" / "asset-catalog.json", {
                "assets": {"characters": [{"asset_id": "CHAR-0001", "versions": [{"version_id": "CHAR-0001-V01"}]}], "scenes": [], "props": []},
            })
            candidate = {
                "project_id": "P",
                "mode": "incremental",
                "source_context": {"prior_coverage": ["EP01"], "current_coverage": ["EP02"]},
                "changes": {"characters": [{"action": "create_asset", "asset": {"asset_id": "CHAR-0001", "versions": [{"version_id": "CHAR-0001-V01"}]}}], "scenes": [], "props": []},
            }

            with patch("server.agent_runtime.series_pipeline.Draft202012Validator.iter_errors", return_value=[]):
                errors = validate_stage_output(candidate, "series-assets", base, task_episode_ids=["EP02"])

            self.assertTrue(any("资产 ID 重复" in error for error in errors))

    def test_continuity_expected_scenes_are_derived_from_locked_screenplay(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P"})
            write_checked_episode(base, "EP01", ("后山", "人物：团团\n△团团走来。"), ("茅草屋", "人物：爷爷\n△爷爷躺下。"))
            candidate_path = Path(__file__).resolve().parents[2] / "production-system" / "skills" / "series-continuity" / "references" / "series-continuity-candidate.example.json"
            candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
            candidate["project_id"] = "P"
            candidate["source_context"]["current_coverage"] = ["EP01"]
            candidate["source_context"]["expected_scene_ids"] = ["EP01-SC01"]

            with patch("server.agent_runtime.series_pipeline.Draft202012Validator.iter_errors", return_value=[]), patch(
                "server.agent_runtime.series_pipeline.validate_continuity_candidate_semantics",
                wraps=__import__("server.agent_runtime.series_pipeline", fromlist=["validate_continuity_candidate_semantics"]).validate_continuity_candidate_semantics,
            ):
                errors = validate_stage_output(candidate, "series-continuity", base)

            self.assertTrue(any("规范场次清单" in error for error in errors))

    def test_human_resolution_unblocks_candidate_and_applies_selected_asset_binding(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "artifacts" / "series" / "asset-catalog.json", {
                "assets": {
                    "characters": [],
                    "scenes": [],
                    "props": [{"asset_id": "PROP-0007", "versions": [{"version_id": "PROP-0007-V01"}]}],
                }
            })
            candidate = {
                "conflicts": [{
                    "conflict_id": "CONT-CONFLICT-002",
                    "conflict_type": "missing_asset",
                    "blocking": True,
                    "target_refs": ["PROP-0007"],
                    "scene_ids": ["EP07-SC01"],
                    "recommendation": "请选择正式资产",
                }],
                "changes": {
                    "append_scenes": [{"scene_id": "EP07-SC01", "episode_id": "EP07", "characters": [], "props": []}],
                    "replace_scenes": [],
                },
            }
            resolution = {
                "conflictId": "CONT-CONFLICT-002",
                "decision": "绑定现有牡丹",
                "selectedTargetRef": "PROP-0007",
                "effectiveSceneId": "EP07-SC01",
            }

            resolved = apply_continuity_resolutions(candidate, [resolution], base)

            self.assertNotIn("verification", resolved)
            self.assertFalse(resolved["conflicts"][0]["blocking"])
            self.assertEqual(resolved["changes"]["append_scenes"][0]["props"][0]["asset_id"], "PROP-0007")
            self.assertEqual(resolved["changes"]["append_scenes"][0]["props"][0]["version_id"], "PROP-0007-V01")
            self.assertEqual(candidate["changes"]["append_scenes"][0]["props"], [])

    def test_state_resolution_writes_one_sparse_fact_and_replay_propagates_it(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            def usage(state=None):
                value = {
                "asset_id": "CHAR-0004",
                "version_id": "CHAR-0004-V01",
                }
                if state:
                    value["state_at_end"] = {"intrinsic_state": state, "location": "屋内"}
                return value
            candidate = {
                "conflicts": [{
                    "conflict_id": "CONT-CONFLICT-001",
                    "conflict_type": "continuity_break",
                    "blocking": True,
                    "target_refs": ["CHAR-0004"],
                    "scene_ids": ["EP01-SC01", "EP02-SC01", "EP03-SC01"],
                    "recommendation": "确认状态",
                }],
                "changes": {"append_scenes": [
                    {"scene_id": "EP01-SC01", "scene_order": 1, "episode_id": "EP01", "characters": [usage("重伤")], "props": []},
                    {"scene_id": "EP02-SC01", "scene_order": 2, "episode_id": "EP02", "characters": [usage()], "props": []},
                    {"scene_id": "EP03-SC01", "scene_order": 3, "episode_id": "EP03", "characters": [usage("短暂苏醒")], "props": []},
                ], "replace_scenes": []},
            }
            resolution = {
                "conflictId": "CONT-CONFLICT-001",
                "decision": "按重伤昏迷处理",
                "effectiveSceneId": "EP01-SC01",
                "resultingState": "重伤昏迷，被误认为死亡",
            }

            resolved = apply_continuity_resolutions(candidate, [resolution], base)
            scenes = resolved["changes"]["append_scenes"]
            compiled = compile_continuity_view({"scenes": scenes})["scenes"]

            self.assertEqual(scenes[0]["characters"][0]["state_at_end"]["intrinsic_state"], "重伤昏迷，被误认为死亡")
            self.assertNotIn("start_state", scenes[1]["characters"][0])
            self.assertNotIn("state_anchor", scenes[1]["characters"][0])
            self.assertEqual(compiled[1]["characters"][0]["start_state"]["intrinsic_state"], "重伤昏迷，被误认为死亡")
            self.assertEqual(compiled[2]["characters"][0]["start_state"]["intrinsic_state"], "重伤昏迷，被误认为死亡")
            self.assertEqual(scenes[2]["characters"][0]["state_at_end"]["intrinsic_state"], "短暂苏醒")

    def test_candidate_revision_is_merged_into_unconfirmed_initial_continuity_base(self):
        base_scene = {"scene_id": "EP01-SC01", "scene_order": 1, "episode_id": "EP01", "characters": [], "props": []}
        next_scene = {"scene_id": "EP02-SC01", "scene_order": 2, "episode_id": "EP02", "characters": [], "props": []}
        revision_base = {
            "mode": "initial",
            "source_context": {"expected_scene_ids": ["EP01-SC01", "EP02-SC01"], "user_requirements": "旧要求", "revision_reason": ""},
            "changes": {"append_scenes": [base_scene, next_scene], "replace_scenes": [], "affected_following_scene_ids": []},
            "conflicts": [],
        }
        replacement = {**next_scene, "scene_title": "修订后的第二场"}
        revision = {
            "mode": "revision",
            "source_context": {"user_requirements": "补齐资产绑定", "revision_reason": "正式资产已更新"},
            "changes": {"append_scenes": [], "replace_scenes": [replacement], "affected_following_scene_ids": []},
            "conflicts": [{"conflict_id": "CONT-CONFLICT-001"}],
        }

        merged = merge_continuity_candidate_revision(revision, revision_base)

        self.assertEqual(merged["mode"], "initial")
        self.assertEqual([row["scene_id"] for row in merged["changes"]["append_scenes"]], ["EP01-SC01", "EP02-SC01"])
        self.assertEqual(merged["changes"]["append_scenes"][1]["scene_title"], "修订后的第二场")
        self.assertEqual(merged["source_context"]["user_requirements"], "补齐资产绑定")
        self.assertEqual(merged["conflicts"], revision["conflicts"])
        self.assertNotIn("verification", merged)

    def test_manual_confirmation_compatibility_materializes_without_review_document(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            write_checked_episode(base, "EP01", ("房间", "△小禾决定离开。"))
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-screenplay", "", "", "")
                directory = base / "artifacts" / "agent_runs" / "series-screenplay" / run["runId"]
                run["status"] = "completed"
                write_json(directory / "run.json", run)
                output = minimal_screenplay_output()
                write_json(directory / "raw-output.json", output)
                write_json(directory / "coverage.json", {"complete": True, "errors": [], "manifestDigest": "test"})
                confirmed = review_agent_run(base, "P", "series-screenplay", run["runId"], True)
                detail = get_agent_run(base, "P", "series-screenplay", run["runId"])
            self.assertEqual(confirmed["reviewStatus"], "confirmed")
            self.assertTrue((base / "artifacts" / "series" / "screenplay-analysis.json").is_file())
            self.assertNotIn("reviewMarkdown", detail)
            self.assertEqual(detail["formalArtifact"], "artifacts/series/screenplay-analysis.json")

    def test_agent_auth_errors_are_actionable_and_never_persist_credentials(self):
        line = '{"type":"turn.failed","error":{"message":"401 Unauthorized: Incorrect API key provided: sk-1234567890SECRET"}}'

        kind, message = compact_event(line)

        self.assertEqual(kind, "error")
        self.assertEqual(message, "模型 Provider 认证失败，请检查设置页 Agent API 中的 Base URL 与 Key。")
        self.assertNotIn("SECRET", sanitize_sensitive_message("failed sk-1234567890SECRET"))


def mcp_event(tool: str, arguments: dict):
    return {"type": "item.completed", "item": {"type": "mcp_tool_call", "tool": tool, "arguments": arguments, "status": "completed", "error": None}}


def minimal_screenplay_output():
    return {
        "schema_version": "series-screenplay-analysis/v2",
        "series_analysis": {
            "full_story_synopsis": "小禾在房间里决定离开，并为自己的选择承担后果。",
            "themes": ["选择"],
            "genre_tags": ["现实"],
            "story_world": "当代城市。",
            "characters": [{
                "name": "小禾",
                "profile": "在压力中决定离开旧生活。",
            }],
        },
        "episode_summaries": [{"episode_id": "EP01", "title": "离开", "synopsis": "小禾在房间里决定离开，故事以她迈出第一步结束。"}],
        "story_arcs": [{"arc_id": "ARC01", "title": "离开", "episode_ids": ["EP01"], "synopsis": "小禾做出改变生活的决定。"}],
    }


if __name__ == "__main__":
    unittest.main()
