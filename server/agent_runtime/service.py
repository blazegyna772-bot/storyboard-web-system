from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 runtime used by the local app.
    import tomli as tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from server.assets.service import get_project_base
from server.agent_runtime.series_pipeline import (
    ARTIFACT_FILES,
    SERIES_STAGE_CONFIG,
    SERIES_STAGE_ORDER,
    artifact_path,
    build_series_state,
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
    stage_schema,
    validate_stage_output,
)
from server.projects.visual_standard import visual_standard_config
from server.storage.json_io import read_json, write_json


REVIEW_STAGES = {"episode-review", "panel-review", "delivery-review"}
SERIES_AGENT_STAGES = set(SERIES_STAGE_ORDER)
SERIES_VALIDATION_PROFILE = "series-production-contract/v1"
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
EVIDENCE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["sourceType", "sourceRef", "episodeId", "sceneId", "evidenceType", "text"],
    "properties": {
        "sourceType": {"type": "string", "enum": ["screenplay", "asset-catalog", "series-analysis"]},
        "sourceRef": {"type": "string", "minLength": 1},
        "episodeId": {"type": "string"},
        "sceneId": {"type": "string"},
        "evidenceType": {"type": "string", "enum": ["exact", "paraphrase", "analysis", "catalog"]},
        "text": {"type": "string", "minLength": 1},
    },
}
CONFLICT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["conflictType", "scope", "description", "evidence"],
    "properties": {
        "conflictType": {"type": "string", "enum": ["fact", "identity", "version", "continuity", "coverage", "design"]},
        "scope": {"type": "string", "minLength": 1},
        "description": {"type": "string", "minLength": 1},
        "evidence": {"type": "array", "items": EVIDENCE_SCHEMA},
    },
}
SERIES_ASSET_OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "assetDrafts", "usageDrafts", "stateDrafts", "conflicts"],
    "properties": {
        "summary": {"type": "string", "minLength": 1},
        "assetDrafts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["operation", "kind", "assetId", "versionId", "mergeTargetAssetId", "mergeTargetVersionId", "name", "versionName", "aliases", "briefDescription", "changes", "evidence", "confidence"],
                "properties": {
                    "operation": {"type": "string", "enum": ["create", "update", "merge", "keep"]},
                    "kind": {"type": "string", "enum": ["characters", "scenes", "props"]},
                    "assetId": {"type": "string"},
                    "versionId": {"type": "string"},
                    "mergeTargetAssetId": {"type": "string"},
                    "mergeTargetVersionId": {"type": "string"},
                    "name": {"type": "string"},
                    "versionName": {"type": "string"},
                    "aliases": {"type": "array", "items": {"type": "string"}},
                    "briefDescription": {"type": "string"},
                    "changes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["field", "value"],
                            "properties": {
                                "field": {"type": "string", "enum": ["base_name", "name", "version_name", "aliases", "brief_description", "description", "version_note", "first_seen", "evidence", "image_prompt", "continuity", "status", "appearance", "outfit", "trigger"]},
                                "value": {"type": "string"},
                            },
                        },
                    },
                    "evidence": {"type": "array", "items": EVIDENCE_SCHEMA},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                },
            },
        },
        "usageDrafts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["operation", "assignmentId", "episodeId", "sceneId", "kind", "assetId", "versionId", "source", "note", "evidence", "confidence"],
                "properties": {
                    "operation": {"type": "string", "enum": ["create", "update", "delete", "keep"]},
                    "assignmentId": {"type": "string"},
                    "episodeId": {"type": "string"},
                    "sceneId": {"type": "string"},
                    "kind": {"type": "string", "enum": ["characters", "scenes", "props"]},
                    "assetId": {"type": "string"},
                    "versionId": {"type": "string"},
                    "source": {"type": "string", "minLength": 1},
                    "note": {"type": "string"},
                    "evidence": {"type": "array", "items": EVIDENCE_SCHEMA},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                },
            },
        },
        "stateDrafts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["operation", "eventId", "episodeId", "sceneId", "sequence", "kind", "assetId", "versionId", "intrinsicState", "relationState", "source", "note", "sourceQuote", "evidence", "confidence"],
                "properties": {
                    "operation": {"type": "string", "enum": ["create", "update", "delete", "keep"]},
                    "eventId": {"type": "string"},
                    "episodeId": {"type": "string"},
                    "sceneId": {"type": "string"},
                    "sequence": {"type": "integer"},
                    "kind": {"type": "string", "enum": ["characters", "scenes", "props"]},
                    "assetId": {"type": "string"},
                    "versionId": {"type": "string"},
                    "intrinsicState": {"type": "string"},
                    "relationState": {"type": "string"},
                    "source": {"type": "string", "minLength": 1},
                    "note": {"type": "string"},
                    "sourceQuote": {"type": "string"},
                    "evidence": {"type": "array", "items": EVIDENCE_SCHEMA},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                },
            },
        },
        "conflicts": {"type": "array", "items": CONFLICT_SCHEMA},
    },
}
SERIES_ANALYSIS_OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["domain", "summary", "principles", "chapterGuidance", "exceptions", "conflicts"],
    "properties": {
        "domain": {"type": "string", "enum": ["direction", "art"]},
        "summary": {"type": "string", "minLength": 1},
        "principles": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["target", "scope", "guidanceType", "priority", "guidance", "evidence"],
                "properties": {
                    "target": {"type": "string"},
                    "scope": {"type": "string", "minLength": 1},
                    "guidanceType": {"type": "string", "enum": ["narrative", "performance", "rhythm", "camera", "space", "visual-style", "color", "lighting", "material", "asset-design", "continuity"]},
                    "priority": {"type": "string", "enum": ["required", "preferred", "optional"]},
                    "guidance": {"type": "string"},
                    "evidence": {"type": "array", "items": EVIDENCE_SCHEMA},
                },
            },
        },
        "chapterGuidance": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["chapterId", "episodeRange", "sceneIds", "target", "guidanceType", "priority", "guidance", "evidence"],
                "properties": {
                    "chapterId": {"type": "string", "minLength": 1},
                    "episodeRange": {"type": "string"},
                    "sceneIds": {"type": "array", "items": {"type": "string"}},
                    "target": {"type": "string", "minLength": 1},
                    "guidanceType": {"type": "string", "enum": ["narrative", "performance", "rhythm", "camera", "space", "visual-style", "color", "lighting", "material", "asset-design", "continuity"]},
                    "priority": {"type": "string", "enum": ["required", "preferred", "optional"]},
                    "guidance": {"type": "string"},
                    "evidence": {"type": "array", "items": EVIDENCE_SCHEMA},
                },
            },
        },
        "exceptions": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["scope", "target", "reason", "replacementGuidance", "evidence"],
                "properties": {
                    "scope": {"type": "string", "minLength": 1},
                    "target": {"type": "string", "minLength": 1},
                    "reason": {"type": "string", "minLength": 1},
                    "replacementGuidance": {"type": "string", "minLength": 1},
                    "evidence": {"type": "array", "items": EVIDENCE_SCHEMA},
                },
            },
        },
        "conflicts": {"type": "array", "items": CONFLICT_SCHEMA},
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
    if stage not in {"series-screenplay", "series-direction", "series-art", "series-assets"}:
        return codex_output_schema(formal)
    generation = json.loads(json.dumps(formal, ensure_ascii=False))
    if stage == "series-assets":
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
        process = await asyncio.create_subprocess_exec(executable, "--version", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=8)
        version = stdout.decode("utf-8", errors="replace").strip()
        if process.returncode:
            return {"codexFound": True, "runnable": False, "executable": executable, "version": version, "blockedReason": f"Codex CLI 无法启动，状态码 {process.returncode}", "stages": sorted(RUN_STAGES), "interactiveSessions": False}
        return {"codexFound": True, "runnable": True, "executable": executable, "version": version, "blockedReason": "", "stages": sorted(RUN_STAGES), "interactiveSessions": True}
    except Exception as exc:
        return {"codexFound": True, "runnable": False, "executable": executable, "version": "", "blockedReason": f"Codex CLI 检查失败：{exc}", "stages": sorted(RUN_STAGES), "interactiveSessions": False}


def create_agent_chat_session(root_path: Path, project_id: str, stage: str, title: str = "") -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    session_id = f"chat-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}"
    record = {
        "schemaVersion": "series-agent-chat/v1",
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
    return sorted((row for row in records if row), key=lambda row: str(row.get("updatedAt") or ""), reverse=True)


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
    base = get_project_base(root_path, project_id)
    session_path = chat_session_path(base, session_id)
    record = read_json(session_path, None)
    if not record:
        raise FileNotFoundError(session_id)
    turn_id = f"turn-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}"
    turn_dir = session_path.parent / "turns" / turn_id
    turn_dir.mkdir(parents=True, exist_ok=False)
    sources = chat_context_sources(base)
    context = write_locked_context(turn_dir, base, sources, "", "")
    workspace = write_locked_workspace(turn_dir, base, context)
    isolated_home: Path | None = None
    process: asyncio.subprocess.Process | None = None
    record.update({"status": "running", "updatedAt": utc_now(), "error": ""})
    write_json(session_path, record)
    try:
        stage = str(record.get("stage") or "series-screenplay")
        isolated_home, environment, _ = isolated_codex_environment(executable, stage=stage, context_root=workspace)
        output_path = turn_dir / ("chat-output.json" if stage == "series-screenplay" else "last-message.txt")
        command = [executable, "--ask-for-approval", "never", "exec", "--json", "--ephemeral", "--sandbox", "read-only", "--color", "never", "--cd", str(workspace)]
        if stage == "series-screenplay":
            write_json(turn_dir / "output-schema.json", SCREENPLAY_CHAT_OUTPUT_SCHEMA)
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
        prompt = build_agent_chat_prompt(record)
        assert process.stdin is not None and process.stdout is not None
        process.stdin.write(prompt.encode("utf-8"))
        await process.stdin.drain()
        process.stdin.close()
        last_error = ""
        with (turn_dir / "codex-events.jsonl").open("w", encoding="utf-8") as events:
            while line_bytes := await process.stdout.readline():
                line = line_bytes.decode("utf-8", errors="replace").rstrip()
                events.write(sanitize_sensitive_message(line) + "\n")
                kind, message = compact_event(line)
                if kind == "error":
                    last_error = message
        return_code = await process.wait()
        if return_code:
            raise RuntimeError(last_error or f"Codex CLI 退出，状态码 {return_code}")
        applied_updates: list[str] = []
        if stage == "series-screenplay":
            payload = read_json(output_path, None)
            if not isinstance(payload, dict):
                raise RuntimeError("剧本分析 Agent 没有返回有效的会话结果。")
            answer = str(payload.get("reply") or "").strip()
            updates = payload.get("updates") if isinstance(payload.get("updates"), list) else []
            if updates:
                applied_updates = apply_screenplay_chat_updates(root_path, project_id, updates)
        else:
            answer = output_path.read_text(encoding="utf-8", errors="replace").strip()
        if not answer:
            raise RuntimeError("Agent 没有返回可显示的内容。")
        record = read_json(session_path, record)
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
        if isolated_home:
            shutil.rmtree(isolated_home, ignore_errors=True)
        write_json(session_path, record)


def chat_session_path(base: Path, session_id: str) -> Path:
    if not re.fullmatch(r"chat-[A-Za-z0-9-]+", session_id):
        raise ValueError("无效的聊天会话编号。")
    return base / "artifacts" / "agent_chat" / session_id / "session.json"


def chat_context_sources(base: Path) -> list[Path]:
    sources: list[Path] = []
    project = base / "project.json"
    if project.is_file():
        sources.append(project)
    sources.extend(episode_paths(base))
    series = base / "artifacts" / "series"
    if series.is_dir():
        sources.extend(sorted(path for path in series.glob("*.json") if path.name in set(ARTIFACT_FILES.values())))
    if not sources:
        raise ValueError("当前项目没有可供 Agent 读取的剧本或正式全集产物。")
    return sources


def build_agent_chat_prompt(record: dict[str, Any]) -> str:
    messages = record.get("messages") or []
    history = "\n\n".join(
        f"{'用户' if row.get('role') == 'user' else 'Agent'}：{str(row.get('content') or '')}"
        for row in messages[-16:]
    )
    context = record.get("context") or {}
    screenplay_rules = ""
    if str(record.get("stage") or "") == "series-screenplay":
        screenplay_rules = """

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
    return f"""你是独立动画生产 App 的全集生产讨论助手。请使用中文直接回答用户当前问题。

当前页面上下文：
- 项目：{context.get('projectName') or record.get('projectId')}
- 阶段：{context.get('stageLabel') or context.get('stage') or record.get('stage')}
- 当前资产：{context.get('assetName') or '未选择'} {context.get('assetId') or ''}
- 当前版本：{context.get('versionName') or '未选择'} {context.get('versionId') or ''}
- 当前场次：{context.get('sceneId') or '未选择'}

工作规则：
1. 默认是讨论与建议模式；剧本分析阶段只有用户明确要求修改时，才按下方规则提交字段更新。其他阶段不得修改正式产物。
2. 只可使用 series_context 提供的项目剧本和已确认全集产物；不得调用本机 Skill、其他 MCP、插件、浏览器、网络或项目外资料。
3. 先根据问题按需读取 manifest、相关正式产物或剧本片段。不要为了简单页面操作问题通读全集。
4. 明确区分已确认事实、根据剧本作出的判断和建议。资料不足时直接说明。
5. 回答适合生产人员阅读，避免技术字段堆砌；默认简洁，需要时再展开。
{screenplay_rules}

本会话记录：
{history}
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


def create_agent_run(
    root_path: Path,
    project_id: str,
    stage: str,
    episode_id: str,
    panel_id: str,
    instruction: str,
    model: str = "",
    base_run_id: str = "",
) -> dict[str, Any]:
    if stage not in RUN_STAGES:
        raise ValueError("不支持的 Agent Run 阶段。")
    base = get_project_base(root_path, project_id)
    prerequisite = resolve_series_prerequisite(base, stage)
    scope = resolve_run_scope(base, stage) if stage in SERIES_AGENT_STAGES else {"mode": "initial", "priorEpisodeIds": [], "taskEpisodeIds": []}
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
    sources = resolve_stage_sources(
        base,
        stage,
        episode_id,
        prerequisite,
        scope["taskEpisodeIds"] if stage in SERIES_AGENT_STAGES else None,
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
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=locked_workspace,
            env=environment,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            limit=CODEX_EVENT_STREAM_LIMIT,
        )
        prompt = (directory / "prompt.md").read_text(encoding="utf-8")
        assert process.stdin is not None and process.stdout is not None
        process.stdin.write(prompt.encode("utf-8"))
        await process.stdin.drain()
        process.stdin.close()
        with (directory / "codex-events.jsonl").open("w", encoding="utf-8") as events:
            while line_bytes := await process.stdout.readline():
                line = line_bytes.decode("utf-8", errors="replace").rstrip()
                events.write(sanitize_sensitive_message(line) + "\n")
                thread_id = parse_thread_id(line)
                if thread_id:
                    record["codexThreadId"] = thread_id
                kind, message = compact_event(line)
                if kind == "error":
                    last_error_message = message
                add_event(record, kind, message)
                persist_run(directory, record)
        return_code = await process.wait()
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
        validation["status"] = "failed" if validation["errors"] else "passed"
        write_json(directory / "validation.json", validation)
        if validation["status"] == "passed" and stage in SERIES_AGENT_STAGES:
            write_json(directory / "candidate-output.json", candidate_output)
            blocking = unresolved_confirmation_conflicts(stage, candidate_output)
            if not blocking and stage != "series-art":
                formalized_at = utc_now()
                materialize_stage(base, stage, directory / "candidate-output.json", run_id, formalized_at)
                record.update({"reviewStatus": "confirmed", "reviewedAt": formalized_at})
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
        raise ValueError("只有场记顺场表支持逐条冲突裁决。")
    base = get_project_base(root_path, project_id)
    directory, record = load_run_record(base, stage, run_id)
    if record.get("status") != "completed":
        raise ValueError("场记分析完成后才能处理冲突。")
    if record.get("reviewStatus") == "confirmed":
        raise ValueError("正式顺场表已落盘；后续修正请建立修订 Run。")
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
        apply_at = str(row.get("applyAt") or "scene_start").strip()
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
                raise ValueError(f"{conflict_id} 必须选择状态生效场次。")
            if not resulting_state:
                raise ValueError(f"{conflict_id} 必须填写生效后的制作状态。")
            if apply_at not in {"scene_start", "scene_end"}:
                raise ValueError(f"{conflict_id} 的生效时点无效。")
        normalized.append({
            "conflictId": conflict_id,
            "conflictType": str(conflict.get("conflict_type") or ""),
            "decision": decision,
            "selectedTargetRef": selected_target,
            "effectiveSceneId": effective_scene,
            "resultingState": resulting_state,
            "applyAt": apply_at,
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
    add_event(record, "success", "阻断冲突已处理，正式顺场表已自动更新")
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
            details.append(f"自 {resolution['effectiveSceneId']} 生效")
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
    apply_at = str(resolution.get("applyAt") or "scene_start")
    if not effective_scene_id or not resulting_state or apply_at not in {"scene_start", "scene_end"}:
        raise ValueError(f"{conflict.get('conflict_id')} 的生效场次、时点或最终状态不完整。")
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
        raise ValueError(f"状态生效场次不存在：{effective_scene_id}")
    usage = find_scene_usage(effective_scene, target)
    if usage is None:
        raise ValueError(f"{effective_scene_id} 没有使用状态对象 {target}。")
    if apply_at == "scene_end":
        apply_end_of_scene_state(effective_scene, usage, target, resolution)
        return
    anchor = usage.setdefault("state_anchor", {"state_delta": {}, "evidence": []})
    anchor.setdefault("state_delta", {})["intrinsic_state"] = resulting_state
    anchor.setdefault("evidence", []).append({
        "source_type": "manual_revision",
        "source_ref": "artifacts/agent_runs/series-continuity/conflict-resolutions.json",
        "episode_id": effective_scene.get("episode_id"),
        "scene_id": effective_scene.get("scene_id"),
        "note": f"用户决定：{resolution['decision']}",
    })


def find_scene_usage(scene: dict[str, Any], asset_id: str) -> dict[str, Any] | None:
    if asset_id.startswith("SCENE-"):
        setting = scene.get("scene_setting")
        return setting if isinstance(setting, dict) and setting.get("asset_id") == asset_id else None
    key = "characters" if asset_id.startswith("CHAR-") else "props"
    return next((row for row in scene.get(key) or [] if row.get("asset_id") == asset_id), None)


def apply_end_of_scene_state(
    scene: dict[str, Any], usage: dict[str, Any], asset_id: str, resolution: dict[str, Any]
) -> None:
    state_events = [
        event for event in usage.get("events") or []
        if isinstance(event.get("state_delta"), dict) and "intrinsic_state" in event["state_delta"]
    ]
    if state_events:
        event = state_events[-1]
        event["state_delta"]["intrinsic_state"] = resolution["resultingState"]
        event["reason"] = f"人工裁决：{resolution['decision']}"
        return
    existing_ids = {
        str(event.get("event_id") or "")
        for row in [scene.get("scene_setting"), *(scene.get("characters") or []), *(scene.get("props") or [])]
        if isinstance(row, dict)
        for event in row.get("events") or []
    }
    number = 1
    while f"{scene['scene_id']}-E{number:03d}" in existing_ids:
        number += 1
    usage.setdefault("events", []).append({
        "event_id": f"{scene['scene_id']}-E{number:03d}",
        "after_script_order": int(scene.get("script_unit_count") or 1),
        "event_type": "state_change",
        "state_delta": {"intrinsic_state": resolution["resultingState"]},
        "reason": f"人工裁决：{resolution['decision']}",
        "evidence": [{
            "source_type": "manual_revision",
            "source_ref": "artifacts/agent_runs/series-continuity/conflict-resolutions.json",
            "episode_id": scene.get("episode_id"),
            "scene_id": scene.get("scene_id"),
            "note": f"人工裁决：{resolution['decision']}",
        }],
    })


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
                "events": prior.get("events") or [],
            }
            continue
        rows = scene["characters" if selected_kind == "characters" else "props"]
        existing = next((row for row in rows if row.get("asset_id") == asset_id), None)
        if existing:
            existing["version_id"] = selected_version
            continue
        rows.append({
            "asset_id": asset_id,
            "version_id": selected_version,
            "events": [],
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
) -> list[Path]:
    if stage in SERIES_AGENT_STAGES:
        return resolve_series_stage_sources(base, stage, task_episode_ids)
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
        "responsibilities": mode.get("responsibilities") or [],
        "inputs": mode.get("inputs") or [],
        "outputs": mode.get("outputs") or [],
        "boundaries": definition.get("boundaries") or mode.get("boundaries") or [],
        "shared_rules": definition.get("shared_rules") or [],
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
"""
    screenplay_execution_rules = stage == "series-screenplay"
    targeted_asset_revision = stage == "series-assets" and revision_mode in {"candidate_revision", "formal_revision"}
    episode_read_rule = (
        "调用 `get_series_manifest` 取得锁定项目参数与剧本索引，读取修订基线和正式前情；只在本次修订需要核对具体事实时使用 `search_series_text`，搜索不足再回读相关少量分集。"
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
本次输出必须使用增量候选 Schema。剧本分析需要输出当前完整全剧分析、只属于新增范围的分集梗概，以及覆盖当前全部分集的完整剧情篇章；资产与顺场阶段只提交新增范围的变更或场次。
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

## 岗位定义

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

不得读取 `project-direction`。不要提取具体资产，不写资产字段、资产版本规则、单项资产设计、篇章美术、镜头、表演、连续性或提示词。

本次要求：{instruction.strip() or '依据锁定全集剧本、正式剧本分析和项目视觉制式完成项目美术总指导。'}
{professional_task}

最终只输出符合 output schema 的 JSON。

## 岗位定义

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
3. 完成首次全量通读后，核验优先使用 `search_series_text` 定向搜索；只有搜索结果不足以判断时才用 `read_episode_batch` 回读少量相关分集。不得为一般核验再次全量回读。上下文较长时，以正式产物和当前锁定原文为准，不依赖猜测。
4. 只能使用 `series_context` 提供的白名单业务工具；不得使用终端、任意文件系统、网络、插件、个人 Skill、其他 MCP 或其他 Agent。
5. {('只输出剧本能够支持的当前故事理解；本阶段不输出待核问题、来源位置或新旧冲突比较。' if screenplay_execution_rules else '剧本事实、确定性推断和专业设计必须按契约区分；证据不足时进入待核问题，不得伪造身份、版本、场次或剧情事实。')}
6. {('剧本分析正文不附加来源路径或场次证明。' if screenplay_execution_rules else '剧本来源统一写 `artifacts/script_check/episodes/EPxx.txt`。既有正式分析、正式资产和顺场表使用工具返回的 sourceRef。')}
7. 运行覆盖和程序元数据由编排器根据锁定任务写入并核验，不要在输出中自报或复制。
8. 输出是本阶段工作结果；通过 Schema 和确定性业务校验后，程序会自动写入唯一正式产物。{('剧本分析不设置普通人工确认或语义门禁。' if screenplay_execution_rules else '只有多个合理答案会显著改变资产身份、版本、故事或视觉方向时才阻断并询问用户。')}
9. 最终只输出符合 output schema 的 JSON，不附加 Markdown 或解释。
10. 本次补充要求：{instruction.strip() or '没有额外要求，按正式契约完整执行并优先报告会影响后续生产的冲突。'}
{scene_manifest_rule}
{professional_task}
{revision_block}

## 本阶段正式 Skill 与字段契约

### 运行时岗位定义（{agent['path'].name} / {agent['modeName']}）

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
                errors.append("顺场候选的本次覆盖范围与 Run 锁定范围不一致。")
            if str(source_context.get("user_requirements") or "") != str(record.get("instruction") or ""):
                errors.append("顺场候选的用户要求与本次 Run 不一致。")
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


def validate_series_semantics(value: dict[str, Any], stage: str, workspace: Path | None, coverage: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not coverage.get("complete"):
        errors.extend(str(error) for error in coverage.get("errors") or ["运行时无法证明已完整读取锁定上下文。"])
    if workspace is None or not workspace.is_dir():
        return [*errors, "缺少用于业务语义校验的锁定工作区。"]

    scripts: dict[str, str] = {}
    scenes: dict[str, set[str]] = {}
    episode_dir = workspace / "artifacts" / "script_check" / "episodes"
    for path in episode_dir.glob("EP*.txt"):
        episode_id = path.stem.upper()
        text = path.read_text(encoding="utf-8", errors="replace")
        scripts[episode_id] = text
        scenes[episode_id] = set(re.findall(r"(?m)^\s*(\d+(?:[-.]\d+)+)\b", text))

    catalog: set[tuple[str, str, str]] = set()
    for kind in ("characters", "scenes", "props"):
        rows = read_json(workspace / "true_sources" / f"{kind}.json", [])
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            asset_id = str(row.get("asset_id") or row.get("id") or "")
            version_id = str(row.get("version_id") or row.get("id") or "")
            if asset_id and version_id:
                catalog.add((kind, asset_id, version_id))

    for path, evidence in iter_evidence(value):
        source_type = str(evidence.get("sourceType") or "")
        episode_id = str(evidence.get("episodeId") or "").upper()
        scene_id = str(evidence.get("sceneId") or "")
        evidence_type = str(evidence.get("evidenceType") or "")
        text = str(evidence.get("text") or "")
        if source_type == "screenplay":
            if episode_id not in scripts:
                errors.append(f"{path}.episodeId 引用了不存在的分集 {episode_id or '空值'}。")
                continue
            if scene_id and scenes.get(episode_id) and scene_id not in scenes[episode_id]:
                errors.append(f"{path}.sceneId 引用了不存在的场次 {episode_id}/{scene_id}。")
            if evidence_type == "exact" and text not in scripts[episode_id]:
                errors.append(f"{path}.text 不是 {episode_id} 剧本中的精确原文。")
            expected_refs = {episode_id, f"artifacts/script_check/episodes/{episode_id}.txt"}
            if str(evidence.get("sourceRef") or "") not in expected_refs:
                errors.append(f"{path}.sourceRef 与 screenplay 来源不一致。")
        elif episode_id or scene_id:
            errors.append(f"{path} 非剧本证据不得伪装成集或场定位。")
        if source_type == "asset-catalog" and evidence_type != "catalog":
            errors.append(f"{path}.evidenceType 对资产目录证据必须是 catalog。")
        if source_type == "asset-catalog" and not re.fullmatch(r"true_sources/(characters|scenes|props)\.json", str(evidence.get("sourceRef") or "")):
            errors.append(f"{path}.sourceRef 不是正式资产目录路径。")
        if source_type == "series-analysis" and evidence_type not in {"analysis", "paraphrase"}:
            errors.append(f"{path}.evidenceType 对既有分析必须是 analysis 或 paraphrase。")
        if source_type == "series-analysis" and not re.fullmatch(r"(?:artifacts/series/(screenplay-analysis|project-direction|project-art-direction|asset-catalog|continuity-sheet)\.json|asset_usage\.json|asset_states\.json)", str(evidence.get("sourceRef") or "")):
            errors.append(f"{path}.sourceRef 不是允许的全集分析来源。")

    if stage == "series-assets":
        proposed_assets = {
            (str(row.get("kind")), str(row.get("assetId")), str(row.get("versionId")))
            for row in value.get("assetDrafts") or []
            if row.get("operation") == "create"
        }
        assignment_document = read_json(workspace / "asset_usage.json", {})
        existing_assignments = {
            str(row.get("assignmentId") or "")
            for row in (assignment_document.get("assignments") or []) if isinstance(row, dict)
        } if isinstance(assignment_document, dict) else set()
        state_document = read_json(workspace / "asset_states.json", {})
        existing_events = {
            str(row.get("eventId") or "")
            for row in (state_document.get("events") or []) if isinstance(row, dict)
        } if isinstance(state_document, dict) else set()
        usage_keys: set[tuple[str, str, str, str, str]] = set()
        for index, row in enumerate(value.get("assetDrafts") or []):
            key = (str(row.get("kind")), str(row.get("assetId")), str(row.get("versionId")))
            operation = row.get("operation")
            if operation == "create" and key in catalog:
                errors.append(f"$.assetDrafts[{index}] 的 create 与已有资产版本重复。")
            if operation in {"update", "keep", "merge"} and key not in catalog:
                errors.append(f"$.assetDrafts[{index}] 的 {operation} 引用了不存在的资产版本。")
            if operation == "merge":
                target = (str(row.get("kind")), str(row.get("mergeTargetAssetId")), str(row.get("mergeTargetVersionId")))
                if target not in catalog or target == key:
                    errors.append(f"$.assetDrafts[{index}] 缺少有效且不同的合并目标。")
            elif row.get("mergeTargetAssetId") or row.get("mergeTargetVersionId"):
                errors.append(f"$.assetDrafts[{index}] 不是 merge 操作，不得填写合并目标。")
            if operation == "keep" and row.get("changes"):
                errors.append(f"$.assetDrafts[{index}] 的 keep 操作不得包含字段变更。")
            if operation in {"create", "update"} and not row.get("changes"):
                errors.append(f"$.assetDrafts[{index}] 的 {operation} 操作必须说明字段变更。")
        for index, row in enumerate(value.get("usageDrafts") or []):
            key = (str(row.get("episodeId")), str(row.get("sceneId")), str(row.get("kind")), str(row.get("assetId")), str(row.get("versionId")))
            if key in usage_keys:
                errors.append(f"$.usageDrafts[{index}] 与其他使用关系重复。")
            usage_keys.add(key)
            validate_relation_location(errors, f"$.usageDrafts[{index}]", row, scripts, scenes)
            asset_key = (str(row.get("kind")), str(row.get("assetId")), str(row.get("versionId")))
            if asset_key not in catalog | proposed_assets:
                errors.append(f"$.usageDrafts[{index}] 引用了不存在且未在本包新增的资产版本。")
            if row.get("operation") != "create" and not row.get("assignmentId"):
                errors.append(f"$.usageDrafts[{index}] 非 create 操作必须提供 assignmentId。")
            if row.get("operation") in {"update", "delete", "keep"} and row.get("assignmentId") not in existing_assignments:
                errors.append(f"$.usageDrafts[{index}] 引用了不存在的 assignmentId。")
        for index, row in enumerate(value.get("stateDrafts") or []):
            validate_relation_location(errors, f"$.stateDrafts[{index}]", row, scripts, scenes)
            asset_key = (str(row.get("kind")), str(row.get("assetId")), str(row.get("versionId")))
            if asset_key not in catalog | proposed_assets:
                errors.append(f"$.stateDrafts[{index}] 引用了不存在且未在本包新增的资产版本。")
            if not str(row.get("intrinsicState") or "").strip() and not str(row.get("relationState") or "").strip():
                errors.append(f"$.stateDrafts[{index}] 至少填写一种状态变化。")
            if int(row.get("sequence") or 0) < 0:
                errors.append(f"$.stateDrafts[{index}].sequence 不能小于 0。")
            if row.get("operation") != "create" and not row.get("eventId"):
                errors.append(f"$.stateDrafts[{index}] 非 create 操作必须提供 eventId。")
            if row.get("operation") in {"update", "delete", "keep"} and row.get("eventId") not in existing_events:
                errors.append(f"$.stateDrafts[{index}] 引用了不存在的 eventId。")
            source_quote = str(row.get("sourceQuote") or "")
            episode_id = str(row.get("episodeId") or "").upper()
            if source_quote and episode_id in scripts and source_quote not in scripts[episode_id]:
                errors.append(f"$.stateDrafts[{index}].sourceQuote 不是剧本中的精确原文。")
    return errors


def validate_relation_location(
    errors: list[str],
    path: str,
    row: dict[str, Any],
    scripts: dict[str, str],
    scenes: dict[str, set[str]],
) -> None:
    episode_id = str(row.get("episodeId") or "").upper()
    scene_id = str(row.get("sceneId") or "")
    if episode_id not in scripts:
        errors.append(f"{path}.episodeId 引用了不存在的分集。")
    elif scene_id and scenes.get(episode_id) and scene_id not in scenes[episode_id]:
        errors.append(f"{path}.sceneId 引用了不存在的场次 {episode_id}/{scene_id}。")


def iter_evidence(value: Any, path: str = "$"):
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}"
            if key == "evidence" and isinstance(child, list):
                for index, row in enumerate(child):
                    if isinstance(row, dict):
                        yield f"{child_path}[{index}]", row
            else:
                yield from iter_evidence(child, child_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from iter_evidence(child, f"{path}[{index}]")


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
    requires_episode_coverage = stage not in {"series-direction", "series-art"} and not (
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
        source = candidate.get("source_context")
        if isinstance(source, dict):
            source["current_coverage"] = expected_ids
            source["user_requirements"] = instruction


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


def candidate_target_mappings(candidate: dict[str, Any], stage: str) -> list[dict[str, Any]]:
    if stage == "series-assets":
        mappings: list[dict[str, Any]] = []
        for kind in ("characters", "scenes", "props"):
            count = sum(1 for row in candidate.get("assetDrafts") or [] if row.get("kind") == kind)
            if count:
                mappings.append({"target": f"true_sources/{kind}.json", "mode": "field-patch", "candidateCount": count})
        mappings.extend([
            {"target": "asset_usage.json/assignments", "mode": "relation-diff", "candidateCount": len(candidate.get("usageDrafts") or [])},
            {"target": "asset_states.json/events", "mode": "event-diff", "candidateCount": len(candidate.get("stateDrafts") or [])},
        ])
        return mappings
    if stage == "series-direction":
        return [{"target": "artifacts/series/project-direction.json", "mode": "replace", "candidateCount": 1}]
    story_field = "art_direction_analysis"
    return [
        {"target": f"story_map.json/{story_field}", "mode": "reviewed-text-compile", "candidateCount": len(candidate.get("principles") or [])},
        {"target": "chapter_summary/chapter_summary_*.json/production_context", "mode": "scoped-context-compile", "candidateCount": len(candidate.get("chapterGuidance") or [])},
    ]


async def codex_feature_names(executable: str, environment: dict[str, str] | None = None) -> set[str]:
    try:
        process = await asyncio.create_subprocess_exec(executable, "features", "list", env=environment, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=8)
        if process.returncode:
            return set()
        return {line.split()[0] for line in stdout.decode("utf-8", errors="replace").splitlines() if line.strip()}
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
        return "模型 Provider 认证失败，请检查本机 Codex 配置中的 Base URL 与 Key。"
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
) -> tuple[Path, dict[str, str], dict[str, Any]]:
    provider_profile = load_host_provider_profile()
    isolated_home = Path(tempfile.mkdtemp(prefix="storyboard-codex-home-"))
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
        environment[env_key] = os.environ[env_key]
    return isolated_home, environment, provider_profile


def load_host_provider_profile() -> dict[str, Any]:
    host_codex_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve()
    config_path = host_codex_home / "config.toml"
    if not config_path.is_file():
        raise RuntimeError("未找到本机 Codex Provider 配置。")
    try:
        config = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise RuntimeError(f"本机 Codex Provider 配置无法读取：{exc}") from exc

    provider_name = str(config.get("model_provider") or "").strip()
    providers = config.get("model_providers")
    provider_source = providers.get(provider_name) if isinstance(providers, dict) else None
    if not provider_name or not isinstance(provider_source, dict):
        raise RuntimeError("本机 Codex 未配置可供 App 使用的自定义模型 Provider。")
    provider = {key: provider_source[key] for key in PROVIDER_KEYS if key in provider_source}
    env_key = str(provider.get("env_key") or "").strip()
    if bool(provider.get("requires_openai_auth")) and not env_key:
        raise RuntimeError("App 隔离运行不共享 Codex 登录态；请为 Provider 配置独立环境变量 Key。")
    if not env_key or not os.environ.get(env_key):
        raise RuntimeError(f"Provider 环境变量 {env_key or '(未配置)'} 不存在。")
    return {
        "providerName": provider_name,
        "provider": provider,
        "model": str(config.get("model") or "").strip(),
        "reasoningEffort": str(config.get("model_reasoning_effort") or "").strip(),
    }


def write_minimal_codex_config(path: Path, profile: dict[str, Any], series_tool: dict[str, str] | None = None) -> None:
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
