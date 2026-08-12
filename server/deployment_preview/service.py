from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from server.projects.service import project_dir, read_project, require_active_root
from server.script_check.service import read_checked_episode_texts
from server.storage.json_io import read_json


WORKFLOW_DIR = Path("artifacts") / "story_workflow"
ASSET_KINDS = ("characters", "scenes", "props")


def build_project_deployment_preview(project_id: str) -> dict[str, Any]:
    root = require_active_root()
    project = read_project(root, project_id, include_script=False)
    base = project_dir(root, project)
    preview = build_deployment_preview_from_base(base, project_id, project.name)
    preview["project"]["folderName"] = project.folderName or project.name
    return preview


def build_deployment_preview_from_base(base: Path, project_id: str, project_name: str) -> dict[str, Any]:
    episodes = read_checked_episode_texts(base)
    workflow_base = base / WORKFLOW_DIR
    story_map = as_dict(read_json(workflow_base / "story_map.json", {}))
    asset_rows = {
        kind: as_list(read_json(base / "true_sources" / f"{kind}.json", []))
        for kind in ASSET_KINDS
    }
    compiled = [
        compile_episode_preview(base, workflow_base, episode, story_map, asset_rows)
        for episode in episodes
    ]
    return {
        "version": 1,
        "mode": "preview_only",
        "project": {"projectId": project_id, "name": project_name},
        "globalAssetCounts": {kind: len(rows) for kind, rows in asset_rows.items()},
        "episodes": compiled,
    }


def compile_episode_preview(
    base: Path,
    workflow_base: Path,
    episode: dict[str, str],
    story_map: dict[str, Any],
    asset_rows: dict[str, list[Any]],
) -> dict[str, Any]:
    episode_id = episode["episodeId"]
    chapter_ref = find_story_chapter(story_map, episode_id)
    chapter_context = read_episode_chapter_context(workflow_base, episode_id)
    episode_summary = as_dict(read_json(workflow_base / "episode_summary" / f"{episode_id}.json", {}))
    formal_context = as_dict(read_json(base / "artifacts" / "episode_context" / f"{episode_id}.json", {}))
    generation_package = as_dict(read_json(base / "artifacts" / "generation_packages" / f"{episode_id}.json", {}))
    panels = compile_generation_package_panels(generation_package, episode_id) or compile_panel_candidates(workflow_base, episode_id)
    asset_refs = collect_asset_refs(panels)
    formal_asset_snapshot = as_dict(read_json(base / "artifacts" / "episode_assets" / f"{episode_id}.json", {}))
    episode_assets = deployment_assets_from_snapshot(formal_asset_snapshot) or {
        kind: select_referenced_assets(rows, asset_refs)
        for kind, rows in asset_rows.items()
    }
    story_plot = text(formal_context.get("storyContextText")) or compile_story_plot(episode, story_map, chapter_ref, chapter_context, episode_summary)
    chapter_plot = compile_chapter_plot(episode_id, chapter_ref, chapter_context, episode_summary)
    chapters = []
    if panels:
        chapters.append({
            "title": "本集生产上下文",
            "start": 1,
            "end": len(panels),
            "plot": chapter_plot,
            "strategy": "whole_episode_preview",
            "confirmed": bool(formal_context),
        })

    blockers: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    if not story_map and not formal_context:
        blockers.append(issue("story_map_missing", "尚未完成全剧生产定位，无法编译全集视角的故事情节。"))
    if (not chapter_ref or not chapter_context) and not formal_context:
        warnings.append(issue("chapter_context_missing", "当前集缺少完整章节生产上下文，预览只包含现有全集与单集产物。"))
    if not panels:
        blockers.append(issue("panels_missing", "当前集尚未形成生成组/panel 候选，无法确定字字章节范围。"))
    if panels and not asset_refs:
        warnings.append(issue("asset_usage_missing", "当前 panel 尚未形成资产引用，不能确定本集资产部署范围。"))
    if not episode_summary and not formal_context:
        warnings.append(issue("episode_summary_missing", "当前集尚未形成单集概要，故事情节中不包含局部剧情总结。"))

    return {
        "episodeId": episode_id,
        "title": episode.get("title") or episode_id,
        "status": "blocked" if blockers else "review" if warnings else "ready",
        "source": {
            "path": f"artifacts/script_check/episodes/{episode_id}.txt",
            "characterCount": len(episode.get("text") or ""),
        },
        "storyPlot": {
            "content": story_plot,
            "sources": [f"artifacts/episode_context/{episode_id}.json"] if formal_context else story_plot_sources(episode_id, chapter_context, episode_summary),
            "confirmed": bool(formal_context),
        },
        "chapters": chapters,
        "assets": episode_assets,
        "panels": panels,
        "readiness": {
            "contextReady": bool(story_map or formal_context),
            "chapterRangeReady": bool(panels),
            "assetBindingReady": bool(asset_refs),
            "completeImagePromptCount": sum(bool(panel.get("imagePrompt")) for panel in panels),
            "completeVideoPromptCount": sum(bool(panel.get("videoPrompt")) for panel in panels),
            "promptMode": "app_or_typetale",
        },
        "delivery": compile_delivery_summary(base, episode_id),
        "blockers": blockers,
        "warnings": warnings,
    }


def compile_generation_package_panels(package: dict[str, Any], episode_id: str) -> list[dict[str, Any]]:
    panels: list[dict[str, Any]] = []
    for item in as_list(package.get("items")):
        row = as_dict(item)
        panel_id = text(row.get("panelId"))
        if not panel_id:
            continue
        refs = []
        for raw_ref in as_list(row.get("assetRefs")):
            ref = as_dict(raw_ref)
            refs.append({
                "assetId": text(ref.get("assetId")),
                "versionId": text(ref.get("versionId")),
                "name": text(ref.get("name")),
                "type": text(ref.get("kind")),
            })
        panels.append({
            "panelKey": panel_id,
            "panelIndex": integer(row.get("sequence")) or len(panels) + 1,
            "sceneId": text(row.get("sourceSceneId") or row.get("sceneId")),
            "blockId": panel_id.rsplit("-", 1)[-1],
            "durationSeconds": integer(row.get("durationSeconds")),
            "paperwork": text(row.get("paperwork")),
            "endState": "",
            "assetRefs": refs,
            "imagePrompt": text(row.get("imagePrompt")),
            "videoPrompt": text(row.get("videoPrompt")),
            "source": f"artifacts/generation_packages/{episode_id}.json",
        })
    return panels


def deployment_assets_from_snapshot(snapshot: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    raw_assets = as_dict(snapshot.get("assets"))
    if not raw_assets:
        return {}
    result: dict[str, list[dict[str, Any]]] = {}
    for kind in ASSET_KINDS:
        result[kind] = [{
            "assetId": text(row.get("assetId")),
            "versionId": text(row.get("versionId")),
            "name": text(row.get("displayName") or row.get("name")),
            "versionName": text(row.get("versionName")),
            "description": text(row.get("description")),
            "selectedImage": text(row.get("referenceImage")),
            "status": text(row.get("status")),
        } for item in as_list(raw_assets.get(kind)) if (row := as_dict(item))]
    return result


def compile_delivery_summary(base: Path, episode_id: str) -> dict[str, Any]:
    manifest = as_dict(read_json(base / "artifacts" / "delivery" / f"{episode_id}.edit-manifest.json", {}))
    tracks = []
    for item in as_list(manifest.get("videoTracks")):
        track = as_dict(item)
        tracks.append({
            "trackIndex": integer(track.get("trackIndex")) or 0,
            "name": text(track.get("name")),
            "segments": [{
                "panelId": text(segment.get("panelId")),
                "versionIndex": integer(segment.get("versionIndex")) or 0,
                "label": text(segment.get("label")),
                "note": text(segment.get("note")),
                "targetStartUs": integer(segment.get("targetStartUs")) or 0,
                "targetDurationUs": integer(segment.get("targetDurationUs")) or 0,
            } for raw_segment in as_list(track.get("segments")) if (segment := as_dict(raw_segment))],
        })
    return {
        "compiled": bool(manifest),
        "timelineDurationUs": integer(manifest.get("timelineDurationUs")) or 0,
        "videoTrackCount": len(tracks),
        "videoSegmentCount": sum(len(track["segments"]) for track in tracks),
        "videoTracks": tracks,
        "voiceTrackCount": len(as_list(manifest.get("voiceTracks"))),
        "bgmCount": len(as_list(manifest.get("bgmTracks"))),
        "externalAudioCount": len(as_list(manifest.get("externalAudioTracks"))),
        "externalSubtitleCount": len(as_list(manifest.get("externalSubtitles"))),
        "warnings": [text(item) for item in as_list(manifest.get("warnings")) if text(item)],
    }


def compile_panel_candidates(workflow_base: Path, episode_id: str) -> list[dict[str, Any]]:
    design_dir = workflow_base / "storyboard_design"
    prompt_dir = workflow_base / "video_prompt"
    prompt_by_block: dict[str, dict[str, Any]] = {}
    for path in sorted(prompt_dir.glob(f"{episode_id}_*.json")) if prompt_dir.exists() else []:
        if path.name.endswith(".meta.json"):
            continue
        for item in as_list(as_dict(read_json(path, {})).get("video_prompts")):
            record = as_dict(item)
            block_id = text(record.get("block_id"))
            if block_id:
                prompt_by_block[block_id] = record

    panels: list[dict[str, Any]] = []
    for path in sorted(design_dir.glob(f"{episode_id}_*.json")) if design_dir.exists() else []:
        if path.name.endswith(".meta.json"):
            continue
        output = as_dict(read_json(path, {}))
        scene_id = text(output.get("scene_id")) or scene_id_from_filename(path.stem, episode_id)
        for item in as_list(output.get("video_blocks")):
            block = as_dict(item)
            block_id = text(block.get("block_id"))
            if not block_id:
                continue
            prompt = prompt_by_block.get(block_id, {})
            flow = as_dict(block.get("flow_overrides"))
            asset_refs = normalize_asset_refs(flow.get("asset_refs") or prompt.get("asset_refs"))
            panels.append({
                "panelKey": f"{episode_id}:{scene_id}:{block_id}",
                "panelIndex": len(panels) + 1,
                "sceneId": scene_id,
                "blockId": block_id,
                "durationSeconds": integer(block.get("estimated_seconds")),
                "paperwork": text(block.get("source_text")),
                "endState": text(block.get("end_state")),
                "assetRefs": asset_refs,
                "imagePrompt": text(block.get("image_prompt") or prompt.get("image_prompt")),
                "videoPrompt": text(prompt.get("prompt") or block.get("video_prompt")),
                "source": str(path.relative_to(workflow_base.parent.parent)).replace("\\", "/"),
            })
    return panels


def compile_story_plot(
    episode: dict[str, str],
    story_map: dict[str, Any],
    chapter_ref: dict[str, Any],
    chapter_context: dict[str, Any],
    episode_summary: dict[str, Any],
) -> str:
    sections = [f"【本集】\n{episode.get('title') or episode['episodeId']}"]
    add_section(sections, "全剧叙事定位", story_map.get("series_narrative"))
    add_section(sections, "导演要求", story_map.get("director_direction_analysis"))
    add_section(sections, "美术要求", story_map.get("art_direction_analysis"))
    add_section(sections, "风格包指导", story_map.get("style_pack_guidance"))
    if chapter_ref:
        add_section(sections, "本集所属生产章节", "\n".join(filter(None, [
            text(chapter_ref.get("chapter_note")),
            text(chapter_ref.get("visual_note")),
        ])))
    scoped = scoped_context_lines(chapter_context, episode["episodeId"])
    add_section(sections, "本集必须继承的全集约束", "\n".join(scoped))
    add_section(sections, "本集局部概要", render_mapping_text(episode_summary))
    return "\n\n".join(section for section in sections if section.strip())


def compile_chapter_plot(
    episode_id: str,
    chapter_ref: dict[str, Any],
    chapter_context: dict[str, Any],
    episode_summary: dict[str, Any],
) -> str:
    sections: list[str] = []
    if chapter_ref:
        add_section(sections, "生产章节", "\n".join(filter(None, [
            text(chapter_ref.get("chapter_note")),
            text(chapter_ref.get("visual_note")),
        ])))
    add_section(sections, "共享生产约束", "\n".join(scoped_context_lines(chapter_context, episode_id)))
    add_section(sections, "本集概要", render_mapping_text(episode_summary))
    return "\n\n".join(sections) or "尚未形成可部署的章节生产约束。"


def find_story_chapter(story_map: dict[str, Any], episode_id: str) -> dict[str, Any]:
    for item in as_list(story_map.get("chapter_map")):
        chapter = as_dict(item)
        if episode_in_scope(episode_id, text(chapter.get("episode_range"))):
            return chapter
    return {}


def read_episode_chapter_context(workflow_base: Path, episode_id: str) -> dict[str, Any]:
    directory = workflow_base / "chapter_summary"
    for path in sorted(directory.glob("chapter_summary_*.json")) if directory.exists() else []:
        if path.name.endswith(".meta.json"):
            continue
        output = as_dict(read_json(path, {}))
        if episode_in_scope(episode_id, text(output.get("episode_range"))):
            return output
    return {}


def scoped_context_lines(context: dict[str, Any], episode_id: str) -> list[str]:
    lines: list[str] = []
    for item in as_list(context.get("production_context")):
        record = as_dict(item)
        if episode_id and not episode_in_scope(episode_id, text(record.get("scope"))):
            continue
        target = text(record.get("target"))
        note = text(record.get("note"))
        if note:
            lines.append(f"- {target}：{note}" if target else f"- {note}")
    return lines


def select_referenced_assets(rows: list[Any], refs: list[dict[str, str]]) -> list[dict[str, Any]]:
    ref_ids = {value for ref in refs for value in (ref.get("assetId"), ref.get("versionId")) if value}
    ref_names = {ref.get("name") for ref in refs if ref.get("name")}
    selected: list[dict[str, Any]] = []
    for item in rows:
        row = as_dict(item)
        asset_id = text(row.get("asset_id") or row.get("id"))
        version_id = text(row.get("version_id") or row.get("id"))
        name = text(row.get("name") or row.get("base_name"))
        if not ({asset_id, version_id} & ref_ids or name in ref_names):
            continue
        selected.append({
            "assetId": asset_id,
            "versionId": version_id,
            "name": name,
            "versionName": text(row.get("version_name")),
            "description": text(row.get("brief_description") or row.get("basic_description") or row.get("description")),
            "selectedImage": text(row.get("selected_image") or row.get("image_path") or row.get("image_url")),
            "status": text(row.get("status")),
        })
    return selected


def collect_asset_refs(panels: list[dict[str, Any]]) -> list[dict[str, str]]:
    unique: dict[tuple[str, str, str], dict[str, str]] = {}
    for panel in panels:
        for ref in panel.get("assetRefs", []):
            key = (ref.get("assetId", ""), ref.get("versionId", ""), ref.get("name", ""))
            unique[key] = ref
    return list(unique.values())


def normalize_asset_refs(value: Any) -> list[dict[str, str]]:
    refs: list[dict[str, str]] = []
    for item in as_list(value):
        record = as_dict(item)
        if not record:
            continue
        ref = {
            "assetId": text(record.get("asset_id") or record.get("assetId")),
            "versionId": text(record.get("version_id") or record.get("versionId")),
            "name": text(record.get("name")),
            "type": text(record.get("type") or record.get("asset_type")),
        }
        if any(ref.values()):
            refs.append(ref)
    return refs


def story_plot_sources(episode_id: str, chapter_context: dict[str, Any], episode_summary: dict[str, Any]) -> list[str]:
    sources = [
        "artifacts/story_workflow/story_map.json",
        f"artifacts/script_check/episodes/{episode_id}.txt",
    ]
    if chapter_context:
        sources.append("artifacts/story_workflow/chapter_summary/*.json")
    if episode_summary:
        sources.append(f"artifacts/story_workflow/episode_summary/{episode_id}.json")
    return sources


def render_mapping_text(value: dict[str, Any]) -> str:
    if not value:
        return ""
    return json.dumps(value, ensure_ascii=False, indent=2)


def add_section(sections: list[str], title: str, value: Any) -> None:
    content = text(value)
    if content:
        sections.append(f"【{title}】\n{content}")


def episode_in_scope(episode_id: str, scope: str) -> bool:
    target = episode_number(episode_id)
    numbers = [int(value) for value in re.findall(r"(?:EP|第)?\s*(\d+)", scope, flags=re.IGNORECASE)]
    if not numbers:
        return False
    if len(numbers) == 1:
        return target == numbers[0]
    if re.search(r"[-—~～至到]", scope):
        return min(numbers[0], numbers[-1]) <= target <= max(numbers[0], numbers[-1])
    return target in numbers


def episode_number(value: str) -> int:
    match = re.search(r"(\d+)", value)
    return int(match.group(1)) if match else 0


def scene_id_from_filename(stem: str, episode_id: str) -> str:
    prefix = f"{episode_id}_"
    return stem[len(prefix):] if stem.startswith(prefix) else stem


def issue(code: str, message: str) -> dict[str, str]:
    return {"code": code, "message": message}


def integer(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []
