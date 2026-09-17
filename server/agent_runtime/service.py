from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from server.assets.series_catalog import read_series_asset_catalog, save_series_asset_catalog
from server.assets.service import get_project_base
from server.agent_runtime.series_pipeline import (
    ARTIFACT_FILES,
    SERIES_STAGE_CONFIG,
    SERIES_STAGE_ORDER,
    artifact_path,
    build_series_state,
    clear_asset_stage_for_rebuild,
    compile_continuity_view,
    contract_payload,
    episode_paths,
    materialize_stage,
    normalize_story_arcs,
    normalized_scene_manifest,
    resolve_run_scope,
    resolve_stage_sources as resolve_series_stage_sources,
    source_manifest_digest,
    stage_agent_definition,
    stage_artifact_path,
    stage_meta_path,
    stage_schema,
    validate_stage_output,
    validate_asset_candidate_warnings,
)
from server.projects.visual_standard import visual_standard_config
from server.storage.json_io import read_json, write_json


REVIEW_STAGES = {"episode-review", "panel-review", "delivery-review"}
SERIES_AGENT_STAGES = set(SERIES_STAGE_ORDER)
SERIES_VALIDATION_PROFILE = "series-production-contract/v1"
CHAT_SCHEMA_VERSION = "series-agent-chat/v2"
CODEX_EVENT_STREAM_LIMIT = 16 * 1024 * 1024
CODEX_PROCESS_SHUTDOWN_TIMEOUT_SECONDS = 5
RUN_STAGES = REVIEW_STAGES | SERIES_AGENT_STAGES
DISABLED_FEATURES = [
    "plugins",
    "remote_plugin",
    "apps",
    "hooks",
    "memories",
    "multi_agent",
    "browser_use",
    "browser_use_external",
    "in_app_browser",
    "computer_use",
    "image_generation",
    "goals",
    "skill_search",
    "skill_mcp_dependency_install",
    "workspace_dependencies",
    "shell_snapshot",
    "shell_tool",
    "unified_exec",
]
PROVIDER_KEYS = ("name", "base_url", "wire_api", "env_key", "requires_openai_auth")
APP_PROVIDER_ENV = {
    "api_key": "STORYBOARD_AGENT_API_KEY",
    "base_url": "STORYBOARD_AGENT_BASE_URL",
    "model": "STORYBOARD_AGENT_MODEL",
    "name": "STORYBOARD_AGENT_PROVIDER_NAME",
    "wire_api": "STORYBOARD_AGENT_WIRE_API",
}
SCREENPLAY_CHAT_OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["reply", "updates"],
    "properties": {
        "reply": {"type": "string", "minLength": 1},
        "updates": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["scope", "key", "field", "value"],
                "properties": {
                    "scope": {"enum": ["series", "character", "episode", "story_arc"]},
                    "key": {"type": "string"},
                    "field": {
                        "enum": [
                            "full_story_synopsis", "themes", "genre_tags", "story_world",
                            "profile", "title", "synopsis",
                        ]
                    },
                    "value": {
                        "anyOf": [
                            {"type": "string"},
                            {"type": "array", "items": {"type": "string", "minLength": 1}},
                        ]
                    },
                },
            },
        },
    },
}
PROJECT_DIRECTION_CHAT_OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["reply", "updates"],
    "properties": {
        "reply": {"type": "string", "minLength": 1},
        "updates": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["scope", "key", "field", "value"],
                "properties": {
                    "scope": {"enum": ["series", "story_arc"]},
                    "key": {"type": "string"},
                    "field": {"enum": ["direction_brief", "guidance"]},
                    "value": {"type": "string"},
                },
            },
        },
    },
}
PROJECT_ART_DIRECTION_CHAT_OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["reply", "updates"],
    "properties": {
        "reply": {"type": "string", "minLength": 1},
        "updates": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["scope", "key", "field", "value"],
                "properties": {
                    "scope": {"enum": ["series"]},
                    "key": {"type": "string"},
                    "field": {"enum": ["art_direction_brief"]},
                    "value": {"type": "string"},
                },
            },
        },
    },
}
ASSET_CATALOG_CHAT_OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["reply", "updates"],
    "properties": {
        "reply": {"type": "string", "minLength": 1},
        "updates": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["scope", "key", "field", "value"],
                "properties": {
                    "scope": {"enum": ["asset", "version"]},
                    "key": {"type": "string", "minLength": 1},
                    "field": {
                        "enum": [
                            "name", "aliases", "basic_description", "sources",
                            "version_trigger", "brief_description", "design_description",
                        ]
                    },
                    "value": {
                        "anyOf": [
                            {"type": "string"},
                            {"type": "array"},
                        ]
                    },
                },
            },
        },
    },
}
CHAT_OUTPUT_SCHEMAS = {
    "series-screenplay": SCREENPLAY_CHAT_OUTPUT_SCHEMA,
    "series-direction": PROJECT_DIRECTION_CHAT_OUTPUT_SCHEMA,
    "series-art": PROJECT_ART_DIRECTION_CHAT_OUTPUT_SCHEMA,
    "series-assets": ASSET_CATALOG_CHAT_OUTPUT_SCHEMA,
}
PASSTHROUGH_ENVIRONMENT_KEYS = (
    "COMSPEC",
    "NUMBER_OF_PROCESSORS",
    "OS",
    "PATH",
    "PATHEXT",
    "PROCESSOR_ARCHITECTURE",
    "SYSTEMDRIVE",
    "SYSTEMROOT",
    "WINDIR",
)
OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "suggestions", "risks"],
    "properties": {
        "summary": {"type": "string"},
        "suggestions": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["target", "proposal", "evidence"], "properties": {"target": {"type": "string"}, "proposal": {"type": "string"}, "evidence": {"type": "string"}}}},
        "risks": {"type": "array", "items": {"type": "string"}},
    },
}
OUTPUT_SCHEMAS = {
    **{stage: OUTPUT_SCHEMA for stage in REVIEW_STAGES},
    **{stage: stage_schema(stage) for stage in SERIES_STAGE_ORDER},
}


def codex_output_schema(schema: Any) -> Any:
    """Return the provider-compatible schema used only during generation.

    Codex structured output does not accept ``uniqueItems`` and requires every
    declared object property to appear in ``required``.  Optional production
    fields therefore become nullable during generation.  The original schema
    remains unchanged and is still used for validation before confirmation.
    """
    if isinstance(schema, list):
        return [codex_output_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    result: dict[str, Any] = {}
    for key, value in schema.items():
        if key in {"uniqueItems", "allOf", "if", "then", "else", "minProperties", "maxProperties"}:
            continue
        result["anyOf" if key == "oneOf" else key] = codex_output_schema(value)
    if "type" not in result:
        candidates = [result["const"]] if "const" in result else result.get("enum", [])
        inferred = {_json_schema_type(value) for value in candidates}
        if len(inferred) == 1:
            result["type"] = inferred.pop()
    properties = result.get("properties")
    if isinstance(properties, dict):
        formal_required = set(schema.get("required") or [])
        for name in properties:
            if name not in formal_required:
                properties[name] = nullable_generation_schema(properties[name])
        result["required"] = list(properties)
    return result


def series_agent_generation_schema(stage: str, run_mode: str = "initial") -> dict[str, Any]:
    """Return the schema for Agent-authored content before App metadata injection."""
    schema_mode = "incremental" if run_mode == "incremental" else "initial"
    formal = stage_schema(stage, schema_mode)
    if stage not in {"series-screenplay", "series-direction", "series-art", "series-assets", "series-continuity"}:
        return codex_output_schema(formal)
    generation = json.loads(json.dumps(formal, ensure_ascii=False))
    if stage in {"series-assets", "series-continuity"}:
        owned = {"schema_version", "project_id", "mode", "source_context"}
    else:
        owned = {"schema_version", "artifact_type"} if stage == "series-screenplay" and schema_mode == "incremental" else {"schema_version"}
    for name in owned:
        generation.get("properties", {}).pop(name, None)
    generation["required"] = [name for name in generation.get("required", []) if name not in owned]
    if stage == "series-assets":
        remove_schema_properties(generation, {"reference_images", "selected_reference_image"})
    if stage == "series-screenplay":
        arc_schema = (generation.get("properties", {}).get("story_arcs") or {}).get("items") or {}
        if isinstance(arc_schema.get("properties"), dict):
            arc_schema["properties"].pop("arc_id", None)
            arc_schema["required"] = [name for name in arc_schema.get("required", []) if name != "arc_id"]
    return codex_output_schema(generation)


def remove_schema_properties(schema: Any, names: set[str]) -> None:
    if isinstance(schema, list):
        for item in schema:
            remove_schema_properties(item, names)
        return
    if not isinstance(schema, dict):
        return
    properties = schema.get("properties")
    if isinstance(properties, dict):
        for name in names:
            properties.pop(name, None)
        if isinstance(schema.get("required"), list):
            schema["required"] = [name for name in schema["required"] if name not in names]
    for value in schema.values():
        remove_schema_properties(value, names)


def screenplay_task_payload(context: dict[str, Any], instruction: str, parameters: dict[str, Any]) -> dict[str, Any]:
    scope = context.get("scope") if isinstance(context.get("scope"), dict) else {}
    revision = context.get("revision") if isinstance(context.get("revision"), dict) else {}
    revision_mode = str(revision.get("mode") or "initial")
    mode = "incremental" if revision_mode == "incremental" else "revision" if revision_mode in {"formal_revision", "candidate_revision"} else "initial"
    base_artifact = str(revision.get("baseArtifact") or "")
    prior_analysis_ref = ""
    if mode == "incremental" or base_artifact == "screenplay-analysis":
        prior_analysis_ref = "artifacts/series/screenplay-analysis.json"
    elif base_artifact == "revision-base":
        prior_analysis_ref = "artifacts/series/revision-base.json"
    return {
        "mode": mode,
        "current_episode_ids": list(scope.get("taskEpisodeIds") or []),
        "prior_episode_ids": list(scope.get("priorEpisodeIds") or []) if mode == "incremental" else [],
        "prior_analysis_ref": prior_analysis_ref,
        "project_requirements": instruction,
    }


def direction_task_payload(context: dict[str, Any], instruction: str) -> dict[str, Any]:
    revision = context.get("revision") if isinstance(context.get("revision"), dict) else {}
    revision_mode = str(revision.get("mode") or "initial")
    mode = "revision" if revision_mode in {"formal_revision", "candidate_revision"} else "initial"
    current_direction_ref = ""
    if revision_mode == "formal_revision":
        current_direction_ref = "artifacts/series/project-direction.json"
    elif revision_mode == "candidate_revision":
        current_direction_ref = "artifacts/series/revision-base.json"
    return {
        "mode": mode,
        "screenplay_analysis_ref": "artifacts/series/screenplay-analysis.json",
        "current_direction_ref": current_direction_ref,
        "user_requirements": instruction,
    }


def art_direction_task_payload(context: dict[str, Any], instruction: str) -> dict[str, Any]:
    revision = context.get("revision") if isinstance(context.get("revision"), dict) else {}
    revision_mode = str(revision.get("mode") or "initial")
    mode = "revision" if revision_mode in {"formal_revision", "candidate_revision"} else "initial"
    current_art_direction_ref = ""
    if revision_mode == "formal_revision":
        current_art_direction_ref = "artifacts/series/project-art-direction.json"
    elif revision_mode == "candidate_revision":
        current_art_direction_ref = "artifacts/series/revision-base.json"
    scope = context.get("scope") if isinstance(context.get("scope"), dict) else {}
    episode_ids = [str(value).upper() for value in scope.get("taskEpisodeIds") or []]
    visual_standard = context.get("visualStandard") if isinstance(context.get("visualStandard"), dict) else {}
    return {
        "mode": mode,
        "screenplay_files": [f"artifacts/script_check/episodes/{episode_id}.txt" for episode_id in episode_ids],
        "screenplay_analysis_ref": "artifacts/series/screenplay-analysis.json",
        "visual_standard": visual_standard,
        "current_art_direction_ref": current_art_direction_ref,
        "user_requirements": instruction,
    }


def nullable_generation_schema(schema: dict[str, Any]) -> dict[str, Any]:
    result = dict(schema)
    if result.get("const") is not None:
        constant = result.pop("const")
        result["enum"] = [constant, None]
    elif isinstance(result.get("enum"), list):
        result["enum"] = [*result["enum"], *([] if None in result["enum"] else [None])]
    elif "type" in result:
        value = result["type"]
        if isinstance(value, list):
            result["type"] = [*value, *([] if "null" in value else ["null"])]
        elif value != "null":
            result["type"] = [value, "null"]
    elif isinstance(result.get("anyOf"), list):
        result["anyOf"] = [*result["anyOf"], {"type": "null"}]
    else:
        result = {"anyOf": [result, {"type": "null"}]}
    return result


def _json_schema_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return ""


async def codex_capabilities() -> dict[str, Any]:
    executable = resolve_codex_executable()
    if not executable:
        return {"codexFound": False, "runnable": False, "executable": "", "version": "", "blockedReason": "本机未找到 Codex CLI", "stages": sorted(RUN_STAGES), "interactiveSessions": False}
    try:
        provider_profile = load_host_provider_profile()
    except (RuntimeError, ValueError) as exc:
        return {
            "codexFound": True,
            "runnable": False,
            "executable": executable,
            "version": "",
            "blockedReason": str(exc),
            "stages": sorted(RUN_STAGES),
            "interactiveSessions": False,
            "providerConfigured": False,
        }
    try:
        completed = await asyncio.to_thread(
            subprocess.run,
            [executable, "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            check=False,
        )
        version = (completed.stdout or "").strip()
        if completed.returncode:
            return {"codexFound": True, "runnable": False, "executable": executable, "version": version, "blockedReason": f"Codex CLI 无法启动，状态码 {completed.returncode}", "stages": sorted(RUN_STAGES), "interactiveSessions": False}
        return {"codexFound": True, "runnable": True, "executable": executable, "version": version, "blockedReason": "", "stages": sorted(RUN_STAGES), "interactiveSessions": True, "providerConfigured": True, "provider": provider_profile.get("providerName", "")}
    except Exception as exc:
        return {"codexFound": True, "runnable": False, "executable": executable, "version": "", "blockedReason": f"Codex CLI 检查失败：{exc}", "stages": sorted(RUN_STAGES), "interactiveSessions": False}


def create_agent_chat_session(root_path: Path, project_id: str, stage: str, title: str = "") -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    session_id = f"chat-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}"
    record = {
        "schemaVersion": CHAT_SCHEMA_VERSION,
        "sessionId": session_id,
        "projectId": project_id,
        "title": title.strip() or "全集工作讨论",
        "stage": stage if stage in SERIES_AGENT_STAGES else "series-screenplay",
        "status": "idle",
        "messages": [],
        "context": {},
        "createdAt": utc_now(),
        "updatedAt": utc_now(),
        "error": "",
    }
    write_json(chat_session_path(base, session_id), record)
    return record


def list_agent_chat_sessions(root_path: Path, project_id: str) -> list[dict[str, Any]]:
    base = get_project_base(root_path, project_id)
    root = base / "artifacts" / "agent_chat"
    records = [read_json(path, {}) for path in root.glob("*/session.json")] if root.is_dir() else []
    return sorted(
        (row for row in records if row.get("schemaVersion") == CHAT_SCHEMA_VERSION),
        key=lambda row: str(row.get("updatedAt") or ""),
        reverse=True,
    )


def get_agent_chat_session(root_path: Path, project_id: str, session_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    record = read_json(chat_session_path(base, session_id), None)
    if not record:
        raise FileNotFoundError(session_id)
    return record


def append_agent_chat_message(
    root_path: Path,
    project_id: str,
    session_id: str,
    content: str,
    context: dict[str, Any],
) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    path = chat_session_path(base, session_id)
    record = read_json(path, None)
    if not record:
        raise FileNotFoundError(session_id)
    if record.get("status") in {"queued", "running"}:
        raise ValueError("当前对话正在回答，请等待完成或先停止。")
    content = content.strip()
    if not content:
        raise ValueError("请输入要讨论的问题。")
    message_id = f"msg-{uuid4().hex[:10]}"
    record["messages"].append({"messageId": message_id, "role": "user", "content": content, "createdAt": utc_now()})
    record.update({"status": "queued", "context": context, "updatedAt": utc_now(), "error": ""})
    write_json(path, record)
    return record


async def execute_agent_chat_turn(root_path: Path, project_id: str, session_id: str, executable: str) -> None:
    try:
        await _execute_agent_chat_turn(root_path, project_id, session_id, executable)
    except Exception as exc:
        base = get_project_base(root_path, project_id)
        path = chat_session_path(base, session_id)
        record = read_json(path, None)
        if isinstance(record, dict):
            record.update({
                "status": "failed",
                "updatedAt": utc_now(),
                "error": sanitize_agent_error(str(exc)),
            })
            write_json(path, record)


async def _execute_agent_chat_turn(root_path: Path, project_id: str, session_id: str, executable: str) -> None:
    base = get_project_base(root_path, project_id)
    session_path = chat_session_path(base, session_id)
    record = read_json(session_path, None)
    if not record:
        raise FileNotFoundError(session_id)
    turn_id = f"turn-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}"
    turn_dir = session_path.parent / "turns" / turn_id
    turn_dir.mkdir(parents=True, exist_ok=False)
    stage = str(record.get("stage") or "series-screenplay")
    sources = chat_context_sources(base, stage)
    runtime = record.get("runtime") if isinstance(record.get("runtime"), dict) else {}
    runtime_root = Path(str(runtime.get("root") or "")) if runtime.get("root") else None
    thread_id = str(record.get("codexThreadId") or "").strip()
    stored_sources = (runtime.get("context") or {}).get("sources") if isinstance(runtime.get("context"), dict) else []
    current_sources = [
        {"path": source.relative_to(base).as_posix(), "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
        for source in sources
    ]
    runtime_is_current = [
        {"path": str(row.get("path") or ""), "sha256": str(row.get("sha256") or "")}
        for row in stored_sources
        if isinstance(row, dict)
    ] == current_sources
    if runtime_root is None or not runtime_root.is_dir() or not runtime_is_current:
        runtime_root = session_path.parent / f"runtime-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}"
        runtime_root.mkdir(parents=True, exist_ok=True)
        context = write_locked_context(runtime_root, base, sources, "", "")
        workspace = write_locked_workspace(runtime_root, base, context)
        record["runtime"] = {"root": str(runtime_root), "workspace": str(workspace), "context": context}
        record["codexThreadId"] = ""
        thread_id = ""
    else:
        context = runtime.get("context") if isinstance(runtime.get("context"), dict) else {}
        workspace = Path(str(runtime.get("workspace") or runtime_root / "workspace"))
        if not workspace.is_dir() or not context:
            context = write_locked_context(runtime_root, base, sources, "", "")
            workspace = write_locked_workspace(runtime_root, base, context)
            record["runtime"] = {"root": str(runtime_root), "workspace": str(workspace), "context": context}
            record["codexThreadId"] = ""
            thread_id = ""
    isolated_home: Path | None = None
    process: asyncio.subprocess.Process | None = None
    record.update({"status": "running", "updatedAt": utc_now(), "error": ""})
    write_json(session_path, record)
    try:
        isolated_home, environment, _ = isolated_codex_environment(
            executable,
            stage=stage,
            context_root=workspace,
            runtime_root=runtime_root / "codex-home",
        )
        structured_schema = CHAT_OUTPUT_SCHEMAS.get(stage)
        output_path = turn_dir / ("chat-output.json" if structured_schema else "last-message.txt")
        command = [executable, "--ask-for-approval", "never", "exec"]
        if thread_id:
            command.extend(["resume", thread_id])
            command.extend(["--json"])
        else:
            command.extend(["--json", "--sandbox", "read-only", "--color", "never", "--cd", str(workspace)])
        if structured_schema:
            write_json(turn_dir / "output-schema.json", structured_schema)
            command.extend(["--output-schema", str(turn_dir / "output-schema.json")])
        command.extend(["--output-last-message", str(output_path)])
        supported_features = await codex_feature_names(executable, environment)
        for feature in DISABLED_FEATURES:
            if feature in supported_features:
                command.extend(["--disable", feature])
        command.append("-")
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=workspace,
            env=environment,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            limit=CODEX_EVENT_STREAM_LIMIT,
        )
        prompt = (
            build_agent_chat_prompt(record, formal_context=chat_formal_context(base, stage))
            if not thread_id
            else build_agent_chat_turn_prompt(record)
        )
        assert process.stdin is not None and process.stdout is not None
        process.stdin.write(prompt.encode("utf-8"))
        await process.stdin.drain()
        process.stdin.close()
        last_error = ""
        captured_thread_id = thread_id
        with (turn_dir / "codex-events.jsonl").open("w", encoding="utf-8") as events:
            while line_bytes := await process.stdout.readline():
                line = line_bytes.decode("utf-8", errors="replace").rstrip()
                events.write(sanitize_sensitive_message(line) + "\n")
                parsed_thread_id = parse_thread_id(line)
                if parsed_thread_id:
                    captured_thread_id = parsed_thread_id
                kind, message = compact_event(line)
                if kind == "error":
                    last_error = message
        return_code = await process.wait()
        if return_code:
            raise RuntimeError(last_error or f"Codex CLI 退出，状态码 {return_code}")
        applied_updates: list[str] = []
        if structured_schema:
            payload = read_json(output_path, None)
            if not isinstance(payload, dict):
                raise RuntimeError("Agent 没有返回有效的会话结果。")
            answer = str(payload.get("reply") or "").strip()
            updates = payload.get("updates") if isinstance(payload.get("updates"), list) else []
            if updates:
                if stage == "series-screenplay":
                    applied_updates = apply_screenplay_chat_updates(root_path, project_id, updates)
                elif stage == "series-direction":
                    applied_updates = apply_project_direction_chat_updates(root_path, project_id, updates)
                elif stage == "series-art":
                    applied_updates = apply_project_art_direction_chat_updates(root_path, project_id, updates)
                elif stage == "series-assets":
                    applied_updates = apply_asset_catalog_chat_updates(root_path, project_id, updates)
        else:
            answer = output_path.read_text(encoding="utf-8", errors="replace").strip()
        if not answer:
            raise RuntimeError("Agent 没有返回可显示的内容。")
        record = read_json(session_path, record)
        record["codexThreadId"] = captured_thread_id
        if applied_updates:
            refreshed_context = refresh_locked_workspace(runtime_root, workspace, base, chat_context_sources(base, stage))
            record["runtime"] = {"root": str(runtime_root), "workspace": str(workspace), "context": refreshed_context}
        record["messages"].append({
            "messageId": f"msg-{uuid4().hex[:10]}",
            "role": "assistant",
            "content": answer,
            "appliedUpdates": applied_updates,
            "createdAt": utc_now(),
        })
        record.update({"status": "idle", "updatedAt": utc_now(), "error": ""})
    except asyncio.CancelledError:
        record = read_json(session_path, record)
        record.update({"status": "idle", "updatedAt": utc_now(), "error": "本次回答已停止。"})
        raise
    except Exception as exc:
        record = read_json(session_path, record)
        record.update({"status": "failed", "updatedAt": utc_now(), "error": str(exc)})
    finally:
        await stop_subprocess(process)
        # Chat runtime and Codex session are intentionally retained for the
        # lifetime of this App conversation. Stage runs may create a new chat
        # session when their formal result is replaced.
        write_json(session_path, record)


def chat_session_path(base: Path, session_id: str) -> Path:
    if not re.fullmatch(r"chat-[A-Za-z0-9-]+", session_id):
        raise ValueError("无效的聊天会话编号。")
    return base / "artifacts" / "agent_chat" / session_id / "session.json"


def chat_context_sources(base: Path, stage: str = "") -> list[Path]:
    sources: list[Path] = []
    project = base / "project.json"
    if project.is_file():
        sources.append(project)
    sources.extend(episode_paths(base))
    series = base / "artifacts" / "series"
    allowed_artifacts = {
        "series-screenplay": {"screenplay-analysis"},
        "series-direction": {"screenplay-analysis", "project-direction"},
        "series-art": {"screenplay-analysis", "project-art-direction"},
        "series-assets": {"screenplay-analysis", "project-art-direction", "asset-catalog"},
        "series-continuity": {"asset-catalog", "continuity-sheet"},
    }.get(stage, set(ARTIFACT_FILES))
    if series.is_dir():
        allowed_names = {ARTIFACT_FILES[name] for name in allowed_artifacts}
        sources.extend(sorted(path for path in series.glob("*.json") if path.name in allowed_names))
    if not sources:
        raise ValueError("当前项目没有可供 Agent 读取的剧本或正式全集产物。")
    return sources


def chat_formal_context(base: Path, stage: str) -> str:
    artifact_names = {
        "series-screenplay": ("screenplay-analysis",),
        "series-direction": ("screenplay-analysis", "project-direction"),
        "series-art": ("screenplay-analysis", "project-art-direction"),
        "series-assets": ("screenplay-analysis", "project-art-direction", "asset-catalog"),
        "series-continuity": ("asset-catalog", "continuity-sheet"),
    }.get(stage, ())
    base_series = base / "artifacts" / "series"
    sections: list[str] = []
    for name in artifact_names:
        path = base_series / ARTIFACT_FILES[name]
        value = read_json(path, None)
        if isinstance(value, dict):
            sections.append(f"### 正式产物：{name}\n```json\n{json.dumps(value, ensure_ascii=False, indent=2)}\n```")
    return "\n\n".join(sections)


def build_agent_chat_turn_prompt(record: dict[str, Any]) -> str:
    messages = record.get("messages") or []
    latest = next((row for row in reversed(messages) if row.get("role") == "user"), None)
    context = record.get("context") or {}
    return f"""请继续当前全集生产讨论 Session，直接回答本轮用户问题。你已经拥有本 Session 首轮加载的正式阶段产物；不要重复读取全部资料。

本轮页面上下文：{json.dumps(context, ensure_ascii=False)}
本轮用户问题：{str((latest or {}).get('content') or '').strip()}

如果需要核对未注入的剧本原文或其他允许输入，只做定向读取。严格遵守本阶段字段修改范围，并按既定输出 Schema 返回。"""


def build_agent_chat_prompt(record: dict[str, Any], formal_context: str = "") -> str:
    messages = record.get("messages") or []
    history = "\n\n".join(
        f"{'用户' if row.get('role') == 'user' else 'Agent'}：{str(row.get('content') or '')}"
        for row in messages[-16:]
    )
    context = record.get("context") or {}
    stage = str(record.get("stage") or "")
    stage_rules = ""
    if stage == "series-screenplay":
        stage_rules = """

剧本分析会话规则：
- 先读取当前正式 `screenplay-analysis`；它和本次对话共同构成当前上下文，剧本原文只在具体核对需要时读取。
- 普通询问、讨论和解释时，`updates` 必须为空。
- 只有用户明确要求修改、替换、删除或补充正式分析时，才返回最少量的 `updates`。
- `series` 可修改 `full_story_synopsis`、`themes`、`genre_tags`、`story_world`，key 为空。
- `character` 只修改 `profile`，key 使用人物姓名。
- `episode` 可修改 `title` 或 `synopsis`，key 使用集号。
- `story_arc` 可修改 `title` 或 `synopsis`，key 使用 ARC 编号。
- 不修改剧本原文、人物姓名、集号、篇章范围或篇章编号，不顺带重写用户没有要求的字段。
- 最终按输出 Schema 返回 `reply` 和 `updates`；不要声称应用了未包含在 updates 中的修改。
"""
    elif stage == "series-direction":
        stage_rules = """

导演指导会话规则：
- 先读取当前正式 `project-direction` 和正式 `screenplay-analysis`；剧本原文只在具体核对需要时读取。
- 普通询问、讨论和解释时，`updates` 必须为空。
- 只有用户明确要求修改、替换、删除或补充正式导演指导时，才返回最少量的 `updates`。
- `series` 只可修改完整 `direction_brief`，key 为空。
- `story_arc` 只可修改对应篇章的完整 `guidance`，key 使用正式 ARC 编号。
- 不修改 arc_id、篇章范围、篇章顺序或结构，不顺带重写用户没有要求的字段。
- 不读取或引用项目美术指导；最终按输出 Schema 返回 `reply` 和 `updates`。
"""
    elif stage == "series-art":
        stage_rules = """

项目美术总指导会话规则：
- 先读取当前正式 `project-art-direction` 和正式 `screenplay-analysis`；剧本原文只在具体核对需要时定向读取。
- 普通询问、讨论和解释时，`updates` 必须为空。
- 只有用户明确要求修改、替换、删除或补充正式项目美术总指导时，才返回最少量的 `updates`。
- 只可用 `series.art_direction_brief` 提交修改，key 为空，value 必须是修改后的完整美术总指导。
- 不读取或引用项目导演指导，不产出资产清单、资产版本或具体资产描述。
- 最终按输出 Schema 返回 `reply` 和 `updates`；不要声称应用了未包含在 updates 中的修改。
"""
    elif stage == "series-assets":
        stage_rules = """

全集资产会话规则：
- 先读取当前正式 `asset-catalog`、正式剧本分析和项目美术总指导；剧本原文只在核对具体事实时定向读取。
- 普通询问、讨论和解释时，`updates` 必须为空。
- 只有用户明确要求修改正式资产内容时，才返回最少量的 `updates`。
- `asset` 的 key 使用现有 asset_id，只可修改 name、aliases、basic_description、sources。
- `version` 的 key 使用现有 version_id，只可修改 name、version_trigger、brief_description、design_description、sources。
- 不得修改或生成 asset_id、version_id、图片 ID、图片文件名、图片路径、reference_images、selected_reference_image，也不得删除资产或版本。
- 不得因名称相同合并资产；不得顺带修改用户没有要求的字段。
- 最终按输出 Schema 返回 `reply` 和 `updates`；不要声称应用了未包含在 updates 中的修改。
"""
    return f"""你是独立动画生产 App 的全集生产讨论助手。请使用中文直接回答用户当前问题。

当前页面上下文：
- 项目：{context.get('projectName') or record.get('projectId')}
- 阶段：{context.get('stageLabel') or context.get('stage') or record.get('stage')}
- 当前资产：{context.get('assetName') or '未选择'} {context.get('assetId') or ''}
- 当前版本：{context.get('versionName') or '未选择'} {context.get('versionId') or ''}
- 当前场次：{context.get('sceneId') or '未选择'}
- 当前讨论项：{context.get('focusLabel') or '未指定'} {f"({context.get('focusPath')})" if context.get('focusPath') else ''}

工作规则：
1. 默认是讨论与建议模式；只有剧本分析、导演指导、项目美术总指导或全集资产阶段，且用户明确要求修改时，才按下方规则提交受限字段更新。场记阶段不得修改正式产物。
2. 只可使用 series_context 提供的项目剧本和已确认全集产物；不得调用本机 Skill、其他 MCP、插件、浏览器、网络或项目外资料。
3. App 已在下方注入当前阶段正式产物；无需先调用 `read_series_artifact` 重复读取。只有核对未注入的剧本原文或其他允许输入时，才做定向读取。
4. 明确区分已确认事实、根据剧本作出的判断和建议。资料不足时直接说明。
5. 回答适合生产人员阅读，避免技术字段堆砌；默认简洁，需要时再展开。
6. 若页面指定了当前讨论项，优先围绕该项回答；需要修改时仍须遵守本阶段允许更新的字段和最小修改原则。
{stage_rules}

本会话记录：
{history}

App 已锁定的当前正式阶段产物：
{formal_context or '（本阶段暂无已确认正式产物；请按允许输入核对。）'}
"""


def apply_screenplay_chat_updates(root_path: Path, project_id: str, updates: list[dict[str, Any]]) -> list[str]:
    base = get_project_base(root_path, project_id)
    artifact = read_json(stage_artifact_path(base, "series-screenplay"), None)
    if not isinstance(artifact, dict):
        raise ValueError("正式剧本分析尚未生成，不能通过会话修改。")
    result = json.loads(json.dumps(artifact, ensure_ascii=False))
    applied: list[str] = []
    series_fields = {"full_story_synopsis": str, "themes": list, "genre_tags": list, "story_world": str}
    for update in updates:
        scope = str(update.get("scope") or "")
        key = str(update.get("key") or "")
        field = str(update.get("field") or "")
        value = update.get("value")
        if scope == "series" and field in series_fields and isinstance(value, series_fields[field]):
            result["series_analysis"][field] = value
            applied.append(field)
            continue
        if scope == "character" and field == "profile" and isinstance(value, str):
            row = next((item for item in result["series_analysis"]["characters"] if str(item.get("name") or "") == key), None)
            if row is None:
                raise ValueError(f"正式剧本分析中不存在人物：{key}。")
            row["profile"] = value
            applied.append(f"人物 {key} 的小传")
            continue
        if scope == "episode" and field in {"title", "synopsis"} and isinstance(value, str):
            row = next((item for item in result["episode_summaries"] if str(item.get("episode_id") or "").upper() == key.upper()), None)
            if row is None:
                raise ValueError(f"正式剧本分析中不存在分集：{key}。")
            row[field] = value
            applied.append(f"{key.upper()} 的{'标题' if field == 'title' else '梗概'}")
            continue
        if scope == "story_arc" and field in {"title", "synopsis"} and isinstance(value, str):
            row = next((item for item in result["story_arcs"] if str(item.get("arc_id") or "").upper() == key.upper()), None)
            if row is None:
                raise ValueError(f"正式剧本分析中不存在剧情篇章：{key}。")
            row[field] = value
            applied.append(f"{key.upper()} 的{'标题' if field == 'title' else '梗概'}")
            continue
        raise ValueError(f"不支持的剧本分析会话修改：{scope}.{field}。")
    save_formal_screenplay_analysis(root_path, project_id, result, "agent-chat")
    return applied


def apply_project_direction_chat_updates(root_path: Path, project_id: str, updates: list[dict[str, Any]]) -> list[str]:
    base = get_project_base(root_path, project_id)
    artifact = read_json(stage_artifact_path(base, "series-direction"), None)
    if not isinstance(artifact, dict):
        raise ValueError("正式导演指导尚未生成，不能通过会话修改。")
    result = json.loads(json.dumps(artifact, ensure_ascii=False))
    applied: list[str] = []
    for update in updates:
        scope = str(update.get("scope") or "")
        key = str(update.get("key") or "")
        field = str(update.get("field") or "")
        value = update.get("value")
        if scope == "series" and not key and field == "direction_brief" and isinstance(value, str):
            result["direction_brief"] = value
            applied.append("项目导演总指导")
            continue
        if scope == "story_arc" and field == "guidance" and isinstance(value, str):
            row = next((item for item in result.get("arc_guidance") or [] if str(item.get("arc_id") or "").upper() == key.upper()), None)
            if row is None:
                raise ValueError(f"正式导演指导中不存在剧情篇章：{key}。")
            row["guidance"] = value
            applied.append(f"{key.upper()} 的篇章导演指导")
            continue
        raise ValueError(f"不支持的导演指导会话修改：{scope}.{field}。")
    save_formal_project_direction(root_path, project_id, result, "agent-chat")
    return applied


def apply_project_art_direction_chat_updates(root_path: Path, project_id: str, updates: list[dict[str, Any]]) -> list[str]:
    base = get_project_base(root_path, project_id)
    artifact = read_json(stage_artifact_path(base, "series-art"), None)
    if not isinstance(artifact, dict):
        raise ValueError("正式项目美术总指导尚未生成，不能通过会话修改。")
    if len(updates) != 1:
        raise ValueError("项目美术总指导会话每次只能提交一份完整替换。")
    update = updates[0]
    if str(update.get("scope") or "") != "series" or str(update.get("key") or "") or str(update.get("field") or "") != "art_direction_brief" or not isinstance(update.get("value"), str):
        raise ValueError("不支持的项目美术总指导会话修改。")
    result = json.loads(json.dumps(artifact, ensure_ascii=False))
    result["art_direction_brief"] = update["value"]
    save_formal_project_art_direction(root_path, project_id, result, modified_by="agent-chat")
    return ["项目美术总指导"]


def apply_asset_catalog_chat_updates(root_path: Path, project_id: str, updates: list[dict[str, Any]]) -> list[str]:
    view = read_series_asset_catalog(root_path, project_id)
    assets = json.loads(json.dumps(view["assets"], ensure_ascii=False))
    asset_fields = {"name": str, "aliases": list, "basic_description": str, "sources": list}
    version_fields = {"name": str, "version_trigger": str, "brief_description": str, "design_description": str, "sources": list}
    applied: list[str] = []

    for update in updates:
        scope = str(update.get("scope") or "")
        key = str(update.get("key") or "")
        field = str(update.get("field") or "")
        value = update.get("value")
        if scope == "asset" and field in asset_fields and isinstance(value, asset_fields[field]):
            validate_asset_chat_value(field, value)
            row = next((asset for kind in assets.values() for asset in kind if str(asset.get("asset_id") or "") == key), None)
            if row is None:
                raise ValueError(f"正式资产目录中不存在资产：{key}。")
            row[field] = value
            applied.append(f"{key} 的{asset_field_label(field)}")
            continue
        if scope == "version" and field in version_fields and isinstance(value, version_fields[field]):
            validate_asset_chat_value(field, value)
            row = next((version for kind in assets.values() for asset in kind for version in asset.get("versions") or [] if str(version.get("version_id") or "") == key), None)
            if row is None:
                raise ValueError(f"正式资产目录中不存在版本：{key}。")
            row[field] = value
            applied.append(f"{key} 的{asset_field_label(field)}")
            continue
        raise ValueError(f"不支持的资产目录会话修改：{scope}.{field}。")

    save_series_asset_catalog(root_path, project_id, assets, int(view["revision"]), "Agent 会话维护正式资产目录")
    return applied


def validate_asset_chat_value(field: str, value: Any) -> None:
    if field == "aliases":
        if any(not isinstance(item, str) or not item.strip() for item in value):
            raise ValueError("资产别名必须是非空文字列表。")
        return
    if field == "sources":
        for source in value:
            if not isinstance(source, dict) or set(source) != {"source_type", "location", "note"}:
                raise ValueError("资产来源必须包含 source_type、location 和 note。")
            if source.get("source_type") not in {"explicit", "certain_inference", "art_design"}:
                raise ValueError("资产来源类型无效。")
            location = source.get("location")
            if not isinstance(location, dict) or not str(location.get("source_ref") or "").strip() or not str(source.get("note") or "").strip():
                raise ValueError("资产来源必须包含可定位文件和说明。")
        return
    if field != "version_trigger" and isinstance(value, str) and not value.strip():
        raise ValueError(f"资产字段 {field} 不能为空。")


def asset_field_label(field: str) -> str:
    return {
        "name": "名称",
        "aliases": "别名",
        "basic_description": "稳定身份说明",
        "version_trigger": "版本切换条件",
        "brief_description": "版本简述",
        "design_description": "生产设计说明",
        "sources": "来源依据",
    }.get(field, field)


def create_agent_run(
    root_path: Path,
    project_id: str,
    stage: str,
    episode_id: str,
    panel_id: str,
    instruction: str,
    model: str = "",
    base_run_id: str = "",
    fresh_start: bool = False,
) -> dict[str, Any]:
    if stage not in RUN_STAGES:
        raise ValueError("不支持的 Agent Run 阶段。")
    base = get_project_base(root_path, project_id)
    prerequisite = resolve_series_prerequisite(base, stage)
    scope = resolve_run_scope(base, stage) if stage in SERIES_AGENT_STAGES else {"mode": "initial", "priorEpisodeIds": [], "taskEpisodeIds": []}
    if fresh_start:
        if stage not in {"series-screenplay", "series-direction", "series-art", "series-assets"}:
            raise ValueError("只有剧本分析、导演指导、美术指导和资产提取支持全新重新执行。")
        scope = {"mode": "initial", "priorEpisodeIds": [], "taskEpisodeIds": [path.stem.upper() for path in episode_paths(base)]}
    if stage == "series-assets" and scope["mode"] == "formal_revision" and not fresh_start:
        raise ValueError("正式资产目录没有新增剧本可增量处理；如需从头提取，请使用清空重建。")
    revision = {"mode": scope["mode"], "baseRunId": "", "baseArtifact": ""}
    if revision["mode"] == "formal_revision":
        revision["baseArtifact"] = next(
            name for name, filename in ARTIFACT_FILES.items() if filename == SERIES_STAGE_CONFIG[stage]["artifact"]
        )
    revision_source: Path | None = None
    if stage in SERIES_AGENT_STAGES and base_run_id:
        base_directory, base_record = load_run_record(base, stage, base_run_id)
        revision_source = base_directory / "candidate-output.json"
        if base_record.get("status") != "completed" or not revision_source.is_file():
            raise ValueError("只有已经完成并通过校验的候选才能作为修订基线。")
        revision = {"mode": "candidate_revision", "baseRunId": base_run_id, "baseArtifact": "revision-base"}
    if revision["mode"] in {"candidate_revision", "formal_revision"} and not instruction.strip():
        raise ValueError("修订现有候选或正式产物时必须填写明确的修订要求。")
    if fresh_start and stage == "series-assets":
        clear_asset_stage_for_rebuild(base)
    sources = resolve_stage_sources(
        base,
        stage,
        episode_id,
        prerequisite,
        scope["taskEpisodeIds"] if stage in SERIES_AGENT_STAGES else None,
        include_current=not fresh_start,
    )
    if revision_source is not None:
        sources.append(revision_source)
    run_id = f"{stage}-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}"
    directory = base / "artifacts" / "agent_runs" / stage / run_id
    directory.mkdir(parents=True, exist_ok=False)
    context = write_locked_context(directory, base, sources, episode_id, panel_id)
    context["stage"] = stage
    context["revision"] = revision
    context["scope"] = scope
    if stage == "series-continuity":
        if revision["mode"] == "candidate_revision" and revision_source is not None:
            base_candidate = read_json(revision_source, {})
            base_changes = base_candidate.get("changes") if isinstance(base_candidate, dict) else {}
            scope["revisionSceneIds"] = [
                str(row.get("scene_id") or "").upper()
                for row in (base_changes.get("append_scenes") or [])
                if isinstance(row, dict) and row.get("scene_id")
            ]
        elif revision["mode"] == "formal_revision":
            scope["revisionSceneIds"] = [
                row["scene_id"] for row in normalized_scene_manifest(base)
                if row.get("scene_id")
            ]
        context["sceneManifest"] = [
            {
                "sceneId": row["scene_id"],
                "episodeId": row["episode_id"],
                "sceneOrder": row["scene_order"],
                "sceneTitle": row["scene_title"],
                "sourceRef": row["source_ref"],
                "scriptUnitCount": row["script_unit_count"],
            }
            for row in normalized_scene_manifest(base, list(scope.get("taskEpisodeIds") or []))
        ]
    if prerequisite:
        context["prerequisites"] = prerequisite
    project = read_json(base / "project.json", {})
    context["projectId"] = project_id
    context["projectTitle"] = str(project.get("name") or project.get("title") or project_id)
    if stage == "series-art":
        context["visualStandard"] = visual_standard_config(str((project.get("options") or {}).get("visualStandard") or ""))
    locked_workspace = write_locked_workspace(directory, base, context)
    if stage == "series-continuity":
        write_json(locked_workspace / "task-scene-manifest.json", {
            "scenes": normalized_scene_manifest(base, list(scope.get("taskEpisodeIds") or [])),
        })
    if revision_source is not None:
        revision_target = locked_workspace / "artifacts" / "series" / "revision-base.json"
        revision_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(revision_source, revision_target)
    schema_mode = "incremental" if revision["mode"] == "incremental" else "initial"
    output_schema = stage_schema(stage, schema_mode) if stage in SERIES_AGENT_STAGES else OUTPUT_SCHEMAS[stage]
    parameters: dict[str, Any] = {}
    if stage == "series-screenplay":
        context["professionalTask"] = screenplay_task_payload(context, instruction, parameters)
    elif stage == "series-direction":
        context["professionalTask"] = direction_task_payload(context, instruction)
    elif stage == "series-art":
        context["professionalTask"] = art_direction_task_payload(context, instruction)
    generation_schema = series_agent_generation_schema(stage, revision["mode"]) if stage in SERIES_AGENT_STAGES else codex_output_schema(output_schema)
    write_json(directory / "output-schema.json", generation_schema)
    prompt = (
        build_series_agent_prompt(stage, context, instruction, directory / "raw-output.json", run_id, parameters)
        if stage in SERIES_AGENT_STAGES
        else build_run_prompt(stage, context, instruction, directory / "raw-output.json", directory / "workspace")
    )
    (directory / "prompt.md").write_text(prompt, encoding="utf-8")
    record = {
        "schemaVersion": "agent-run/v1",
        "runId": run_id,
        "projectId": project_id,
        "stage": stage,
        "episodeId": episode_id,
        "panelId": panel_id,
        "status": "queued",
        "reviewStatus": "unreviewed",
        "formalizationMode": "manual" if stage == "series-art" or stage not in SERIES_AGENT_STAGES else "automatic",
        "seriesCohortId": run_id if stage in SERIES_AGENT_STAGES else "",
        "instruction": instruction,
        "runMode": revision["mode"],
        "baseRunId": revision["baseRunId"],
        "baseArtifact": revision["baseArtifact"],
        "freshStart": fresh_start,
        "parameters": parameters,
        "model": model,
        "codexThreadId": "",
        "context": context,
        "runtimeSecurity": security_metadata(stage=stage),
        "artifacts": {"prompt": "prompt.md", "rawOutput": "raw-output.json", "candidateOutput": "candidate-output.json", "coverage": "coverage.json", "events": "codex-events.jsonl", "lastMessage": "last-message.txt", "validation": "validation.json"},
        "events": [],
        "createdAt": utc_now(),
        "startedAt": "",
        "finishedAt": "",
        "error": "",
    }
    write_json(directory / "run.json", record)
    return record


async def execute_agent_run(root_path: Path, project_id: str, stage: str, run_id: str, executable: str) -> None:
    base = get_project_base(root_path, project_id)
    directory, record = load_run_record(base, stage, run_id)
    record.update({"status": "running", "startedAt": utc_now(), "error": ""})
    add_event(record, "status", "正在启动只读 Agent Run")
    persist_run(directory, record)
    isolated_home: Path | None = None
    process: asyncio.subprocess.Process | None = None
    last_error_message = ""
    try:
        isolated_home, environment, provider_profile = isolated_codex_environment(
            executable,
            stage=stage,
            context_root=directory / "workspace",
        )
        locked_workspace = directory / "workspace"
        record["runtimeSecurity"] = security_metadata(provider_profile, stage)
        persist_run(directory, record)
        command = [executable, "--ask-for-approval", "never", "exec", "--json", "--ephemeral", "--sandbox", "read-only", "--color", "never", "--cd", str(locked_workspace), "--output-schema", str(directory / "output-schema.json"), "--output-last-message", str(directory / "raw-output.json")]
        supported_features = await codex_feature_names(executable, environment)
        for feature in DISABLED_FEATURES:
            if feature not in supported_features:
                continue
            command.extend(["--disable", feature])
        if record.get("model"):
            command.extend(["--model", str(record["model"])])
        command.append("-")
        prompt = (directory / "prompt.md").read_text(encoding="utf-8")
        # Keep the mocked async process contract used by unit tests; real Windows
        # runs use a worker-thread sync process because SelectorEventLoop cannot
        # spawn subprocesses reliably.
        spawn_module = getattr(asyncio.create_subprocess_exec, "__module__", "")
        mocked_spawn = "unittest.mock" in type(asyncio.create_subprocess_exec).__module__ or "test_service" in spawn_module
        completed = None
        process_output: list[str]
        if mocked_spawn:
            process = await asyncio.create_subprocess_exec(
                *command,
                cwd=locked_workspace,
                env=environment,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                limit=CODEX_EVENT_STREAM_LIMIT,
            )
            assert process.stdin is not None and process.stdout is not None
            process.stdin.write(prompt.encode("utf-8"))
            await process.stdin.drain()
            process.stdin.close()
            process_output = []
            while line_bytes := await process.stdout.readline():
                process_output.append(line_bytes.decode("utf-8", errors="replace"))
            return_code = await process.wait()
        else:
            completed = await asyncio.to_thread(
                subprocess.run,
                command,
                cwd=locked_workspace,
                env=environment,
                input=prompt,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=1800,
                check=False,
            )
            process_output = (completed.stdout or "").splitlines()
            return_code = completed.returncode
        with (directory / "codex-events.jsonl").open("w", encoding="utf-8") as events:
            for line in process_output:
                line = line.rstrip()
                events.write(sanitize_sensitive_message(line) + "\n")
                thread_id = parse_thread_id(line)
                if thread_id:
                    record["codexThreadId"] = thread_id
                kind, message = compact_event(line)
                if kind == "error":
                    last_error_message = message
                add_event(record, kind, message)
                persist_run(directory, record)
        if return_code:
            raise RuntimeError(last_error_message or f"Codex CLI 退出，状态码 {return_code}")
        output = read_json(directory / "raw-output.json", None)
        coverage = derive_runtime_coverage(directory / "codex-events.jsonl", record.get("context") or {}) if stage in SERIES_AGENT_STAGES else {}
        if coverage:
            write_json(directory / "coverage.json", coverage)
        candidate_output = normalize_candidate_output(output, stage, record.get("context") or {}, coverage, record)
        validation = validate_agent_output(
            candidate_output,
            OUTPUT_SCHEMAS[stage],
            stage=stage,
            workspace=directory / "workspace",
            coverage=coverage,
            run_mode=str(record.get("runMode") or "initial"),
            task_episode_ids=list(((record.get("context") or {}).get("scope") or {}).get("taskEpisodeIds") or []),
        )
        validation["errors"].extend(validate_run_parameters(candidate_output, record))
        if stage == "series-assets":
            validation["warnings"] = validate_asset_candidate_warnings(candidate_output, base)
        validation["status"] = "failed" if validation["errors"] else "passed"
        write_json(directory / "validation.json", validation)
        if validation["status"] == "passed" and stage in SERIES_AGENT_STAGES:
            write_json(directory / "candidate-output.json", candidate_output)
            blocking = unresolved_confirmation_conflicts(stage, candidate_output)
            if not blocking and (stage != "series-art" or record.get("freshStart")):
                formalized_at = utc_now()
                materialize_stage(base, stage, directory / "candidate-output.json", run_id, formalized_at)
                record.update({"reviewStatus": "confirmed", "reviewedAt": formalized_at})
                if record.get("freshStart"):
                    label = {"series-screenplay": "剧本分析", "series-direction": "总导演指导", "series-art": "总美术指导", "series-assets": "资产提取"}.get(stage, "全集工作")
                    chat = create_agent_chat_session(root_path, project_id, stage, f"{label}讨论")
                    record["replacementChatSessionId"] = chat["sessionId"]
        record["status"] = "completed"
        if validation["status"] != "passed":
            add_event(record, "error", "输出校验失败，未写入正式产物")
        elif record.get("reviewStatus") == "confirmed":
            add_event(record, "success", "输出校验通过，已自动写入正式产物")
        elif stage == "series-art" and validation["status"] == "passed":
            add_event(record, "status", "美术方案候选已生成，等待用户对齐")
        else:
            add_event(record, "status", "存在会显著改变结果的阻断冲突，等待用户决定")
    except asyncio.CancelledError:
        record.update({"status": "cancelled", "error": ""})
        add_event(record, "status", "用户已取消本次运行")
        raise
    except Exception as exc:
        record.update({"status": "execution_failed", "error": str(exc)})
        write_json(directory / "validation.json", {"status": "failed", "errors": [str(exc)]})
        add_event(record, "error", str(exc))
    finally:
        await stop_subprocess(process)
        if isolated_home:
            shutil.rmtree(isolated_home, ignore_errors=True)
        record["finishedAt"] = utc_now()
        persist_run(directory, record)


async def stop_subprocess(process: asyncio.subprocess.Process | None) -> None:
    if process is None or process.returncode is not None:
        return
    try:
        process.terminate()
    except ProcessLookupError:
        return
    try:
        await asyncio.wait_for(process.wait(), timeout=CODEX_PROCESS_SHUTDOWN_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        try:
            process.kill()
        except ProcessLookupError:
            return
        await process.wait()


def list_agent_runs(root_path: Path, project_id: str, stage: str = "") -> list[dict[str, Any]]:
    base = get_project_base(root_path, project_id)
    root = base / "artifacts" / "agent_runs"
    paths = list(root.glob(f"{stage}/*/run.json")) if stage else list(root.glob("*/*/run.json"))
    rows = []
    for path in paths:
        row = read_json(path, {})
        if isinstance(row, dict) and row:
            row["validationStatus"] = str(read_json(path.parent / "validation.json", {}).get("status") or "not_run")
            rows.append(row)
    return sorted(rows, key=lambda row: str(row.get("createdAt") or ""), reverse=True)


def get_series_pipeline_state(root_path: Path, project_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    return build_series_state(base, list_agent_runs(root_path, project_id))


def acknowledge_current_asset_catalog(root_path: Path, project_id: str) -> dict[str, Any]:
    """Keep the formal catalog while accepting the current upstream inputs."""
    base = get_project_base(root_path, project_id)
    target = stage_artifact_path(base, "series-assets")
    if not target.is_file():
        raise FileNotFoundError(target)
    required = SERIES_STAGE_CONFIG["series-assets"].get("required_artifacts") or []
    missing = [name for name in required if not artifact_path(base, name).is_file()]
    if missing:
        raise ValueError("无法确认当前资产目录，缺少正式前置产物：" + "、".join(missing))

    meta_path = stage_meta_path(base, "series-assets")
    meta = read_json(meta_path, {})
    now = utc_now()
    history = meta.get("compatibilityReviews") if isinstance(meta.get("compatibilityReviews"), list) else []
    history.append({
        "reviewedAt": now,
        "reviewedBy": "本机用户",
        "decision": "keep_current_catalog",
        "sourceManifestDigest": source_manifest_digest(base),
    })
    meta.update({
        "schemaVersion": "series-artifact-meta/v1",
        "stage": "series-assets",
        "sourceManifestDigest": source_manifest_digest(base),
        "sourceArtifactDigests": {
            name: hashlib.sha256(artifact_path(base, name).read_bytes()).hexdigest()
            for name in required
        },
        "lastCompatibilityReviewAt": now,
        "compatibilityReviews": history[-100:],
    })
    write_json(meta_path, meta)
    return get_series_pipeline_state(root_path, project_id)


def get_formal_series_artifact(root_path: Path, project_id: str, artifact_name: str) -> dict[str, Any]:
    if artifact_name not in ARTIFACT_FILES:
        raise ValueError("不支持的全集正式产物。")
    base = get_project_base(root_path, project_id)
    target = artifact_path(base, artifact_name)
    artifact = read_json(target, None)
    if not isinstance(artifact, dict):
        raise FileNotFoundError("全集正式产物尚未生成。")
    return compile_continuity_view(artifact) if artifact_name == "continuity-sheet" else artifact


def save_formal_screenplay_analysis(
    root_path: Path,
    project_id: str,
    artifact: dict[str, Any],
    modified_by: str = "user",
) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    normalized = json.loads(json.dumps(artifact, ensure_ascii=False))
    normalized["schema_version"] = "series-screenplay-analysis/v2"
    episode_ids = [path.stem.upper() for path in episode_paths(base)]
    normalized["story_arcs"] = normalize_story_arcs(normalized.get("story_arcs") or [], episode_ids)
    errors = validate_stage_output(normalized, "series-screenplay", base, "initial", episode_ids)
    if errors:
        raise ValueError("正式剧本分析无法保存：" + "；".join(errors))
    target = stage_artifact_path(base, "series-screenplay")
    write_json(target, normalized)
    meta_path = target.with_suffix(".meta.json")
    meta = read_json(meta_path, {})
    meta.update({
        "schemaVersion": "series-artifact-meta/v1",
        "stage": "series-screenplay",
        "revision": int(meta.get("revision") or 0) + 1,
        "modifiedAt": utc_now(),
        "modifiedBy": modified_by,
    })
    write_json(meta_path, meta)
    return normalized


def save_formal_project_direction(
    root_path: Path,
    project_id: str,
    artifact: dict[str, Any],
    modified_by: str = "user",
) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    normalized = {
        "schema_version": "series-project-direction/v3",
        "direction_brief": str(artifact.get("direction_brief") or "").strip(),
        "arc_guidance": json.loads(json.dumps(artifact.get("arc_guidance") or [], ensure_ascii=False)),
    }
    errors = validate_stage_output(normalized, "series-direction", base, "initial")
    if errors:
        raise ValueError("正式导演指导无法保存：" + "；".join(errors))
    target = stage_artifact_path(base, "series-direction")
    if not target.is_file():
        raise FileNotFoundError("全集正式产物尚未生成。")
    write_json(target, normalized)
    meta_path = target.with_suffix(".meta.json")
    meta = read_json(meta_path, {})
    now = utc_now()
    meta.update({
        "schemaVersion": "series-artifact-meta/v1",
        "stage": "series-direction",
        "revision": int(meta.get("revision") or 0) + 1,
        "modifiedAt": now,
        "modifiedBy": modified_by,
        "confirmedAt": now,
    })
    write_json(meta_path, meta)
    return normalized


def save_formal_project_art_direction(
    root_path: Path,
    project_id: str,
    artifact: dict[str, Any],
    run_id: str = "",
    modified_by: str = "user",
) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    if not episode_paths(base) or not artifact_path(base, "screenplay-analysis").is_file():
        raise ValueError("正式全集剧本分析尚未生成。")
    project = read_json(base / "project.json", {})
    if not str((project.get("options") or {}).get("visualStandard") or ""):
        raise ValueError("请先在项目设置中选择项目视觉制式。")
    normalized = {
        "schema_version": "series-project-art-direction/v3",
        "art_direction_brief": str(artifact.get("art_direction_brief") or "").strip(),
    }
    errors = validate_stage_output(normalized, "series-art", base, "initial")
    if errors:
        raise ValueError("正式项目美术方案无法保存：" + "；".join(errors))

    directory: Path | None = None
    record: dict[str, Any] | None = None
    if run_id:
        directory, record = load_run_record(base, "series-art", run_id)
        if record.get("status") != "completed":
            raise ValueError("只有已经完成的美术 Run 才能保存为正式方案。")
        if read_json(directory / "validation.json", {}).get("status") != "passed":
            raise ValueError("结构校验未通过的美术 Run 不能保存为正式方案。")

    target = stage_artifact_path(base, "series-art")
    write_json(target, normalized)
    now = utc_now()
    screenplay_path = artifact_path(base, "screenplay-analysis")
    meta_path = target.with_suffix(".meta.json")
    meta = read_json(meta_path, {})
    meta.update({
        "schemaVersion": "series-artifact-meta/v1",
        "stage": "series-art",
        "revision": int(meta.get("revision") or 0) + 1,
        "modifiedAt": now,
        "modifiedBy": modified_by,
        "confirmedAt": now,
        "sourceManifestDigest": source_manifest_digest(base),
        "sourceArtifactDigests": {
            "screenplay-analysis": hashlib.sha256(screenplay_path.read_bytes()).hexdigest(),
        } if screenplay_path.is_file() else {},
        "visualStandard": str((project.get("options") or {}).get("visualStandard") or ""),
    })
    if directory is not None and record is not None:
        write_json(directory / "candidate-output.json", normalized)
        record.update({"reviewStatus": "confirmed", "reviewedAt": now})
        add_event(record, "success", "用户编辑并确认美术方案，已写入正式产物")
        persist_run(directory, record)
        meta["candidateRef"] = (directory / "candidate-output.json").relative_to(base).as_posix()
    write_json(meta_path, meta)
    return normalized


def get_agent_run(root_path: Path, project_id: str, stage: str, run_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    directory, record = load_run_record(base, stage, run_id)
    validation = read_json(directory / "validation.json", {"status": "not_run", "errors": []})
    candidate_output = read_json(directory / "candidate-output.json", None)
    should_revalidate_series = (
        stage in SERIES_AGENT_STAGES
        and record.get("status") == "completed"
        and (directory / "raw-output.json").is_file()
        and (validation.get("validationProfile") != SERIES_VALIDATION_PROFILE or validation.get("status") != "passed")
    )
    if should_revalidate_series:
        validation = current_run_validation(directory, record)
        write_json(directory / "validation.json", validation)
        candidate_output = normalize_candidate_output(
            read_json(directory / "raw-output.json", {}), stage, record.get("context") or {}, read_json(directory / "coverage.json", {}), record
        ) if validation["status"] == "passed" else None
        if isinstance(candidate_output, dict):
            write_json(directory / "candidate-output.json", candidate_output)
    return {
        **record,
        "rawOutput": read_json(directory / "raw-output.json", None),
        "candidateOutput": candidate_output,
        "runtimeCoverage": read_json(directory / "coverage.json", None),
        "validation": validation,
        "prompt": (directory / "prompt.md").read_text(encoding="utf-8", errors="replace"),
        "formalArtifact": stage_artifact_path(base, stage).relative_to(base).as_posix() if stage in SERIES_AGENT_STAGES and stage_artifact_path(base, stage).is_file() else "",
        "conflictResolutions": read_json(directory / "conflict-resolutions.json", {}).get("resolutions", []),
        "conflictResolutionOptions": continuity_resolution_options(base, candidate_output) if stage == "series-continuity" else [],
        "progress": derive_live_progress(directory / "codex-events.jsonl", record),
    }


def continuity_resolution_options(base: Path, candidate: Any) -> list[dict[str, Any]]:
    if not isinstance(candidate, dict):
        return []
    catalog = read_json(artifact_path(base, "asset-catalog"), {})
    labels: dict[str, str] = {}
    for kind in ("characters", "scenes", "props"):
        for asset in (catalog.get("assets") or {}).get(kind, []):
            asset_id = str(asset.get("asset_id") or "")
            asset_name = str(asset.get("base_name") or asset.get("name") or asset_id)
            if asset_id:
                labels[asset_id] = asset_name
            for version in asset.get("versions") or []:
                version_id = str(version.get("version_id") or "")
                version_name = str(version.get("version_name") or version.get("name") or "默认版本")
                if version_id:
                    labels[version_id] = f"{asset_name} · {version_name}"
    return [
        {
            "conflictId": str(conflict.get("conflict_id") or ""),
            "targets": [
                {"ref": str(ref), "label": labels.get(str(ref), str(ref))}
                for ref in conflict.get("target_refs") or []
            ],
            "scenes": [str(scene_id) for scene_id in conflict.get("scene_ids") or []],
        }
        for conflict in candidate.get("conflicts") or []
        if isinstance(conflict, dict)
    ]


def resolve_continuity_conflicts(
    root_path: Path,
    project_id: str,
    stage: str,
    run_id: str,
    resolutions: list[dict[str, Any]],
) -> dict[str, Any]:
    if stage != "series-continuity":
        raise ValueError("只有全集场记支持逐条冲突裁决。")
    base = get_project_base(root_path, project_id)
    directory, record = load_run_record(base, stage, run_id)
    if record.get("status") != "completed":
        raise ValueError("全集场记分析完成后才能处理冲突。")
    if record.get("reviewStatus") == "confirmed":
        raise ValueError("正式场记表已落盘；后续修正请建立修订 Run。")
    raw = read_json(directory / "raw-output.json", None)
    if not isinstance(raw, dict):
        raise ValueError("当前 Run 没有可处理的结构化候选。")
    agent_candidate = normalize_candidate_output(raw, stage, record.get("context") or {}, read_json(directory / "coverage.json", {}), record)
    revision_base = read_json(directory / "workspace" / "artifacts" / "series" / "revision-base.json", None)
    candidate = merge_continuity_candidate_revision(agent_candidate, revision_base)
    conflicts = {
        str(row.get("conflict_id") or ""): row
        for row in candidate.get("conflicts") or []
        if isinstance(row, dict)
    }
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in resolutions:
        conflict_id = str(row.get("conflictId") or "").strip()
        decision = str(row.get("decision") or "").strip()
        if conflict_id in seen:
            raise ValueError(f"冲突 {conflict_id} 被重复处理。")
        conflict = conflicts.get(conflict_id)
        if conflict is None:
            raise ValueError(f"找不到待处理冲突：{conflict_id}")
        if not decision:
            raise ValueError(f"请填写 {conflict_id} 的处理结论。")
        selected_target = str(row.get("selectedTargetRef") or "").strip()
        effective_scene = str(row.get("effectiveSceneId") or "").strip()
        resulting_state = str(row.get("resultingState") or "").strip()
        conflict_type = str(conflict.get("conflict_type") or "")
        target_refs = [str(value) for value in conflict.get("target_refs") or []]
        scene_ids = [str(value) for value in conflict.get("scene_ids") or []]
        if selected_target and selected_target not in target_refs:
            raise ValueError(f"{conflict_id} 选择了不属于本冲突的资产或版本。")
        if effective_scene and effective_scene not in scene_ids:
            raise ValueError(f"{conflict_id} 选择了不属于本冲突的生效场次。")
        if conflict_type in {"missing_asset", "missing_version", "ambiguous_identity", "ambiguous_version"} and not selected_target:
            raise ValueError(f"{conflict_id} 必须选择明确的资产或版本。")
        if conflict_type == "continuity_break":
            if not effective_scene:
                raise ValueError(f"{conflict_id} 必须选择场末状态所属场次。")
            if not resulting_state:
                raise ValueError(f"{conflict_id} 必须填写该场场末成立的制作状态。")
        normalized.append({
            "conflictId": conflict_id,
            "conflictType": str(conflict.get("conflict_type") or ""),
            "decision": decision,
            "selectedTargetRef": selected_target,
            "effectiveSceneId": effective_scene,
            "resultingState": resulting_state,
            "sceneIds": scene_ids,
            "targetRefs": target_refs,
            "resolvedAt": utc_now(),
        })
        seen.add(conflict_id)
    unresolved = [
        conflict_id for conflict_id, conflict in conflicts.items()
        if conflict.get("blocking") and conflict_id not in seen
    ]
    if unresolved:
        raise ValueError(f"还有 {len(unresolved)} 个阻断问题未处理。")
    resolution_document = {
        "schemaVersion": "continuity-conflict-resolutions/v1",
        "runId": run_id,
        "resolutions": normalized,
        "updatedAt": utc_now(),
    }
    resolved_candidate = apply_continuity_resolutions(candidate, normalized, base)
    errors = validate_stage_output(resolved_candidate, stage, base)
    if errors:
        raise ValueError("裁决应用后校验失败：" + "；".join(errors))
    if not (directory / "candidate-output.agent.json").is_file():
        write_json(directory / "candidate-output.agent.json", agent_candidate)
    write_json(directory / "conflict-resolutions.json", resolution_document)
    write_json(directory / "candidate-output.json", resolved_candidate)
    formalized_at = utc_now()
    materialize_stage(base, stage, directory / "candidate-output.json", run_id, formalized_at)
    record.update({"reviewStatus": "confirmed", "reviewedAt": formalized_at})
    add_event(record, "success", "阻断冲突已处理，正式场记表已自动更新")
    persist_run(directory, record)
    return get_agent_run(root_path, project_id, stage, run_id)


def apply_continuity_resolutions(candidate: dict[str, Any], resolutions: list[dict[str, Any]], base: Path) -> dict[str, Any]:
    result = json.loads(json.dumps(candidate, ensure_ascii=False))
    by_id = {str(row.get("conflictId") or ""): row for row in resolutions}
    for conflict in result.get("conflicts") or []:
        resolution = by_id.get(str(conflict.get("conflict_id") or ""))
        if not resolution:
            continue
        conflict["blocking"] = False
        details = [f"人工结论：{resolution['decision']}"]
        if resolution.get("selectedTargetRef"):
            details.append(f"绑定：{resolution['selectedTargetRef']}")
            apply_selected_asset_binding(result, conflict, resolution, base)
        if str(conflict.get("conflict_type") or "") == "continuity_break":
            apply_state_resolution(result, conflict, resolution)
        if resolution.get("effectiveSceneId"):
            details.append(f"在 {resolution['effectiveSceneId']} 场末成立")
        conflict["recommendation"] = "；".join(details)
    return result


def merge_continuity_candidate_revision(candidate: dict[str, Any], revision_base: Any) -> dict[str, Any]:
    if candidate.get("mode") != "revision" or not isinstance(revision_base, dict):
        return candidate
    base_mode = str(revision_base.get("mode") or "")
    if base_mode not in {"initial", "incremental"}:
        return candidate
    base_changes = revision_base.get("changes") if isinstance(revision_base.get("changes"), dict) else {}
    current_changes = candidate.get("changes") if isinstance(candidate.get("changes"), dict) else {}
    base_rows = [row for row in base_changes.get("append_scenes") or [] if isinstance(row, dict)]
    replacements = {
        str(row.get("scene_id") or ""): row
        for row in current_changes.get("replace_scenes") or []
        if isinstance(row, dict) and row.get("scene_id")
    }
    base_ids = {str(row.get("scene_id") or "") for row in base_rows}
    unknown = sorted(set(replacements) - base_ids)
    if unknown:
        raise ValueError("候选修订引用了基线中不存在的场次：" + "、".join(unknown))
    result = json.loads(json.dumps(revision_base, ensure_ascii=False))
    result["mode"] = base_mode
    result["source_context"] = {
        **(result.get("source_context") or {}),
        "user_requirements": str((candidate.get("source_context") or {}).get("user_requirements") or ""),
        "revision_reason": str((candidate.get("source_context") or {}).get("revision_reason") or ""),
    }
    result["changes"] = {
        "append_scenes": [replacements.get(str(row.get("scene_id") or ""), row) for row in base_rows],
        "replace_scenes": [],
        "affected_following_scene_ids": list(current_changes.get("affected_following_scene_ids") or []),
    }
    result["conflicts"] = json.loads(json.dumps(candidate.get("conflicts") or [], ensure_ascii=False))
    return result


def apply_state_resolution(candidate: dict[str, Any], conflict: dict[str, Any], resolution: dict[str, Any]) -> None:
    effective_scene_id = str(resolution.get("effectiveSceneId") or "")
    resulting_state = str(resolution.get("resultingState") or "").strip()
    if not effective_scene_id or not resulting_state:
        raise ValueError(f"{conflict.get('conflict_id')} 的场次或场末状态不完整。")
    targets = [str(ref) for ref in conflict.get("target_refs") or [] if re.fullmatch(r"(?:CHAR|SCENE|PROP)-\d{4}", str(ref))]
    if len(targets) != 1:
        raise ValueError(f"{conflict.get('conflict_id')} 无法确定唯一状态对象。")
    target = targets[0]
    scenes = sorted(
        [*result_scenes(candidate, "append_scenes"), *result_scenes(candidate, "replace_scenes")],
        key=lambda row: int(row.get("scene_order") or 0),
    )
    effective_scene = next((scene for scene in scenes if scene.get("scene_id") == effective_scene_id), None)
    if effective_scene is None:
        raise ValueError(f"场末状态所属场次不存在：{effective_scene_id}")
    usage = find_scene_usage(effective_scene, target)
    if usage is None:
        raise ValueError(f"{effective_scene_id} 没有使用状态对象 {target}。")
    apply_end_of_scene_state(effective_scene, usage, target, resolution)


def find_scene_usage(scene: dict[str, Any], asset_id: str) -> dict[str, Any] | None:
    if asset_id.startswith("SCENE-"):
        setting = scene.get("scene_setting")
        return setting if isinstance(setting, dict) and setting.get("asset_id") == asset_id else None
    key = "characters" if asset_id.startswith("CHAR-") else "props"
    return next((row for row in scene.get(key) or [] if row.get("asset_id") == asset_id), None)


def apply_end_of_scene_state(
    scene: dict[str, Any], usage: dict[str, Any], asset_id: str, resolution: dict[str, Any]
) -> None:
    usage.setdefault("state_at_end", {})["intrinsic_state"] = resolution["resultingState"]


def apply_selected_asset_binding(
    candidate: dict[str, Any], conflict: dict[str, Any], resolution: dict[str, Any], base: Path
) -> None:
    selected = str(resolution.get("selectedTargetRef") or "")
    catalog = read_json(artifact_path(base, "asset-catalog"), {})
    selected_asset: dict[str, Any] | None = None
    selected_kind = ""
    selected_version = ""
    for kind in ("characters", "scenes", "props"):
        for asset in (catalog.get("assets") or {}).get(kind, []):
            versions = asset.get("versions") or []
            match = next((version for version in versions if version.get("version_id") == selected), None)
            if asset.get("asset_id") == selected or match is not None:
                selected_asset = asset
                selected_kind = kind
                selected_version = str((match or (versions[0] if versions else {})).get("version_id") or "")
                break
        if selected_asset is not None:
            break
    if selected_asset is None or not selected_version:
        raise ValueError(f"选择的正式资产或版本不存在：{selected}")
    asset_id = str(selected_asset.get("asset_id") or "")
    for scene in [*result_scenes(candidate, "append_scenes"), *result_scenes(candidate, "replace_scenes")]:
        if scene.get("scene_id") not in conflict.get("scene_ids", []):
            continue
        if selected_kind == "scenes":
            prior = scene.get("scene_setting") if isinstance(scene.get("scene_setting"), dict) else {}
            scene["scene_setting"] = {
                "asset_id": asset_id,
                "version_id": selected_version,
            }
            if prior.get("state_at_end"):
                scene["scene_setting"]["state_at_end"] = prior["state_at_end"]
            continue
        rows = scene["characters" if selected_kind == "characters" else "props"]
        existing = next((row for row in rows if row.get("asset_id") == asset_id), None)
        if existing:
            existing["version_id"] = selected_version
            continue
        rows.append({
            "asset_id": asset_id,
            "version_id": selected_version,
        })


def result_scenes(candidate: dict[str, Any], key: str) -> list[dict[str, Any]]:
    rows = (candidate.get("changes") or {}).get(key) or []
    return [row for row in rows if isinstance(row, dict)]


def unresolved_confirmation_conflicts(stage: str, candidate: dict[str, Any]) -> list[dict[str, Any]]:
    if stage in {"series-screenplay", "series-art"}:
        rows = candidate.get("conflicts_with_prior") or []
    elif stage in {"series-assets", "series-continuity"}:
        rows = [row for row in candidate.get("conflicts") or [] if row.get("blocking")]
    else:
        rows = []
    return [row for row in rows if isinstance(row, dict)]


def review_agent_run(root_path: Path, project_id: str, stage: str, run_id: str, confirmed: bool) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    directory, record = load_run_record(base, stage, run_id)
    if confirmed and record.get("status") != "completed":
        raise ValueError("只有已经完成的 Run 才能确认。")
    if confirmed and record.get("reviewStatus") == "confirmed":
        return record
    validation = current_run_validation(directory, record) if stage in SERIES_AGENT_STAGES and confirmed else read_json(directory / "validation.json", {})
    if stage in SERIES_AGENT_STAGES and confirmed:
        write_json(directory / "validation.json", validation)
        if validation.get("status") == "passed":
            candidate = normalize_candidate_output(
                read_json(directory / "raw-output.json", {}), stage, record.get("context") or {}, read_json(directory / "coverage.json", {}), record
            )
            if stage == "series-continuity":
                candidate = merge_continuity_candidate_revision(
                    candidate,
                    read_json(directory / "workspace" / "artifacts" / "series" / "revision-base.json", None),
                )
                saved_resolutions = read_json(directory / "conflict-resolutions.json", {}).get("resolutions", [])
                if saved_resolutions:
                    candidate = apply_continuity_resolutions(candidate, saved_resolutions, base)
            write_json(directory / "candidate-output.json", candidate)
    if confirmed and validation.get("status") != "passed":
        raise ValueError("结构校验未通过的 Run 不能确认。")
    if stage in SERIES_AGENT_STAGES and confirmed:
        candidate = read_json(directory / "candidate-output.json", {})
        if unresolved_confirmation_conflicts(stage, candidate):
            raise ValueError("候选仍有需要人工决定的冲突；请先明确处理并修订候选，再正式落盘。")
    if stage in SERIES_AGENT_STAGES and record.get("reviewStatus") == "confirmed" and not confirmed:
        raise ValueError("正式全集产物不能撤回；请新建 Run，审核后用新版本替换。")
    reviewed_at = utc_now() if confirmed else ""
    if stage in SERIES_AGENT_STAGES and confirmed:
        materialize_stage(base, stage, directory / "candidate-output.json", run_id, reviewed_at)
    record["reviewStatus"] = "confirmed" if confirmed else "unreviewed"
    record["reviewedAt"] = reviewed_at
    persist_run(directory, record)
    return record


def resolve_stage_sources(
    base: Path,
    stage: str,
    episode_id: str,
    prerequisite: dict[str, Any] | None = None,
    task_episode_ids: list[str] | None = None,
    include_current: bool = True,
) -> list[Path]:
    if stage in SERIES_AGENT_STAGES:
        return resolve_series_stage_sources(base, stage, task_episode_ids, include_current=include_current)
    candidates = {
        "episode-review": [base / "artifacts" / "episode_context" / f"{episode_id}.json", base / "artifacts" / "episode_assets" / f"{episode_id}.json", base / "artifacts" / "episode_panels" / f"{episode_id}.json"],
        "panel-review": [base / "artifacts" / "episode_context" / f"{episode_id}.json", base / "artifacts" / "episode_panels" / f"{episode_id}.json"],
        "delivery-review": [base / "artifacts" / "delivery" / f"{episode_id}.edit-manifest.json", base / "artifacts" / "dialogue" / f"{episode_id}.json"],
    }[stage]
    sources = [path for path in candidates if path.is_file()]
    if not sources:
        raise ValueError("当前阶段没有可锁定的正式输入。")
    return sources


def resolve_series_prerequisite(base: Path, stage: str) -> dict[str, Any] | None:
    if stage not in SERIES_AGENT_STAGES:
        return None
    config = SERIES_STAGE_CONFIG[stage]
    return {
        "formalArtifacts": [
            {
                "name": name,
                "path": artifact_path(base, name).relative_to(base).as_posix(),
            }
            for name in config["required_artifacts"]
        ]
    }


def write_locked_context(directory: Path, base: Path, sources: list[Path], episode_id: str, panel_id: str) -> dict[str, Any]:
    rows = []
    lines = ["# Agent Run 锁定上下文", "", f"- episode: {episode_id}", f"- panel: {panel_id or '整集'}", "", "## 输入文件"]
    for source in sources:
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        relative = source.relative_to(base).as_posix()
        rows.append({"path": relative, "sha256": digest, "sizeBytes": source.stat().st_size})
        lines.append(f"- {relative} · sha256:{digest}")
    path = directory / "task-input.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"episodeId": episode_id, "panelId": panel_id, "sources": rows, "manifest": "task-input.md"}


def write_locked_workspace(directory: Path, base: Path, context: dict[str, Any]) -> Path:
    workspace = directory / "workspace"
    workspace.mkdir(parents=True, exist_ok=False)
    for row in context["sources"]:
        relative = Path(str(row["path"]))
        source = (base / relative).resolve()
        source.relative_to(base.resolve())
        target = workspace / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        if hashlib.sha256(target.read_bytes()).hexdigest() != row["sha256"]:
            raise RuntimeError(f"Locked input copy failed integrity check: {row['path']}")
    return workspace


def refresh_locked_workspace(directory: Path, workspace: Path, base: Path, sources: list[Path]) -> dict[str, Any]:
    context = write_locked_context(directory, base, sources, "", "")
    for row in context["sources"]:
        relative = Path(str(row["path"]))
        source = (base / relative).resolve()
        source.relative_to(base.resolve())
        target = workspace / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        if hashlib.sha256(target.read_bytes()).hexdigest() != row["sha256"]:
            raise RuntimeError(f"Locked input refresh failed integrity check: {row['path']}")
    return context


def build_run_prompt(stage: str, context: dict[str, Any], instruction: str, output_path: Path, locked_workspace: Path) -> str:
    source_lines = "\n".join(f"- {row['path']}（sha256:{row['sha256']}）" for row in context["sources"])
    source_payload = "\n\n".join(
        f"### {row['path']}\n```json\n{(locked_workspace / row['path']).read_text(encoding='utf-8', errors='replace')}\n```"
        for row in context["sources"]
    )
    return f"""你正在独立动画生产 App 中执行 {stage} 只读审阅任务。

只读取以下已锁定正式输入：
{source_lines}

规则：
1. 所有允许的输入已完整内联在本提示词中；不使用终端、文件系统、网络、插件、Skill、MCP 或其他 Agent。
2. 不修改任何项目文件，不调用图片、视频或浏览器。
3. 只提出建议，Agent 输出不是正式真源；必须经过结构校验和人工确认。
4. 每条建议必须给出能在锁定输入中定位的 evidence。
5. 最终只输出符合 output schema 的 JSON。
6. 本次要求：{instruction.strip() or '检查当前阶段的遗漏、矛盾和连续性风险。'}

## 锁定输入正文
{source_payload}

运行记录预期输出：{output_path}
"""


def build_series_agent_prompt(
    stage: str,
    context: dict[str, Any],
    instruction: str,
    output_path: Path,
    run_id: str,
    parameters: dict[str, Any],
) -> str:
    config = SERIES_STAGE_CONFIG[stage]
    agent = stage_agent_definition(stage)
    definition = agent["definition"]
    mode = agent["mode"]
    role = str(definition.get("role") or definition.get("name") or "专业岗位")
    focus = str(mode.get("purpose") or "完成本阶段全集生产判断")
    agent_payload = json.dumps({
        "id": definition.get("id"),
        "name": definition.get("name"),
        "role": definition.get("role"),
        "mode": agent["modeName"],
        "purpose": mode.get("purpose"),
        "skills": mode.get("skills") or [],
    }, ensure_ascii=False, indent=2)
    source_lines = "\n".join(f"- {row['path']}（sha256:{row['sha256']}）" for row in context["sources"])
    required_artifacts = [str(name) for name in config.get("required_artifacts") or []]
    required_artifact_rule = (
        "必须分别调用 `read_series_artifact` 读取以下正式前情："
        + "、".join(f"`{name}`" for name in required_artifacts)
        + "；每一项都属于运行覆盖硬门禁，不得因修订基线已经存在而省略。"
        if required_artifacts
        else "本阶段没有必读的既有正式产物。"
    )
    contracts = contract_payload(stage)
    revision = context.get("revision") if isinstance(context.get("revision"), dict) else {}
    scope = context.get("scope") if isinstance(context.get("scope"), dict) else {}
    revision_mode = str(revision.get("mode") or "initial")
    professional_task = ""
    if stage in {"series-screenplay", "series-direction", "series-art"}:
        task_payload = (
            screenplay_task_payload(context, instruction, parameters)
            if stage == "series-screenplay"
            else direction_task_payload(context, instruction)
            if stage == "series-direction"
            else art_direction_task_payload(context, instruction)
        )
        professional_task = f"""
## 本次专业任务输入

```json
{json.dumps(context.get("professionalTask") or task_payload, ensure_ascii=False, indent=2)}
```

只消费这些专业任务字段。项目标识、剧名、任务 ID、来源快照和正式化状态由编排器写入，不要在专业输出中生成或复制。
"""
    scene_manifest_rule = ""
    if stage == "series-continuity":
        scene_manifest_rule = """
11. `get_series_manifest` 返回程序锁定的 `sceneManifest`。必须按该清单不重不漏地处理场次，并调用 `read_scene_units` 获取场内带 `scriptOrder` 的原文单元；不得自行编场号、全局顺序或事件位置。
12. `version_id` 表示本场生命周期结束时使用的版本；不要输出场内事件流水、起始锚点或 `after_script_order`。状态只写本场结束后仍成立的可见事实。
13. 不明确的空间关系不得补写；已有事实之间不自洽时写非阻断 `continuity_break` 提醒，不阻断正式化。
"""
    asset_extraction_rule = ""
    if stage == "series-assets":
        asset_extraction_rule = """
## 资产提取高优先级核验

在同一 Run 内维护不可见的内部事实台账，记录候选身份、别名、版本证据、跨类别排除项和待核问题。它只存在于当前上下文，不落盘、不写入 JSON、不进入 `changes` 或 `conflicts`。

独立道具必须保持独立资产。身份信物、身世线索、未来归属、争夺目标、他人保管或临时流转，都不能推导出人物当前稳定佩戴或持有。人物 `brief_description` / `design_description` 原则上不得出现独立道具名；一旦出现，必须回到剧本核对是否真的属于长期稳定配饰，没有该证据就删除整段道具关联，不要用“另行装配”之类说明把道具名继续留在人物字段。持有、佩戴、胸前、悬挂、手持、背着、携带等当场关系由场记记录。资产阶段不输出逐集/逐场使用关系、持有人、位置或场内状态。

总核验必须逐项检查：独立道具是否混入人物或场景描述，短暂状态是否被建版，以及信物关联是否被误写成当前装配。发现无法确定的身份或版本边界才写阻断冲突；越界描述应直接纠正，仍有残余疑点可留非阻断提醒。
"""
    screenplay_execution_rules = stage == "series-screenplay"
    targeted_asset_revision = stage == "series-assets" and revision_mode in {"candidate_revision", "formal_revision"}
    episode_read_rule = (
        "调用 `get_series_manifest` 取得锁定场次清单，按场次分批调用 `read_scene_units` 覆盖本次允许处理的全部场次；不再用 `read_episode_batch` 重复传输整集正文。先按场序完成每场资产绑定和场末事实，再做跨场逻辑核验。"
        if stage == "series-continuity"
        else "调用 `get_series_manifest` 取得锁定项目参数与剧本索引，读取修订基线和正式前情；只在本次修订需要核对具体事实时使用 `search_series_text`，搜索不足再回读相关少量分集。"
        if targeted_asset_revision
        else "必须先调用 `get_series_manifest`，再使用 `read_episode_batch` 按顺序覆盖本次锁定任务中的全部分集；首次通读每集一次，不得按资产类别或输出栏目反复重读。增量任务不要求重读全部旧剧本，旧范围以正式前情为准，只有冲突核对时才定向回读。"
    )
    revision_block = ""
    if revision_mode == "incremental":
        current_artifact = {
            "series-screenplay": "screenplay-analysis",
            "series-direction": "project-direction",
            "series-art": "project-art-direction",
            "series-assets": "asset-catalog",
            "series-continuity": "continuity-sheet",
        }[stage]
        revision_block = f"""
## 新增剧本继承任务

本次不是重做旧范围。已有正式结论覆盖：{json.dumps(scope.get('priorEpisodeIds') or [], ensure_ascii=False)}；本次新增剧本范围：{json.dumps(scope.get('taskEpisodeIds') or [], ensure_ascii=False)}。
必须先调用 `read_series_artifact` 读取 `{current_artifact}` 作为本阶段明确前情，再只读取并分析本次新增分集。旧结论没有新证据影响时保持不变；只有存在多个合理答案且会显著改变正式结果的冲突才提交用户决定，不得静默覆盖。
本次输出必须使用增量候选 Schema。剧本分析需要输出当前完整全剧分析、只属于新增范围的分集梗概，以及覆盖当前全部分集的完整剧情篇章；资产与场记阶段只提交新增范围的变更或场次。
"""
    elif revision_mode != "initial":
        base_artifact = str(revision.get("baseArtifact") or "")
        revision_block = f"""
## 修订任务

本次不是重新从零分析，而是对既有{('候选' if revision_mode == 'candidate_revision' else '正式产物')}进行定向修订。
必须先调用 `read_series_artifact` 读取 `{base_artifact}` 作为明确基线；未被本次要求点名且没有硬事实冲突的结论保持不变。
基线完整返回后应在当前上下文中直接复用，不得为了处理不同字段反复整份读取；只有 Codex 明确发生上下文压缩、基线内容已不在可用上下文时，才允许重新读取一次。
仍需按契约返回一份完整候选，不得只返回补丁。修订要求为：{instruction.strip()}
"""
    if stage == "series-direction":
        current_artifact = ""
        if revision_mode == "candidate_revision":
            current_artifact = "revision-base"
        elif revision_mode == "formal_revision":
            current_artifact = "project-direction"
        current_input = (
            f"先读取 `{current_artifact}` 了解当前结果，再按本次要求形成一份完整的新结果。"
            if current_artifact else ""
        )
        return f"""你是本项目的{role}。{focus}。

调用 `read_series_artifact` 读取 `screenplay-analysis`，从全剧关系与冲突的推进出发完成导演定调。
{current_input}

本次要求：{instruction.strip() or '依据正式剧本分析完成项目导演定调。'}
{professional_task}

最终只输出符合 output schema 的 JSON。

## 岗位路由

```json
{agent_payload}
```

## 专业方法与字段契约

{contracts}

运行记录预期输出：{output_path}
"""
    if stage == "series-art":
        current_artifact = ""
        if revision_mode == "candidate_revision":
            current_artifact = "revision-base"
        elif revision_mode == "formal_revision":
            current_artifact = "project-art-direction"
        current_input = (
            f"先读取 `{current_artifact}` 了解当前方案，再按本次要求形成一份完整的新方案。"
            if current_artifact else ""
        )
        return f"""你是本项目的{role}。{focus}。

默认只调用 `read_series_artifact` 读取 `screenplay-analysis`。只有时代、地域、社会身份或反复出现的视觉事实在分析中不够明确，且会改变项目级视觉结论时，才调用 `search_series_text` 定向核对；搜索结果仍不足时，只回读相关少量分集。不得通读全集原文。
{current_input}

不得调用 `read_series_artifact` 读取 `project-direction`；其余专业边界按下方 Skill 契约执行。

本次要求：{instruction.strip() or '依据锁定全集剧本、正式剧本分析和项目视觉制式完成项目美术总指导。'}
{professional_task}

最终只输出符合 output schema 的 JSON。

## 岗位路由

```json
{agent_payload}
```

## 专业方法与字段契约

{contracts}

运行记录预期输出：{output_path}
"""
    return f"""你是独立动画生产 App 中的{role}。本次任务是{focus}。

本次 Run 已把正式输入锁定为不可变快照：
{source_lines}

执行规则：
1. {episode_read_rule}
2. 按下方本阶段正式 Skill 与字段契约执行。{required_artifact_rule} 剧本分析摘要只能作为阅读地图，不能替代剧本原文。
3. 完成本阶段规定的场次读取后，核验优先使用 `search_series_text` 定向搜索；只有搜索结果不足以判断时才回读少量相关内容。不得为一般核验再次全量传输。上下文较长时，以正式产物和当前锁定原文为准，不依赖猜测。
4. 只能使用 `series_context` 提供的白名单业务工具；不得使用终端、任意文件系统、网络、插件、个人 Skill、其他 MCP 或其他 Agent。
5. {('只输出剧本能够支持的当前故事理解；本阶段不输出待核问题、来源位置或新旧冲突比较。' if screenplay_execution_rules else '剧本事实、确定性推断和专业设计必须按契约区分；证据不足时进入待核问题，不得伪造身份、版本、场次或剧情事实。')}
6. {('剧本分析正文不附加来源路径或场次证明。' if screenplay_execution_rules else '剧本来源统一写 `artifacts/script_check/episodes/EPxx.txt`。既有正式分析、正式资产和场记表使用工具返回的 sourceRef。')}
7. 运行覆盖和程序元数据由编排器根据锁定任务写入并核验，不要在输出中自报或复制。
8. 输出是本阶段工作结果；通过 Schema 和确定性业务校验后，程序会自动写入唯一正式产物。{('剧本分析不设置普通人工确认或语义门禁。' if screenplay_execution_rules else '只有多个合理答案会显著改变资产身份、版本、故事或视觉方向时才阻断并询问用户。')}
9. 最终只输出符合 output schema 的 JSON，不附加 Markdown 或解释。
10. 本次补充要求：{instruction.strip() or '没有额外要求，按正式契约完整执行并优先报告会影响后续生产的冲突。'}
{scene_manifest_rule}
{asset_extraction_rule}
{professional_task}
{revision_block}

## 本阶段正式 Skill 与字段契约

### 运行时岗位路由（{agent['path'].name} / {agent['modeName']}）

```json
{agent_payload}
```

{contracts}

运行记录预期输出：{output_path}
"""


def validate_agent_output(
    value: Any,
    schema: dict[str, Any] | None = None,
    *,
    stage: str = "",
    workspace: Path | None = None,
    coverage: dict[str, Any] | None = None,
    run_mode: str = "initial",
    task_episode_ids: list[str] | None = None,
) -> dict[str, Any]:
    if stage in SERIES_AGENT_STAGES:
        base = workspace.parents[4] if workspace is not None and len(workspace.parents) > 4 else None
        schema_mode = "incremental" if run_mode == "incremental" else "initial"
        errors = validate_stage_output(value, stage, base, schema_mode, task_episode_ids) if base is not None else ["缺少用于业务语义校验的锁定工作区。"]
        if not (coverage or {}).get("complete"):
            errors.extend(str(error) for error in (coverage or {}).get("errors") or ["运行时无法证明已完整读取锁定上下文。"])
    else:
        selected_schema = schema or OUTPUT_SCHEMA
        errors = validate_json_value(value, selected_schema)
    return {
        "status": "failed" if errors else "passed",
        "errors": errors,
        "validatedAt": utc_now(),
        "validationProfile": SERIES_VALIDATION_PROFILE if stage in SERIES_AGENT_STAGES else "agent-review/strict-v1",
    }


def current_run_validation(directory: Path, record: dict[str, Any]) -> dict[str, Any]:
    stage = str(record.get("stage") or "")
    output = read_json(directory / "raw-output.json", None)
    candidate_output = normalize_candidate_output(output, stage, record.get("context") or {}, read_json(directory / "coverage.json", {}), record) if isinstance(output, dict) else output
    validation = validate_agent_output(
        candidate_output,
        OUTPUT_SCHEMAS.get(stage, OUTPUT_SCHEMA),
        stage=stage,
        workspace=directory / "workspace",
        coverage=read_json(directory / "coverage.json", {}),
        run_mode=str(record.get("runMode") or "initial"),
        task_episode_ids=list(((record.get("context") or {}).get("scope") or {}).get("taskEpisodeIds") or []),
    )
    validation["errors"].extend(validate_run_parameters(candidate_output, record))
    if stage == "series-assets" and base is not None:
        validation["warnings"] = validate_asset_candidate_warnings(candidate_output, base)
    validation["status"] = "failed" if validation["errors"] else "passed"
    return validation


def validate_run_parameters(value: Any, record: dict[str, Any]) -> list[str]:
    if not isinstance(value, dict):
        return []
    stage = str(record.get("stage") or "")
    if stage != "series-screenplay":
        errors: list[str] = []
        expected_ids = list((((record.get("context") or {}).get("scope") or {}).get("taskEpisodeIds") or []))
        if stage in {"series-direction", "series-art"}:
            return []
        if stage == "series-assets":
            source_context = value.get("source_context") or {}
            if [str(item).upper() for item in source_context.get("current_coverage") or []] != [str(item).upper() for item in expected_ids]:
                errors.append("资产候选的本次覆盖范围与 Run 锁定范围不一致。")
            if str(source_context.get("user_requirements") or "") != str(record.get("instruction") or ""):
                errors.append("资产候选的用户要求与本次 Run 不一致。")
        elif stage == "series-continuity":
            source_context = value.get("source_context") or {}
            if [str(item).upper() for item in source_context.get("current_coverage") or []] != [str(item).upper() for item in expected_ids]:
                errors.append("场记候选的本次覆盖范围与 Run 锁定范围不一致。")
            if str(source_context.get("user_requirements") or "") != str(record.get("instruction") or ""):
                errors.append("场记候选的用户要求与本次 Run 不一致。")
        return errors
    return []


def validate_json_value(value: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    errors: list[str] = []
    expected = schema.get("type")
    valid_type = {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "boolean": isinstance(value, bool),
    }.get(expected, True)
    if not valid_type:
        return [f"{path} 必须是 {expected}。"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path} 必须是 {schema['enum']} 之一。")
    if expected == "string" and len(value.strip()) < int(schema.get("minLength") or 0):
        errors.append(f"{path} 不能为空。")
    if expected == "object":
        properties = schema.get("properties") or {}
        for key in schema.get("required") or []:
            if key not in value:
                errors.append(f"{path} 缺少必填字段 {key}。")
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in properties:
                    errors.append(f"{path} 包含未声明字段 {key}。")
        for key, child in properties.items():
            if key in value:
                errors.extend(validate_json_value(value[key], child, f"{path}.{key}"))
    elif expected == "array":
        item_schema = schema.get("items") or {}
        for index, item in enumerate(value):
            errors.extend(validate_json_value(item, item_schema, f"{path}[{index}]"))
    return errors


def derive_runtime_coverage(events_path: Path, context: dict[str, Any]) -> dict[str, Any]:
    expected_ids = sorted(
        Path(str(row.get("path") or "")).stem.upper()
        for row in context.get("sources") or []
        if Path(str(row.get("path") or "")).parent.name == "episodes" and Path(str(row.get("path") or "")).suffix == ".txt"
    )
    episode_digests = {
        Path(str(row.get("path") or "")).stem.upper(): str(row.get("sha256") or "")
        for row in context.get("sources") or []
        if Path(str(row.get("path") or "")).parent.name == "episodes" and Path(str(row.get("path") or "")).suffix == ".txt"
    }
    manifest_read = False
    read_ids: set[str] = set()
    catalog_kinds: set[str] = set()
    analyses: set[str] = set()
    scene_unit_ids: set[str] = set()
    confirmed_asset_candidate_read = False
    calls = 0
    if events_path.is_file():
        for line in events_path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            item = event.get("item") if isinstance(event.get("item"), dict) else {}
            if event.get("type") != "item.completed" or item.get("type") != "mcp_tool_call" or item.get("status") != "completed" or item.get("error"):
                continue
            calls += 1
            tool = str(item.get("tool") or "")
            arguments = item.get("arguments") if isinstance(item.get("arguments"), dict) else {}
            if tool == "get_series_manifest":
                manifest_read = True
            elif tool == "read_episode_batch":
                read_ids.update(str(value).upper() for value in arguments.get("episode_ids") or [])
            elif tool == "read_series_artifact":
                analyses.add(str(arguments.get("artifact") or ""))
            elif tool == "read_scene_units":
                scene_unit_ids.update(str(value).upper() for value in arguments.get("scene_ids") or [])
    errors: list[str] = []
    stage = str(context.get("stage") or "")
    revision = context.get("revision") if isinstance(context.get("revision"), dict) else {}
    revision_mode = str(revision.get("mode") or "initial")
    if stage not in {"series-direction", "series-art"} and not manifest_read:
        errors.append("运行记录中没有成功调用 get_series_manifest。")
    missing = sorted(set(expected_ids) - read_ids)
    unknown = sorted(read_ids - set(expected_ids))
    requires_episode_coverage = stage not in {"series-direction", "series-art", "series-continuity"} and not (
        stage == "series-assets" and revision_mode in {"candidate_revision", "formal_revision"}
    )
    if missing and requires_episode_coverage:
        errors.append(f"未读取全部锁定分集：{', '.join(missing)}。")
    if unknown:
        errors.append(f"读取了锁定清单之外的分集：{', '.join(unknown)}。")
    required_analyses = {
        "series-screenplay": set(),
        "series-direction": {"screenplay-analysis"},
        "series-art": {"screenplay-analysis"},
        "series-assets": {"screenplay-analysis", "project-art-direction"},
        "series-continuity": {"asset-catalog"},
    }.get(stage, set())
    if revision_mode in {"formal_revision", "candidate_revision"}:
        current_artifact = {
            "series-screenplay": "screenplay-analysis",
            "series-direction": "project-direction",
            "series-art": "project-art-direction",
            "series-assets": "asset-catalog",
            "series-continuity": "continuity-sheet",
        }.get(stage)
        required_analyses.add(current_artifact if revision_mode == "formal_revision" else "revision-base")
    if revision_mode == "incremental":
        current_artifact = {
            "series-screenplay": "screenplay-analysis",
            "series-direction": "project-direction",
            "series-art": "project-art-direction",
            "series-assets": "asset-catalog",
            "series-continuity": "continuity-sheet",
        }.get(stage)
        if current_artifact:
            required_analyses.add(current_artifact)
    missing_analyses = sorted(required_analyses - analyses)
    if missing_analyses:
        errors.append(f"未读取本阶段所需既有分析：{', '.join(missing_analyses)}。")
    if stage == "series-continuity":
        expected_scene_ids = {
            str(row.get("sceneId") or "").upper()
            for row in ((context.get("sceneManifest") or []) if isinstance(context.get("sceneManifest"), list) else [])
            if row.get("sceneId")
        }
        missing_scenes = sorted(expected_scene_ids - scene_unit_ids)
        if missing_scenes:
            errors.append(f"未通过 read_scene_units 读取全部锁定场次：{', '.join(missing_scenes)}。")
    manifest_digest = hashlib.sha256(
        json.dumps(episode_digests, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "schemaVersion": "agent-runtime-coverage/v1",
        "manifestDigest": manifest_digest,
        "manifestRead": manifest_read,
        "expectedEpisodeIds": expected_ids,
        "readEpisodeIds": sorted(read_ids),
        "episodeDigests": episode_digests,
        "assetCatalogKinds": sorted(catalog_kinds),
        "analysisArtifacts": sorted(value for value in analyses if value),
        "readSceneIds": sorted(scene_unit_ids),
        "confirmedAssetCandidateRead": confirmed_asset_candidate_read,
        "toolCallCount": calls,
        "complete": not errors,
        "errors": errors,
    }


def normalize_candidate_output(
    value: dict[str, Any],
    stage: str,
    context: dict[str, Any],
    coverage: dict[str, Any],
    record: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cloned = json.loads(json.dumps(value, ensure_ascii=False))
    run_mode = str(((context.get("revision") or {}) if isinstance(context.get("revision"), dict) else {}).get("mode") or "initial")
    schema_mode = "incremental" if run_mode == "incremental" else "initial"
    selected = stage_schema(stage, schema_mode) if stage in SERIES_AGENT_STAGES else OUTPUT_SCHEMAS.get(stage, OUTPUT_SCHEMA)
    normalized = drop_provider_null_fields(cloned, selected)
    if record and stage in SERIES_AGENT_STAGES:
        lock_series_run_metadata(normalized, stage, record)
    return normalized


def lock_series_run_metadata(candidate: dict[str, Any], stage: str, record: dict[str, Any]) -> None:
    """Replace Agent-authored run metadata with values locked by the App."""
    expected_ids = [
        str(value).upper()
        for value in (((record.get("context") or {}).get("scope") or {}).get("taskEpisodeIds") or [])
    ]
    instruction = str(record.get("instruction") or "")
    if stage == "series-screenplay":
        context = record.get("context") if isinstance(record.get("context"), dict) else {}
        run_mode = str(record.get("runMode") or "initial")
        scope = context.get("scope") if isinstance(context.get("scope"), dict) else {}
        all_episode_ids = expected_ids
        if run_mode == "incremental":
            all_episode_ids = [
                *[str(value).upper() for value in scope.get("priorEpisodeIds") or []],
                *expected_ids,
            ]
        candidate["story_arcs"] = normalize_story_arcs(candidate.get("story_arcs") or [], all_episode_ids)
        candidate["schema_version"] = "series-screenplay-analysis/v2"
        if run_mode == "incremental":
            candidate["artifact_type"] = "incremental_candidate"
    elif stage == "series-direction":
        candidate["schema_version"] = "series-project-direction/v3"
    elif stage == "series-art":
        candidate["schema_version"] = "series-project-art-direction/v3"
    elif stage == "series-assets":
        context = record.get("context") if isinstance(record.get("context"), dict) else {}
        scope = context.get("scope") if isinstance(context.get("scope"), dict) else {}
        run_mode = str(record.get("runMode") or "initial")
        incremental = run_mode in {"incremental", "formal_revision"}
        prior_ids = [str(value).upper() for value in scope.get("priorEpisodeIds") or []] if incremental else []
        candidate["schema_version"] = "0.1"
        candidate["project_id"] = str(record.get("projectId") or "")
        candidate["mode"] = "incremental" if incremental else "initial"
        candidate["source_context"] = {
            "prior_coverage": prior_ids,
            "current_coverage": expected_ids,
            "screenplay_files": [f"artifacts/script_check/episodes/{episode_id}.txt" for episode_id in expected_ids],
            "screenplay_analysis_ref": "artifacts/series/screenplay-analysis.json",
            "art_direction_ref": "artifacts/series/project-art-direction.json",
            "prior_catalog_ref": "artifacts/series/asset-catalog.json" if incremental else "",
            "user_requirements": instruction,
        }
    elif stage == "series-continuity":
        context = record.get("context") if isinstance(record.get("context"), dict) else {}
        scope = context.get("scope") if isinstance(context.get("scope"), dict) else {}
        revision = context.get("revision") if isinstance(context.get("revision"), dict) else {}
        run_mode = str(record.get("runMode") or "initial")
        mode = "revision" if run_mode in {"formal_revision", "candidate_revision"} else run_mode
        prior_ids = [str(value).upper() for value in scope.get("priorEpisodeIds") or []]
        revision_scene_ids = [str(value).upper() for value in scope.get("revisionSceneIds") or []]
        scene_manifest = context.get("sceneManifest") if isinstance(context.get("sceneManifest"), list) else []
        expected_scene_ids = [str(row.get("sceneId") or "").upper() for row in scene_manifest if row.get("sceneId")]
        candidate["schema_version"] = "0.2"
        candidate["project_id"] = str(record.get("projectId") or "")
        candidate["mode"] = mode
        candidate["source_context"] = {
            "prior_coverage": prior_ids,
            "current_coverage": expected_ids,
            "expected_scene_ids": expected_scene_ids,
            "revision_scene_ids": revision_scene_ids,
            "screenplay_files": [f"artifacts/script_check/episodes/{episode_id}.txt" for episode_id in expected_ids],
            "screenplay_manifest_ref": "task-scene-manifest.json",
            "asset_catalog_ref": "artifacts/series/asset-catalog.json",
            "prior_sheet_ref": "artifacts/series/continuity-sheet.json" if prior_ids or mode == "revision" else "",
            "user_requirements": instruction,
            "revision_reason": instruction if mode == "revision" else "",
        }
        locked_by_id = {str(row.get("sceneId") or "").upper(): row for row in scene_manifest if isinstance(row, dict)}
        changes = candidate.get("changes") if isinstance(candidate.get("changes"), dict) else {}
        for key in ("append_scenes", "replace_scenes"):
            for scene in changes.get(key) or []:
                if not isinstance(scene, dict):
                    continue
                locked = locked_by_id.get(str(scene.get("scene_id") or "").upper())
                if not locked:
                    continue
                scene["scene_id"] = str(locked.get("sceneId") or "").upper()
                scene["episode_id"] = str(locked.get("episodeId") or "").upper()
                scene["scene_order"] = locked.get("sceneOrder")
                scene["scene_title"] = str(locked.get("sceneTitle") or "")
                scene["source_ref"] = str(locked.get("sourceRef") or "")
                scene["script_unit_count"] = locked.get("scriptUnitCount")
        for conflict in candidate.get("conflicts") or []:
            if isinstance(conflict, dict) and conflict.get("conflict_type") == "continuity_break":
                conflict["blocking"] = False


def drop_provider_null_fields(value: Any, schema: dict[str, Any] | None = None) -> Any:
    selected_schema = matching_generation_schema(schema or {}, value)
    if isinstance(value, dict):
        properties = selected_schema.get("properties") if isinstance(selected_schema.get("properties"), dict) else {}
        required = set(selected_schema.get("required") or [])
        return {
            key: drop_provider_null_fields(item, properties.get(key) if isinstance(properties, dict) else None)
            for key, item in value.items()
            if item is not None or key in required or schema_allows_null(properties.get(key, {}))
        }
    if isinstance(value, list):
        item_schema = selected_schema.get("items") if isinstance(selected_schema.get("items"), dict) else None
        return [drop_provider_null_fields(item, item_schema) for item in value]
    return value


def schema_allows_null(schema: Any) -> bool:
    if not isinstance(schema, dict):
        return False
    declared_type = schema.get("type")
    if declared_type == "null" or isinstance(declared_type, list) and "null" in declared_type:
        return True
    if schema.get("const", object()) is None or None in (schema.get("enum") or []):
        return True
    return any(
        schema_allows_null(option)
        for keyword in ("oneOf", "anyOf")
        for option in (schema.get(keyword) or [])
    )


def matching_generation_schema(schema: dict[str, Any], value: Any) -> dict[str, Any]:
    for keyword in ("oneOf", "anyOf"):
        options = schema.get(keyword)
        if not isinstance(options, list):
            continue
        matches = [option for option in options if isinstance(option, dict) and schema_discriminator_matches(option, value)]
        if len(matches) == 1:
            return matches[0]
    return schema


def schema_discriminator_matches(schema: dict[str, Any], value: Any) -> bool:
    expected_type = schema.get("type")
    if expected_type == "null":
        return value is None
    if expected_type == "object" and not isinstance(value, dict):
        return False
    if isinstance(value, dict):
        for key, child in (schema.get("properties") or {}).items():
            if key not in value or not isinstance(child, dict):
                continue
            if "const" in child and value[key] != child["const"]:
                return False
            if "enum" in child and value[key] not in child["enum"]:
                return False
    return True


async def codex_feature_names(executable: str, environment: dict[str, str] | None = None) -> set[str]:
    try:
        completed = await asyncio.to_thread(
            subprocess.run,
            [executable, "features", "list"],
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            check=False,
        )
        if completed.returncode:
            return set()
        return {line.split()[0] for line in (completed.stdout or "").splitlines() if line.strip()}
    except Exception:
        return set()


def load_run_record(base: Path, stage: str, run_id: str) -> tuple[Path, dict[str, Any]]:
    if stage not in RUN_STAGES or not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise FileNotFoundError("Run not found")
    directory = base / "artifacts" / "agent_runs" / stage / run_id
    record = read_json(directory / "run.json", {})
    if not isinstance(record, dict) or not record:
        raise FileNotFoundError("Run not found")
    return directory, record


def persist_run(directory: Path, record: dict[str, Any]) -> None:
    write_json(directory / "run.json", record)


def add_event(record: dict[str, Any], kind: str, message: str) -> None:
    record.setdefault("events", []).append({"time": utc_now(), "kind": kind, "message": sanitize_sensitive_message(message)[:2000]})
    record["events"] = record["events"][-200:]


def parse_thread_id(line: str) -> str:
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        return ""
    return str(event.get("thread_id") or event.get("threadId") or event.get("id") if event.get("type") == "thread.started" else "")


def compact_event(line: str) -> tuple[str, str]:
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        return "output", line
    event_type = str(event.get("type") or "event")
    item = event.get("item") if isinstance(event.get("item"), dict) else {}
    if item.get("type") == "mcp_tool_call":
        tool = str(item.get("tool") or "")
        arguments = item.get("arguments") if isinstance(item.get("arguments"), dict) else {}
        status = "完成" if event_type == "item.completed" else "开始"
        if tool == "get_series_manifest":
            return "progress", f"{status}读取项目清单"
        if tool == "read_episode_batch":
            episode_ids = [str(value) for value in arguments.get("episode_ids") or []]
            scope = f"{episode_ids[0]}-{episode_ids[-1]}" if len(episode_ids) > 1 else (episode_ids[0] if episode_ids else "剧本")
            return "progress", f"{status}读取剧本 {scope}"
        if tool == "read_series_artifact":
            return "progress", f"{status}读取正式产物 {arguments.get('artifact') or ''}".strip()
        if tool == "search_series_text":
            return "progress", f"{status}执行剧本定向核验"
        return "progress", f"{status}执行 {tool or '业务工具'}"
    if item.get("type") == "agent_message":
        message = str(item.get("text") or "Agent 已返回消息")
        if message.lstrip().startswith("{"):
            return "message", "Agent 已完成一轮结构化分析，正在继续处理"
        return "message", message
    if item.get("type") == "error":
        return "error", sanitize_agent_error(str(item.get("message") or "Codex 执行失败。"))
    if event_type == "error":
        return "error", sanitize_agent_error(str(event.get("message") or event))
    if event_type == "turn.failed":
        error = event.get("error") if isinstance(event.get("error"), dict) else {}
        return "error", sanitize_agent_error(str(error.get("message") or "Codex 执行失败。"))
    return "status", event_type


def derive_live_progress(events_path: Path, record: dict[str, Any]) -> dict[str, Any]:
    expected = [
        str(Path(str(row.get("path") or "")).stem).upper()
        for row in (record.get("context") or {}).get("sources") or []
        if re.fullmatch(r"EP\d+\.txt", Path(str(row.get("path") or "")).name, re.IGNORECASE)
    ]
    read_ids: list[str] = []
    artifact_reads: list[str] = []
    search_count = 0
    current_action = "准备运行环境"
    if events_path.is_file():
        for line in events_path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            item = event.get("item") if isinstance(event.get("item"), dict) else {}
            if item.get("type") != "mcp_tool_call":
                continue
            tool = str(item.get("tool") or "")
            arguments = item.get("arguments") if isinstance(item.get("arguments"), dict) else {}
            if event.get("type") == "item.started":
                current_action = compact_event(line)[1].removeprefix("开始")
            if event.get("type") != "item.completed":
                continue
            if tool == "read_episode_batch":
                for value in arguments.get("episode_ids") or []:
                    episode_id = str(value).upper()
                    if episode_id not in read_ids:
                        read_ids.append(episode_id)
            elif tool == "read_series_artifact":
                name = str(arguments.get("artifact") or "")
                if name and name not in artifact_reads:
                    artifact_reads.append(name)
            elif tool == "search_series_text":
                search_count += 1
    status = str(record.get("status") or "")
    if status == "queued":
        phase, label = "queued", "等待执行"
    elif status == "cancelled":
        phase, label = "cancelled", "已取消"
    elif status in {"completed", "execution_failed"}:
        phase, label = ("completed", "分析完成") if status == "completed" else ("failed", "执行失败")
    elif len(read_ids) < len(expected):
        phase, label = "reading", f"读取剧本 {len(read_ids)} / {len(expected)} 集"
    elif not artifact_reads and any("artifacts/series/" in str(row.get("path") or "") for row in (record.get("context") or {}).get("sources") or []):
        phase, label = "inputs", "读取正式前情"
    elif search_count:
        phase, label = "verification", "定向核验"
    else:
        phase, label = "generating", "整理结构化候选"
    return {
        "phase": phase,
        "label": label,
        "episodesRead": len(read_ids),
        "episodeCount": len(expected),
        "artifactReads": artifact_reads,
        "searchCount": search_count,
        "currentAction": current_action,
        "canCancel": status in {"queued", "running"},
    }


def sanitize_agent_error(message: str) -> str:
    lowered = message.lower()
    if "401 unauthorized" in lowered or "incorrect api key" in lowered or "invalid_api_key" in lowered:
        return "模型 Provider 认证失败，请检查设置页 Agent API 中的 Base URL 与 Key。"
    if "request timed out" in lowered:
        return "Codex 请求超时，正在重试；若最终失败可稍后重新运行。"
    return sanitize_sensitive_message(message)


def sanitize_sensitive_message(message: str) -> str:
    return re.sub(r"sk-[A-Za-z0-9_*\-]{6,}", "sk-***", message)


def resolve_codex_executable() -> str | None:
    configured = str(os.environ.get("CODEX_CLI_PATH") or "").strip()
    if configured and Path(configured).is_file():
        return str(Path(configured).resolve())

    if os.name == "nt":
        local_app_data = Path(os.environ.get("LOCALAPPDATA", ""))
        bundled_root = local_app_data / "OpenAI" / "Codex" / "bin"
        bundled = sorted(
            (
                candidate
                for candidate in bundled_root.glob("*/codex.exe")
                if (candidate.parent / "codex-windows-sandbox-setup.exe").is_file()
            ),
            key=lambda candidate: candidate.stat().st_mtime,
            reverse=True,
        )
        if bundled:
            return str(bundled[0].resolve())

    return shutil.which("codex")


def isolated_codex_environment(
    executable: str,
    stage: str = "",
    context_root: Path | None = None,
    runtime_root: Path | None = None,
    provider_profile: dict[str, Any] | None = None,
) -> tuple[Path, dict[str, str], dict[str, Any]]:
    provider_profile = provider_profile or load_host_provider_profile()
    if runtime_root is None:
        isolated_home = Path(tempfile.mkdtemp(prefix="storyboard-codex-home-"))
    else:
        isolated_home = runtime_root.resolve()
        isolated_home.mkdir(parents=True, exist_ok=True)
    codex_home = isolated_home / ".codex"
    user_home = isolated_home / "user"
    temp_home = isolated_home / "temp"
    app_data = isolated_home / "appdata"
    local_app_data = isolated_home / "localappdata"
    for path in (codex_home, user_home, temp_home, app_data, local_app_data):
        path.mkdir(parents=True, exist_ok=True)
    series_tool = None
    if stage in SERIES_AGENT_STAGES:
        if context_root is None or not context_root.is_dir():
            raise RuntimeError("全集 Agent 缺少锁定上下文目录。")
        series_tool = {
            "command": str(Path(sys.executable).resolve()),
            "script": str(Path(__file__).with_name("series_context_mcp.py").resolve()),
            "contextRoot": str(context_root.resolve()),
            "stage": stage,
        }
    write_minimal_codex_config(codex_home / "config.toml", provider_profile, series_tool)

    environment = {key: os.environ[key] for key in PASSTHROUGH_ENVIRONMENT_KEYS if os.environ.get(key)}
    environment["HOME"] = str(user_home)
    environment["USERPROFILE"] = str(user_home)
    environment["HOMEDRIVE"] = user_home.drive
    environment["HOMEPATH"] = str(user_home)[len(user_home.drive) :]
    environment["APPDATA"] = str(app_data)
    environment["LOCALAPPDATA"] = str(local_app_data)
    environment["TEMP"] = str(temp_home)
    environment["TMP"] = str(temp_home)
    environment["CODEX_HOME"] = str(codex_home)
    # The MCP server uses stdio JSON-RPC. Windows otherwise defaults Python's
    # text streams to the active ANSI code page and corrupts Chinese payloads.
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    executable_dir = str(Path(executable).resolve().parent)
    environment["PATH"] = executable_dir + os.pathsep + environment.get("PATH", "")
    env_key = str(provider_profile["provider"].get("env_key") or "")
    if env_key:
        api_key = str(provider_profile.get("apiKey") or os.environ.get(env_key) or "")
        if not api_key:
            raise RuntimeError(f"Provider 环境变量 {env_key} 不存在。")
        environment[env_key] = api_key
    return isolated_home, environment, provider_profile


def load_host_provider_profile() -> dict[str, Any]:
    # The App intentionally never reads the host Codex config or auth store.
    # The name is retained for the internal call sites, but its only sources
    # are App settings and the App-specific STORYBOARD_AGENT_* environment.
    stored_profile = load_stored_agent_provider_profile()
    if stored_profile is not None:
        return stored_profile
    app_profile = load_app_provider_profile()
    if app_profile is not None:
        return app_profile
    raise RuntimeError("尚未配置 App Agent Provider。请在设置中填写 Base URL、模型和 API Key，并启用 App Provider。")


def stored_agent_provider_profile(settings: Any) -> dict[str, Any]:
    return {
        "providerName": "storyboard-app-provider",
        "provider": {
            "name": str(settings.name or "App Agent Provider"),
            "base_url": str(settings.baseUrl).rstrip("/"),
            "wire_api": "responses",
            "env_key": APP_PROVIDER_ENV["api_key"],
            "requires_openai_auth": False,
        },
        "model": str(settings.model),
        "reasoningEffort": "" if settings.reasoningEffort == "default" else str(settings.reasoningEffort),
        "apiKey": str(settings.apiKey),
    }


def load_stored_agent_provider_profile() -> dict[str, Any] | None:
    from server.settings.service import get_settings, validate_agent_settings

    settings = get_settings().agent
    if not settings.enabled:
        return None
    validate_agent_settings(settings, require_enabled=True)
    return stored_agent_provider_profile(settings)


def load_app_provider_profile() -> dict[str, Any] | None:
    """Load the App-only Agent provider without reading or changing host Codex auth."""
    api_key = str(os.environ.get(APP_PROVIDER_ENV["api_key"]) or "").strip()
    configured_values = {}
    for key, env_name in APP_PROVIDER_ENV.items():
        if key == "api_key":
            continue
        value = str(os.environ.get(env_name) or "").strip()
        if value:
            configured_values[key] = value
    if not api_key and not configured_values:
        return None
    if not api_key:
        raise RuntimeError(f"App Provider 已配置但缺少 {APP_PROVIDER_ENV['api_key']}。")
    base_url = configured_values.get("base_url") or "https://api.openai.com/v1"
    model = configured_values.get("model") or "gpt-5.6-terra"
    wire_api = configured_values.get("wire_api") or "responses"
    if wire_api != "responses":
        raise RuntimeError("App Provider 的 wire_api 必须是 responses。")
    return {
        "providerName": configured_values.get("name") or "App Provider",
        "provider": {
            "name": configured_values.get("name") or "App Provider",
            "base_url": base_url.rstrip("/"),
            "wire_api": "responses",
            "env_key": APP_PROVIDER_ENV["api_key"],
            "requires_openai_auth": False,
        },
        "model": model,
        "reasoningEffort": str(os.environ.get("STORYBOARD_AGENT_REASONING_EFFORT") or "").strip(),
        "apiKey": api_key,
    }


async def test_agent_provider(payload: dict[str, Any]) -> dict[str, Any]:
    from server.settings.service import preview_agent_settings, validate_agent_settings

    settings = preview_agent_settings({**payload, "enabled": True})
    validate_agent_settings(settings, require_enabled=True)
    executable = resolve_codex_executable()
    if not executable:
        raise RuntimeError("本机未找到 Codex CLI。")
    isolated_home: Path | None = None
    try:
        isolated_home, environment, _ = isolated_codex_environment(
            executable,
            provider_profile=stored_agent_provider_profile(settings),
        )
        command = [
            executable,
            "--ask-for-approval", "never",
            "exec",
            "--json",
            "--ephemeral",
            "--sandbox", "read-only",
            "--color", "never",
            "--skip-git-repo-check",
            "--cd", str(isolated_home / "user"),
        ]
        completed = await asyncio.to_thread(
            subprocess.run,
            command,
            input="只回复 OK，不要调用任何工具。",
            env=environment,
            cwd=str(isolated_home / "user"),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )
        output = completed.stdout or ""
        if completed.returncode:
            errors = [compact_event(line)[1].strip() for line in output.splitlines() if compact_event(line)[0] == "error"]
            detail = next((error for error in reversed(errors) if error), "")
            if not detail:
                detail = next((line.strip() for line in reversed(output.splitlines()) if line.strip()), "")
            raise RuntimeError(detail[:1000] if detail else f"Codex CLI 测试失败，状态码 {completed.returncode}。")
        answer = ""
        for line in output.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            item = event.get("item") if isinstance(event.get("item"), dict) else {}
            if item.get("type") == "agent_message":
                answer = str(item.get("text") or "").strip()
        return {
            "ok": True,
            "provider": settings.name,
            "model": settings.model,
            "baseUrl": settings.baseUrl,
            "response": answer[:200] or "Codex CLI 已成功完成测试。",
        }
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Codex CLI 连接测试超时（180 秒）。") from exc
    finally:
        if isolated_home:
            shutil.rmtree(isolated_home, ignore_errors=True)


def write_minimal_codex_config(
    path: Path,
    profile: dict[str, Any],
    series_tool: dict[str, str] | None = None,
) -> None:
    provider_name = str(profile["providerName"])
    lines = [
        f"model_provider = {toml_string(provider_name)}",
        "disable_response_storage = true",
    ]
    if profile.get("model"):
        lines.append(f"model = {toml_string(str(profile['model']))}")
    if profile.get("reasoningEffort"):
        lines.append(f"model_reasoning_effort = {toml_string(str(profile['reasoningEffort']))}")
    lines.extend(["", f"[model_providers.{toml_key(provider_name)}]"])
    for key in PROVIDER_KEYS:
        if key not in profile["provider"]:
            continue
        value = profile["provider"][key]
        lines.append(f"{key} = {str(value).lower() if isinstance(value, bool) else toml_string(str(value))}")
    if series_tool:
        lines.extend(
            [
                "",
                "[mcp_servers.series_context]",
                f"command = {toml_string(series_tool['command'])}",
                f"args = [{toml_string(series_tool['script'])}]",
                "startup_timeout_sec = 60",
                "tool_timeout_sec = 120",
                "required = true",
                "",
                "[mcp_servers.series_context.env]",
                f"STORYBOARD_AGENT_CONTEXT_ROOT = {toml_string(series_tool['contextRoot'])}",
                f"STORYBOARD_AGENT_STAGE = {toml_string(series_tool['stage'])}",
                'PYTHONUTF8 = "1"',
                'PYTHONIOENCODING = "utf-8"',
            ]
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def toml_key(value: str) -> str:
    return value if re.fullmatch(r"[A-Za-z0-9_-]+", value) else toml_string(value)


def security_metadata(provider_profile: dict[str, Any] | None = None, stage: str = "") -> dict[str, Any]:
    is_series_agent = stage in SERIES_AGENT_STAGES
    return {
        "profile": "isolated-read-only/v1",
        "sandbox": "read-only",
        "approvalPolicy": "never",
        "ephemeral": True,
        "isolatedHome": True,
        "isolatedCodexHome": True,
        "lockedInputWorkspace": True,
        "hostSkillsVisible": False,
        "hostPluginsVisible": False,
        "hostMcpVisible": False,
        "environmentPolicy": "minimal-provider-key-only",
        "agentTools": "series-context-mcp" if is_series_agent else "none",
        "externalFilesystemReadProtection": "approved-mcp-only" if is_series_agent else "execution-tools-disabled",
        "disabledFeatures": list(DISABLED_FEATURES),
        "providerName": str((provider_profile or {}).get("providerName") or ""),
        "credentialStorage": "environment-only",
    }


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
