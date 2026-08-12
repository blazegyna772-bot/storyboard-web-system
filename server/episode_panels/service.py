from __future__ import annotations

import hashlib
import json
import asyncio
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from server.assets.service import get_project_base
from server.episode_context.service import read_episode_context_text_for_workflow
from server.script_check.service import read_checked_episode_texts
from server.storage.json_io import read_json, write_json
from server.story_workflow.service import split_episode_scenes
from server.story_workflow.service import extract_response_content, parse_json_text
from server.llm.models import ChatMessage, LlmChatRequest
from server.llm.service import call_llm
from server.rulepacks.service import read_active_prompt_by_path


SCHEMA_VERSION = "episode-panels/v1"
GENERATION_PACKAGE_SCHEMA = "generation-packages/v1"
PANEL_PROMPT_PATH = "panel_prompt_compilation/prompt.md"


def read_episode_panels_slice(root_path: Path, project_id: str, episode_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    path = episode_panels_path(base, episode_id)
    document = read_json(path, {})
    blockers: list[str] = []
    current_digest = ""
    try:
        source = panel_source_payload(base, episode_id)
        current_digest = digest_payload(source)
    except ValueError as exc:
        blockers.append(str(exc))
    saved_digest = str(document.get("sourceDigest") or "") if isinstance(document, dict) else ""
    return {
        "schemaVersion": 1,
        "episodeId": episode_id,
        "document": document if isinstance(document, dict) and document.get("episodeId") == episode_id else None,
        "status": {
            "exists": bool(document),
            "stale": bool(document) and (not current_digest or current_digest != saved_digest),
            "canCompile": not blockers,
            "blockers": blockers,
            "compiledAt": str(document.get("compiledAt") or "") if isinstance(document, dict) else "",
        },
    }


def compile_episode_panels(root_path: Path, project_id: str, episode_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    source = panel_source_payload(base, episode_id)
    source_digest = digest_payload(source)
    existing = read_json(episode_panels_path(base, episode_id), {})
    upstream_changed = bool(existing) and str(existing.get("sourceDigest") or "") != source_digest
    existing_panels = existing.get("panels", []) if isinstance(existing, dict) and isinstance(existing.get("panels"), list) else []
    existing_by_id = {
        str(panel.get("panelId") or ""): panel
        for panel in existing_panels if isinstance(panel, dict)
    }
    panels: list[dict[str, Any]] = []
    sequence = 0
    for scene in source["scenes"]:
        prompt_by_block = {
            str(item.get("block_id") or ""): item
            for item in scene.get("videoPrompts", []) if isinstance(item, dict)
        }
        for block_index, block in enumerate(scene["videoBlocks"], start=1):
            sequence += 1
            block_id = str(block.get("block_id") or f"VB{block_index:03d}")
            panel_id = f"{episode_id}-{scene['sceneId']}-{block_id}"
            paperwork = str(block.get("source_text") or "").strip()
            previous = existing_by_id.get(panel_id, {})
            preserve = bool(previous) and str(previous.get("sourcePaperwork") or previous.get("paperwork") or "").strip() == paperwork
            preserve_prompts = preserve and not upstream_changed
            flow = block.get("flow_overrides") if isinstance(block.get("flow_overrides"), dict) else {}
            prompt_item = prompt_by_block.get(block_id, {})
            flow_asset_refs = flow.get("asset_refs") if isinstance(flow.get("asset_refs"), list) else []
            panels.append({
                "panelId": panel_id,
                "sequence": sequence,
                "sceneId": scene["sceneId"],
                "sourceSceneId": scene.get("sourceSceneId") or scene["sceneId"],
                "sourceBlockId": block_id,
                "sourcePaperwork": paperwork,
                "paperwork": str(previous.get("paperwork") or paperwork) if preserve else paperwork,
                "estimatedSeconds": int(block.get("estimated_seconds") or 1),
                "endState": str(block.get("end_state") or ""),
                "flowOverrides": flow,
                "assetRefMode": str(previous.get("assetRefMode") or "manual") if preserve and previous.get("assetRefMode") in {"auto", "manual"} else ("manual" if flow_asset_refs else "auto"),
                "assetRefs": previous.get("assetRefs") if preserve and isinstance(previous.get("assetRefs"), list) else flow_asset_refs,
                "storyboardText": str(previous.get("storyboardText") or "") if preserve_prompts else "",
                "imagePrompt": str(previous.get("imagePrompt") or "") if preserve_prompts else "",
                "videoPrompt": str(previous.get("videoPrompt") or prompt_item.get("prompt") or "") if preserve_prompts else (str(prompt_item.get("prompt") or "") if not previous else ""),
                "notes": str(previous.get("notes") or "") if preserve else "",
                "media": previous.get("media") if preserve and isinstance(previous.get("media"), dict) else {"images": [], "videos": [], "audio": []},
            })
    document = {
        "schemaVersion": SCHEMA_VERSION,
        "projectId": project_id,
        "episodeId": episode_id,
        "compiledAt": utc_now(),
        "updatedAt": utc_now(),
        "sourceDigest": source_digest,
        "panels": panels,
    }
    validate_panel_document(document)
    write_json(episode_panels_path(base, episode_id), document)
    return document


def save_episode_panels(root_path: Path, project_id: str, episode_id: str, panels: list[dict[str, Any]]) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    current = read_json(episode_panels_path(base, episode_id), {})
    if not isinstance(current, dict) or not current:
        raise ValueError("请先从已确认的分块规划编译本集 panel。")
    document = {**current, "updatedAt": utc_now(), "panels": panels}
    validate_panel_document(document)
    write_json(episode_panels_path(base, episode_id), document)
    return document


async def generate_panel_prompts(
    root_path: Path,
    project_id: str,
    episode_id: str,
    panel_ids: list[str],
    feedback_by_panel: dict[str, str] | None = None,
) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    panel_slice = read_episode_panels_slice(root_path, project_id, episode_id)
    document = panel_slice.get("document")
    if not isinstance(document, dict) or not document:
        raise ValueError("请先编译本集 panel。")
    if panel_slice["status"]["stale"]:
        raise ValueError("panel 上游已经变化，请先重新编译本集 panel。")
    selected_ids = set(panel_ids or [str(panel.get("panelId") or "") for panel in document.get("panels", []) if isinstance(panel, dict)])
    if not selected_ids:
        raise ValueError("没有可推理的 panel。")
    prompt_template, prompt_version_id = read_active_prompt_by_path(PANEL_PROMPT_PATH)
    episode_context = read_json(base / "artifacts" / "episode_context" / f"{episode_id}.json", {})
    asset_snapshot = read_json(base / "artifacts" / "episode_assets" / f"{episode_id}.json", {})
    panels = [dict(panel) for panel in document.get("panels", []) if isinstance(panel, dict)]
    index_by_id = {str(panel.get("panelId") or ""): index for index, panel in enumerate(panels)}
    unknown = [panel_id for panel_id in selected_ids if panel_id not in index_by_id]
    if unknown:
        raise ValueError(f"panel 不存在：{', '.join(sorted(unknown))}")
    feedback = feedback_by_panel or {}
    semaphore = asyncio.Semaphore(3)

    async def run_one(panel_id: str) -> tuple[str, dict[str, str]]:
        index = index_by_id[panel_id]
        panel = panels[index]
        previous = panels[index - 1] if index > 0 else {}
        variables = {
            "本集正式上下文": str(episode_context.get("storyContextText") or ""),
            "当前Panel": json.dumps(panel_prompt_input(panel), ensure_ascii=False, indent=2),
            "当前Panel正式资产": json.dumps(panel_assets(panel, asset_snapshot), ensure_ascii=False, indent=2),
            "上一Panel结束信息": json.dumps(previous_panel_context(previous), ensure_ascii=False, indent=2) if previous else "无",
            "用户补充要求": str(feedback.get(panel_id) or "无"),
        }
        system_prompt = render_prompt(prompt_template, variables)
        async with semaphore:
            response = await call_llm(LlmChatRequest(
                stageId="panel-prompt-compilation",
                label=f"{episode_id} {panel_id} 故事板与提示词推理",
                promptId=prompt_version_id,
                jsonMode=True,
                messages=[
                    ChatMessage(role="system", content=system_prompt),
                    ChatMessage(role="user", content=f"请编译 {panel_id}，只输出规定 JSON。"),
                ],
            ))
        parsed = parse_json_text(extract_response_content(response))
        return panel_id, normalize_panel_prompt_output(parsed)

    results = await asyncio.gather(*(run_one(panel_id) for panel_id in selected_ids))
    now = utc_now()
    for panel_id, output in results:
        index = index_by_id[panel_id]
        panels[index] = {
            **panels[index],
            "storyboardText": output["storyboard_text"],
            "imagePrompt": output["image_prompt"],
            "videoPrompt": output["video_prompt"],
            "promptRun": {"updatedAt": now, "promptVersionId": prompt_version_id, "source": "llm"},
        }
    updated = {**document, "updatedAt": now, "panels": panels}
    validate_panel_document(updated)
    write_json(episode_panels_path(base, episode_id), updated)
    return updated


def compile_generation_packages(root_path: Path, project_id: str, episode_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    panel_slice = read_episode_panels_slice(root_path, project_id, episode_id)
    document = panel_slice.get("document")
    if not isinstance(document, dict) or not document:
        raise ValueError("请先编译本集 panel。")
    if panel_slice["status"]["stale"]:
        raise ValueError("panel 上游已经变化，请先重新编译本集 panel。")
    asset_snapshot = read_json(base / "artifacts" / "episode_assets" / f"{episode_id}.json", {})
    items: list[dict[str, Any]] = []
    missing: list[str] = []
    for panel in document.get("panels", []):
        if not isinstance(panel, dict):
            continue
        panel_id = str(panel.get("panelId") or "")
        if not all(str(panel.get(key) or "").strip() for key in ("storyboardText", "imagePrompt", "videoPrompt")):
            missing.append(panel_id)
            continue
        items.append({
            "panelId": panel_id,
            "sequence": panel.get("sequence"),
            "sceneId": panel.get("sceneId"),
            "sourceSceneId": panel.get("sourceSceneId"),
            "durationSeconds": panel.get("estimatedSeconds"),
            "assetRefs": panel_assets(panel, asset_snapshot),
            "paperwork": panel.get("paperwork"),
            "storyboardText": panel.get("storyboardText"),
            "imagePrompt": panel.get("imagePrompt"),
            "videoPrompt": panel.get("videoPrompt"),
        })
    if missing:
        raise ValueError(f"以下 panel 尚未同时具备故事板、图片提示词和视频提示词：{', '.join(missing)}")
    package = {
        "schemaVersion": GENERATION_PACKAGE_SCHEMA,
        "projectId": project_id,
        "episodeId": episode_id,
        "compiledAt": utc_now(),
        "panelSourceDigest": document.get("sourceDigest", ""),
        "items": items,
    }
    write_json(base / "artifacts" / "generation_packages" / f"{episode_id}.json", package)
    return package


def normalize_panel_prompt_output(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ValueError("panel 提示词推理没有返回 JSON 对象。")
    output = {
        "storyboard_text": str(value.get("storyboard_text") or "").strip(),
        "image_prompt": str(value.get("image_prompt") or "").strip(),
        "video_prompt": str(value.get("video_prompt") or "").strip(),
    }
    missing = [key for key, item in output.items() if not item]
    if missing:
        raise ValueError(f"panel 提示词推理缺少字段：{', '.join(missing)}")
    return output


def panel_prompt_input(panel: dict[str, Any]) -> dict[str, Any]:
    return {
        "panel_id": panel.get("panelId"),
        "scene_id": panel.get("sceneId"),
        "source_scene_id": panel.get("sourceSceneId"),
        "duration_seconds": panel.get("estimatedSeconds"),
        "paperwork": panel.get("paperwork"),
        "end_state": panel.get("endState"),
        "flow_overrides": panel.get("flowOverrides") or {},
        "existing_storyboard": panel.get("storyboardText") or "",
        "existing_image_prompt": panel.get("imagePrompt") or "",
        "existing_video_prompt": panel.get("videoPrompt") or "",
    }


def previous_panel_context(panel: dict[str, Any]) -> dict[str, Any]:
    return {
        "panel_id": panel.get("panelId"),
        "end_state": panel.get("endState"),
        "storyboard_text": panel.get("storyboardText"),
        "video_prompt": panel.get("videoPrompt"),
    }


def panel_assets(panel: dict[str, Any], asset_snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    explicit_refs = panel.get("assetRefs") if isinstance(panel.get("assetRefs"), list) else []
    explicit_mode = str(panel.get("assetRefMode") or "") == "manual" or bool(explicit_refs)
    scene_id = str(panel.get("sourceSceneId") or panel.get("sceneId") or "")
    rows: list[dict[str, Any]] = []
    assets = asset_snapshot.get("assets") if isinstance(asset_snapshot.get("assets"), dict) else {}
    for kind in ("characters", "scenes", "props"):
        for asset in assets.get(kind, []) if isinstance(assets.get(kind), list) else []:
            if not isinstance(asset, dict):
                continue
            scopes = asset.get("scopes") if isinstance(asset.get("scopes"), list) else []
            if explicit_mode and not any(panel_asset_ref_matches(ref, kind, asset) for ref in explicit_refs if isinstance(ref, dict)):
                continue
            if not explicit_mode and scopes and scene_id not in scopes:
                continue
            rows.append({
                "kind": kind,
                "assetId": asset.get("assetId"),
                "versionId": asset.get("versionId"),
                "name": asset.get("displayName") or asset.get("name"),
                "description": asset.get("description"),
                "referenceImage": asset.get("referenceImage"),
                "initialState": asset.get("initialState"),
                "stateEvents": asset.get("stateEvents"),
            })
    return rows


def panel_asset_ref_matches(ref: dict[str, Any], kind: str, asset: dict[str, Any]) -> bool:
    ref_kind = str(ref.get("kind") or "")
    if ref_kind and ref_kind != kind:
        return False
    ref_asset = str(ref.get("asset_id") or ref.get("assetId") or ref.get("id") or ref.get("display_name") or ref.get("displayName") or "")
    identity_values = {str(asset.get(key) or "") for key in ("assetId", "versionId", "name", "displayName")}
    if not ref_asset or ref_asset not in identity_values:
        return False
    ref_version = str(ref.get("version_id") or ref.get("versionId") or "")
    return not ref_version or ref_version == str(asset.get("versionId") or "")


def render_prompt(template: str, variables: dict[str, str]) -> str:
    result = template
    for key, value in variables.items():
        result = result.replace("{{" + key + "}}", value)
    return result


def panel_source_payload(base: Path, episode_id: str) -> dict[str, Any]:
    episodes = read_checked_episode_texts(base)
    episode = next((row for row in episodes if str(row.get("episodeId") or "") == episode_id), None)
    if not episode:
        raise ValueError(f"本集不存在或尚未形成正式剧本：{episode_id}")
    read_episode_context_text_for_workflow(base, episode_id, str(episode.get("text") or ""))
    workflow = base / "artifacts" / "story_workflow"
    scenes: list[dict[str, Any]] = []
    for scene in split_episode_scenes(str(episode.get("text") or "")):
        scene_id = str(scene.get("sceneId") or "SC01")
        stem = f"{episode_id}_{scene_id}"
        output = read_json(workflow / "storyboard_design" / f"{stem}.json", {})
        meta = read_json(workflow / "storyboard_design" / f"{stem}.meta.json", {})
        if not isinstance(output, dict) or not output.get("video_blocks"):
            raise ValueError(f"{episode_id}/{scene_id} 尚未生成分块规划。")
        if not isinstance(meta, dict) or meta.get("reviewStatus") != "confirmed":
            raise ValueError(f"{episode_id}/{scene_id} 的分块规划尚未人工确认。")
        prompt_output = read_json(workflow / "video_prompt" / f"{stem}.json", {})
        prompt_meta = read_json(workflow / "video_prompt" / f"{stem}.meta.json", {})
        video_prompts = []
        if isinstance(prompt_output, dict) and isinstance(prompt_meta, dict) and prompt_meta.get("reviewStatus") == "confirmed":
            video_prompts = prompt_output.get("video_prompts") if isinstance(prompt_output.get("video_prompts"), list) else []
        scenes.append({
            "sceneId": scene_id,
            "sourceSceneId": source_scene_id(str(scene.get("title") or ""), scene_id),
            "storyboardUpdatedAt": meta.get("updatedAt", ""),
            "storyboardConfirmedAt": meta.get("confirmedAt", ""),
            "videoPromptUpdatedAt": prompt_meta.get("updatedAt", "") if video_prompts else "",
            "videoPromptConfirmedAt": prompt_meta.get("confirmedAt", "") if video_prompts else "",
            "videoBlocks": output["video_blocks"],
            "videoPrompts": video_prompts,
        })
    context = read_json(base / "artifacts" / "episode_context" / f"{episode_id}.json", {})
    asset_snapshot = read_json(base / "artifacts" / "episode_assets" / f"{episode_id}.json", {})
    return {
        "episodeId": episode_id,
        "scriptDigest": hashlib.sha256(str(episode.get("text") or "").encode("utf-8")).hexdigest(),
        "episodeContextDigest": context.get("sourceDigest", "") if isinstance(context, dict) else "",
        "episodeAssetDigest": asset_snapshot.get("sourceDigest", "") if isinstance(asset_snapshot, dict) else "",
        "scenes": scenes,
    }


def validate_panel_document(document: dict[str, Any]) -> None:
    panels = document.get("panels")
    if not isinstance(panels, list):
        raise ValueError("panel 文档缺少 panels 数组。")
    seen: set[str] = set()
    for index, panel in enumerate(panels, start=1):
        if not isinstance(panel, dict):
            raise ValueError(f"第 {index} 个 panel 不是有效对象。")
        panel_id = str(panel.get("panelId") or "").strip()
        if not panel_id or panel_id in seen:
            raise ValueError(f"第 {index} 个 panel 编号为空或重复。")
        seen.add(panel_id)
        if not str(panel.get("paperwork") or "").strip():
            raise ValueError(f"{panel_id} 缺少分镜文案 paperwork。")
        if str(panel.get("assetRefMode") or "auto") not in {"auto", "manual"}:
            raise ValueError(f"{panel_id} 的资产引用模式无效。")
        try:
            seconds = int(panel.get("estimatedSeconds") or 0)
        except (TypeError, ValueError):
            seconds = 0
        if not 1 <= seconds <= 15:
            raise ValueError(f"{panel_id} 时长必须在 1-15 秒之间。")


def episode_panels_path(base: Path, episode_id: str) -> Path:
    return base / "artifacts" / "episode_panels" / f"{episode_id}.json"


def source_scene_id(title: str, fallback: str) -> str:
    match = re.match(r"^\s*([0-9０-９]+)\s*[-－—]\s*([0-9０-９]+)", title)
    if not match:
        return fallback
    translation = str.maketrans("０１２３４５６７８９", "0123456789")
    return f"{match.group(1).translate(translation)}-{match.group(2).translate(translation)}"


def digest_payload(value: Any) -> str:
    stable = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(stable.encode("utf-8")).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
