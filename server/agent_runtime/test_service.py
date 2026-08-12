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
    apply_continuity_resolutions,
    codex_capabilities,
    codex_output_schema,
    compact_event,
    create_agent_run,
    create_agent_chat_session,
    append_agent_chat_message,
    build_agent_chat_prompt,
    build_series_agent_prompt,
    derive_runtime_coverage,
    derive_live_progress,
    execute_agent_run,
    get_agent_run,
    get_formal_series_artifact,
    get_series_pipeline_state,
    isolated_codex_environment,
    merge_continuity_candidate_revision,
    normalize_candidate_output,
    review_agent_run,
    sanitize_sensitive_message,
    validate_agent_output,
    validate_run_parameters,
)
from server.agent_runtime.series_pipeline import stage_schema, validate_stage_output
from server.storage.json_io import write_json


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


async def no_codex_features(*args, **kwargs):
    return set()


class AgentRuntimeTests(unittest.TestCase):
    def test_series_prompt_names_every_required_formal_artifact(self):
        prompt = build_series_agent_prompt(
            "series-assets",
            {"sources": [], "revision": {"mode": "formal_revision", "baseArtifact": "asset-catalog"}},
            "只补充遗漏资产",
            Path("candidate-output.json"),
            "RUN-1",
            {"chapterMinChars": 10000},
        )

        self.assertIn("`screenplay-analysis`", prompt)
        self.assertIn("`project-art-direction`", prompt)
        self.assertIn("每一项都属于运行覆盖硬门禁", prompt)

    def test_capabilities_report_project_chat_sessions(self):
        with patch("server.agent_runtime.service.resolve_codex_executable", return_value="codex"), patch("server.agent_runtime.service.asyncio.create_subprocess_exec", new=mock_version_process):
            capabilities = asyncio.run(codex_capabilities())
        self.assertTrue(capabilities["runnable"])
        self.assertTrue(capabilities["interactiveSessions"])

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
                })
            prompt = build_agent_chat_prompt(updated)
        self.assertEqual(updated["status"], "queued")
        self.assertEqual(updated["messages"][0]["role"], "user")
        self.assertIn("这个版本为什么存在", prompt)
        self.assertIn("不得修改文件或正式产物", prompt)
        self.assertIn("CHAR-001-V01", prompt)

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
                    {"path": "input/episodes/EP01.txt"},
                    {"path": "input/episodes/EP02.txt"},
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
            (base / "input" / "episodes").mkdir(parents=True)
            (base / "input" / "episodes" / "EP01.txt").write_text("第一集\n1-1 日 内 房间", encoding="utf-8")
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-screenplay", "", "", "完整分析故事", chapter_min_chars=12000)
                detail = get_agent_run(base, "P", "series-screenplay", run["runId"])
            self.assertIn("get_series_manifest", detail["prompt"])
            self.assertIn("read_episode_batch", detail["prompt"])
            self.assertIn("全集剧本分析", detail["prompt"])
            self.assertNotIn("第一集", detail["prompt"])
            self.assertEqual(detail["runtimeSecurity"]["agentTools"], "series-context-mcp")
            self.assertEqual(detail["parameters"]["chapterMinChars"], 12000)
            self.assertIn('"chapter_min_chars": 12000', detail["prompt"])
            self.assertIn('"task_id": "' + run["runId"] + '"', detail["prompt"])
            locked_script = base / "artifacts" / "agent_runs" / "series-screenplay" / run["runId"] / "workspace" / "input" / "episodes" / "EP01.txt"
            self.assertTrue(locked_script.is_file())

    def test_candidate_revision_locks_previous_candidate_and_requires_instruction(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            (base / "input" / "episodes").mkdir(parents=True)
            (base / "input" / "episodes" / "EP01.txt").write_text("第一集\n1-1 日 内 房间", encoding="utf-8")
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
            self.assertTrue((base / "artifacts" / "agent_runs" / "series-screenplay" / revision["runId"] / "workspace" / "artifacts" / "series" / "revision-base.json").is_file())
            self.assertIn("read_series_artifact` 读取 `revision-base", detail["prompt"])
            self.assertIn("不得为了处理不同字段反复整份读取", detail["prompt"])

    def test_formal_revision_uses_current_artifact_as_baseline(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            (base / "input" / "episodes").mkdir(parents=True)
            (base / "input" / "episodes" / "EP01.txt").write_text("第一集\n1-1 日 内 房间", encoding="utf-8")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", {"project_id": "P"})
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                revision = create_agent_run(base, "P", "series-screenplay", "", "", "把题材标签改为古装奇幻")
                detail = get_agent_run(base, "P", "series-screenplay", revision["runId"])

            self.assertEqual(detail["runMode"], "formal_revision")
            self.assertEqual(detail["baseArtifact"], "screenplay-analysis")
            self.assertIn("read_series_artifact` 读取 `screenplay-analysis", detail["prompt"])

    def test_agent_environment_uses_minimal_codex_home_and_only_provider_key(self):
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
            with patch.dict(
                os.environ,
                {
                    "CODEX_HOME": str(host_codex_home),
                    "TEST_PROVIDER_KEY": "provider-secret",
                    "UNRELATED_PRIVATE_SECRET": "must-not-pass",
                },
                clear=False,
            ):
                isolated_home, environment, profile = isolated_codex_environment("codex.exe")
            try:
                isolated_codex_home = Path(environment["CODEX_HOME"])
                minimal_config = (isolated_codex_home / "config.toml").read_text(encoding="utf-8")
                self.assertNotEqual(isolated_codex_home, host_codex_home)
                self.assertFalse((isolated_codex_home / "skills").exists())
                self.assertNotIn("mcp_servers", minimal_config)
                self.assertNotIn("should_not_copy", minimal_config)
                self.assertEqual(environment["TEST_PROVIDER_KEY"], "provider-secret")
                self.assertNotIn("UNRELATED_PRIVATE_SECRET", environment)
                self.assertEqual(profile["providerName"], "test-provider")
            finally:
                shutil.rmtree(isolated_home, ignore_errors=True)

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
            with patch.dict(os.environ, {"CODEX_HOME": str(host_codex_home), "TEST_PROVIDER_KEY": "provider-secret"}, clear=False):
                isolated_home, environment, _ = isolated_codex_environment("codex.exe", stage="series-screenplay", context_root=context)
            try:
                config = (Path(environment["CODEX_HOME"]) / "config.toml").read_text(encoding="utf-8")
                self.assertIn("[mcp_servers.series_context]", config)
                self.assertIn("required = true", config)
                self.assertIn("startup_timeout_sec = 60", config)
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
        self.assertEqual(screenplay["properties"]["schema_version"]["const"], "series-screenplay-analysis/v1")
        self.assertEqual(screenplay["$defs"]["chapter"]["properties"]["chapter_id"]["pattern"], "^ARC[0-9]{2,}$")
        self.assertNotIn("$ref", json.dumps(assets, ensure_ascii=False))

    def test_codex_schema_drops_provider_only_constraint_without_weakening_formal_schema(self):
        formal = stage_schema("series-screenplay")
        runtime = codex_output_schema(formal)

        self.assertIn("uniqueItems", json.dumps(formal, ensure_ascii=False))
        self.assertNotIn("uniqueItems", json.dumps(runtime, ensure_ascii=False))
        self.assertNotIn("type", formal["properties"]["artifact_type"])
        self.assertEqual(runtime["properties"]["artifact_type"]["type"], "string")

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
        self.assertIn("minProperties", json.dumps(formal, ensure_ascii=False))
        self.assertNotIn("minProperties", json.dumps(runtime, ensure_ascii=False))
        self.assertEqual(
            normalize_candidate_output(
                {"source_ref": "input/episodes/EP01.txt", "episode_id": "EP01", "scene_id": None},
                "series-assets",
                {},
                {},
            ),
            {"source_ref": "input/episodes/EP01.txt", "episode_id": "EP01"},
        )

    def test_candidate_normalization_preserves_required_nullable_continuity_fields(self):
        normalized = normalize_candidate_output(
            {
                "changes": {
                    "append_scenes": [{
                        "props": [{"start_state": {"intrinsic_state": "完整", "holder_asset_id": None, "location": "桌上"}}],
                    }],
                },
            },
            "series-continuity",
            {},
            {},
        )

        self.assertIsNone(normalized["changes"]["append_scenes"][0]["props"][0]["start_state"]["holder_asset_id"])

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
                {"path": "input/episodes/EP01.txt", "sha256": "a" * 64},
                {"path": "input/episodes/EP02.txt", "sha256": "b" * 64},
            ], "stage": "series-direction"}

            coverage = derive_runtime_coverage(events, context)

        self.assertTrue(coverage["complete"])
        self.assertEqual(coverage["readEpisodeIds"], ["EP01", "EP02"])
        self.assertEqual(coverage["analysisArtifacts"], ["screenplay-analysis"])

    def test_structured_agent_progress_is_compacted(self):
        line = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": '{"status":"working"}'}})

        kind, message = compact_event(line)

        self.assertEqual(kind, "message")
        self.assertEqual(message, "Agent 已完成一轮结构化分析，正在继续处理")

    def test_direction_run_requires_and_locks_confirmed_screenplay_analysis(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            scripts = base / "input" / "episodes"
            scripts.mkdir(parents=True)
            (scripts / "EP01.txt").write_text("第一集\n1-1 茅草屋 日 内", encoding="utf-8")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", {"schema_version": "series-screenplay-analysis/v1"})

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-direction", "", "", "")
                detail = get_agent_run(base, "P", "series-direction", run["runId"])

            self.assertTrue(any(row["path"] == "artifacts/series/screenplay-analysis.json" for row in detail["context"]["sources"]))
            self.assertNotIn("asset-catalog", json.dumps(detail["context"], ensure_ascii=False))

    def test_series_pipeline_state_marks_first_stage_ready_without_script_check(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            (base / "input" / "episodes").mkdir(parents=True)
            (base / "input" / "episodes" / "EP01.txt").write_text("第一集", encoding="utf-8")
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                state = get_series_pipeline_state(base, "P")
            self.assertEqual(state["stages"]["series-screenplay"]["status"], "ready")
            self.assertEqual(state["stages"]["series-direction"]["status"], "not_ready")

    def test_series_pipeline_state_reports_formal_production_counts(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "Test", "options": {}})
            (base / "input" / "episodes").mkdir(parents=True)
            (base / "input" / "episodes" / "EP01.txt").write_text("Episode one", encoding="utf-8")
            write_json(base / "artifacts" / "series" / "screenplay-analysis.json", {"chapters": [{}, {}]})
            write_json(base / "artifacts" / "series" / "asset-catalog.json", {
                "assets": {"characters": [{"asset_id": "C1"}], "scenes": [{"asset_id": "S1"}], "props": [{"asset_id": "P1"}]},
            })
            write_json(base / "artifacts" / "series" / "continuity-sheet.json", {"scenes": [{}, {}, {}]})

            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                state = get_series_pipeline_state(base, "P")

            self.assertEqual(state["source"]["chapterCount"], 2)
            self.assertEqual(state["source"]["sceneCount"], 3)
            self.assertEqual(state["source"]["assetCount"], 3)

    def test_formal_series_artifact_only_reads_known_formal_outputs(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "artifacts" / "series" / "continuity-sheet.json", {"scenes": [{"scene_id": "EP01-SC01"}]})
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                artifact = get_formal_series_artifact(base, "P", "continuity-sheet")
                self.assertEqual(artifact["scenes"][0]["scene_id"], "EP01-SC01")
                with self.assertRaises(ValueError):
                    get_formal_series_artifact(base, "P", "../../project")

    def test_series_pipeline_state_marks_invalid_completed_run_as_failed(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            (base / "input" / "episodes").mkdir(parents=True)
            (base / "input" / "episodes" / "EP01.txt").write_text("第一集", encoding="utf-8")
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
            candidate = {"project_id": "P", "verification": {"ready_for_confirmation": False}}

            with patch("server.agent_runtime.series_pipeline.Draft202012Validator.iter_errors", return_value=[]):
                errors = validate_stage_output(candidate, "series-continuity", base)

            self.assertEqual(errors, [])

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
                "source_ref": "input/episodes/EP01.txt",
                "episode_id": "EP01",
                "scene_id": "EP01-SC01",
                "note": "人物行分别列出两个身份。",
            }],
        }]

        errors = list(Draft202012Validator(schema).iter_errors(candidate))

        self.assertTrue(any(list(error.absolute_path) == ["conflicts", 0, "target_refs"] and "too long" in error.message for error in errors))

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
                "verification": {"ready_for_confirmation": False, "notes": "已完成自动核验"},
            }
            resolution = {
                "conflictId": "CONT-CONFLICT-002",
                "decision": "绑定现有牡丹",
                "selectedTargetRef": "PROP-0007",
                "effectiveSceneId": "EP07-SC01",
            }

            resolved = apply_continuity_resolutions(candidate, [resolution], base)

            self.assertTrue(resolved["verification"]["ready_for_confirmation"])
            self.assertFalse(resolved["conflicts"][0]["blocking"])
            self.assertEqual(resolved["changes"]["append_scenes"][0]["props"][0]["asset_id"], "PROP-0007")
            self.assertEqual(candidate["changes"]["append_scenes"][0]["props"], [])

    def test_state_resolution_rewrites_effective_event_and_propagates_final_state(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            usage = lambda state, events=None: {
                "asset_id": "CHAR-0004",
                "start_state": {"intrinsic_state": state, "location": "屋内"},
                "events": events or [],
            }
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
                    {"scene_id": "EP01-SC01", "scene_order": 1, "episode_id": "EP01", "characters": [usage("重伤", [{"event_id": "EP01-SC01-E001", "state_delta": {"intrinsic_state": "死亡"}, "reason": "原文"}])], "props": []},
                    {"scene_id": "EP02-SC01", "scene_order": 2, "episode_id": "EP02", "characters": [usage("死亡")], "props": []},
                    {"scene_id": "EP03-SC01", "scene_order": 3, "episode_id": "EP03", "characters": [usage("死亡", [{"event_id": "EP03-SC01-E001", "state_delta": {"intrinsic_state": "短暂苏醒"}, "reason": "原文"}])], "props": []},
                ], "replace_scenes": []},
                "verification": {"ready_for_confirmation": False, "notes": ""},
            }
            resolution = {
                "conflictId": "CONT-CONFLICT-001",
                "decision": "按重伤昏迷处理",
                "effectiveSceneId": "EP01-SC01",
                "resultingState": "重伤昏迷，被误认为死亡",
                "applyAt": "scene_end",
            }

            resolved = apply_continuity_resolutions(candidate, [resolution], base)
            scenes = resolved["changes"]["append_scenes"]

            self.assertEqual(scenes[0]["characters"][0]["events"][0]["state_delta"]["intrinsic_state"], "重伤昏迷，被误认为死亡")
            self.assertEqual(scenes[1]["characters"][0]["start_state"]["intrinsic_state"], "重伤昏迷，被误认为死亡")
            self.assertEqual(scenes[2]["characters"][0]["start_state"]["intrinsic_state"], "重伤昏迷，被误认为死亡")
            self.assertEqual(scenes[2]["characters"][0]["events"][0]["state_delta"]["intrinsic_state"], "短暂苏醒")

    def test_candidate_revision_is_merged_into_unconfirmed_initial_continuity_base(self):
        base_scene = {"scene_id": "EP01-SC01", "scene_order": 1, "episode_id": "EP01", "characters": [], "props": []}
        next_scene = {"scene_id": "EP02-SC01", "scene_order": 2, "episode_id": "EP02", "characters": [], "props": []}
        revision_base = {
            "mode": "initial",
            "source_context": {"expected_scene_ids": ["EP01-SC01", "EP02-SC01"], "user_requirements": "旧要求", "revision_reason": ""},
            "changes": {"append_scenes": [base_scene, next_scene], "replace_scenes": [], "affected_following_scene_ids": []},
            "conflicts": [],
            "verification": {"ready_for_confirmation": False},
        }
        replacement = {**next_scene, "scene_title": "修订后的第二场"}
        revision = {
            "mode": "revision",
            "source_context": {"user_requirements": "补齐资产绑定", "revision_reason": "正式资产已更新"},
            "changes": {"append_scenes": [], "replace_scenes": [replacement], "affected_following_scene_ids": []},
            "conflicts": [{"conflict_id": "CONT-CONFLICT-001"}],
            "verification": {"ready_for_confirmation": False, "notes": "待裁决"},
        }

        merged = merge_continuity_candidate_revision(revision, revision_base)

        self.assertEqual(merged["mode"], "initial")
        self.assertEqual([row["scene_id"] for row in merged["changes"]["append_scenes"]], ["EP01-SC01", "EP02-SC01"])
        self.assertEqual(merged["changes"]["append_scenes"][1]["scene_title"], "修订后的第二场")
        self.assertEqual(merged["source_context"]["user_requirements"], "补齐资产绑定")
        self.assertEqual(merged["conflicts"], revision["conflicts"])

    def test_confirmed_screenplay_run_writes_review_and_formal_artifact(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(base / "project.json", {"projectId": "P", "name": "测试项目", "options": {}})
            (base / "input" / "episodes").mkdir(parents=True)
            (base / "input" / "episodes" / "EP01.txt").write_text("第1集\n房间里，小禾决定离开。", encoding="utf-8")
            with patch("server.agent_runtime.service.get_project_base", return_value=base):
                run = create_agent_run(base, "P", "series-screenplay", "", "", "")
                directory = base / "artifacts" / "agent_runs" / "series-screenplay" / run["runId"]
                run["status"] = "completed"
                write_json(directory / "run.json", run)
                output = minimal_screenplay_output()
                output["source_history"][0]["task_id"] = run["runId"]
                write_json(directory / "raw-output.json", output)
                write_json(directory / "coverage.json", {"complete": True, "errors": [], "manifestDigest": "test"})
                confirmed = review_agent_run(base, "P", "series-screenplay", run["runId"], True)
                detail = get_agent_run(base, "P", "series-screenplay", run["runId"])
            self.assertEqual(confirmed["reviewStatus"], "confirmed")
            self.assertTrue((base / "artifacts" / "series" / "screenplay-analysis.json").is_file())
            self.assertIn("完整全剧剧情梗概", detail["reviewMarkdown"])
            self.assertEqual(detail["formalArtifact"], "artifacts/series/screenplay-analysis.json")

    def test_agent_auth_errors_are_actionable_and_never_persist_credentials(self):
        line = '{"type":"turn.failed","error":{"message":"401 Unauthorized: Incorrect API key provided: sk-1234567890SECRET"}}'

        kind, message = compact_event(line)

        self.assertEqual(kind, "error")
        self.assertEqual(message, "模型 Provider 认证失败，请检查本机 Codex 配置中的 Base URL 与 Key。")
        self.assertNotIn("SECRET", sanitize_sensitive_message("failed sk-1234567890SECRET"))


def evidence(text: str = "爷爷撞到床角倒地"):
    return {"sourceType": "screenplay", "sourceRef": "EP01", "episodeId": "EP01", "sceneId": "1-1", "evidenceType": "exact", "text": text}


def valid_asset_agent_output():
    return {
        "summary": "资产候选",
        "assetDrafts": [{
            "operation": "create", "kind": "characters", "assetId": "CHAR-GRANDPA", "versionId": "CHAR-GRANDPA-v01",
            "mergeTargetAssetId": "", "mergeTargetVersionId": "", "name": "爷爷", "versionName": "病重版", "aliases": ["老头"],
            "briefDescription": "病重老人", "changes": [{"field": "brief_description", "value": "病重老人"}],
            "evidence": [evidence()], "confidence": "high",
        }],
        "usageDrafts": [{
            "operation": "create", "assignmentId": "", "episodeId": "EP01", "sceneId": "1-1", "kind": "characters",
            "assetId": "CHAR-GRANDPA", "versionId": "CHAR-GRANDPA-v01", "source": "agent-candidate", "note": "本场出现",
            "evidence": [evidence()], "confidence": "high",
        }],
        "stateDrafts": [{
            "operation": "create", "eventId": "", "episodeId": "EP01", "sceneId": "1-1", "sequence": 10, "kind": "characters",
            "assetId": "CHAR-GRANDPA", "versionId": "CHAR-GRANDPA-v01", "intrinsicState": "倒地", "relationState": "床角附近",
            "source": "agent-candidate", "note": "不能确认死亡", "sourceQuote": "爷爷撞到床角倒地", "evidence": [evidence()], "confidence": "high",
        }],
        "conflicts": [],
    }


def mcp_event(tool: str, arguments: dict):
    return {"type": "item.completed", "item": {"type": "mcp_tool_call", "tool": tool, "arguments": arguments, "status": "completed", "error": None}}


def minimal_screenplay_output():
    location = {"source_ref": "input/episodes/EP01.txt", "episode_id": "EP01", "scene_id": ""}
    return {
        "schema_version": "series-screenplay-analysis/v1",
        "artifact_type": "current",
        "project_id": "P",
        "series_title": "测试项目",
        "source_history": [{
            "task_id": "RUN-1",
            "screenplay_manifest_ref": "input/episodes",
            "episode_ids": ["EP01"],
            "project_requirements": "",
            "official_setting_refs": [],
        "settings": {"chapter_min_chars": 10000},
        }],
        "series_analysis": {
            "full_story_synopsis": "小禾在房间里决定离开，并为自己的选择承担后果。",
            "core_conflict": "小禾的自我选择与既有生活发生冲突。",
            "themes": ["选择"],
            "creative_positioning": {"target_audience": "短剧观众", "genre_tone_tags": ["现实"], "world_background": "当代城市"},
            "world_rules": [],
            "characters": [{
                "name": "小禾", "aliases": [], "story_positioning": "主角",
                "basic_identity": {"gender": "女", "apparent_age": "青年", "actual_age": "", "species_or_identity": "人类", "occupation_or_status": "普通人"},
                "personality_tags": ["果断"], "profile": "在压力中决定离开旧生活。", "affiliations": [], "source_locations": [location],
            }],
        },
        "episode_summaries": [{"episode_id": "EP01", "title": "离开", "synopsis": "小禾在房间里决定离开，故事以她迈出第一步结束。"}],
        "chapters": [{"chapter_id": "ARC01", "title": "离开", "episode_ids": ["EP01"], "summary": "小禾做出改变生活的决定。"}],
        "issues": [],
    }


if __name__ == "__main__":
    unittest.main()
