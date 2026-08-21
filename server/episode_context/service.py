from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from server.assets.production import read_asset_production_slice
from server.assets.service import get_project_base
from server.script_check.service import read_checked_episode_texts
from server.storage.json_io import read_json, write_json
from server.projects.visual_standard import visual_standard_config


SCHEMA_VERSION = "episode-production-context/v1"
REQUIRED_SERIES_SOURCES = ("story_map", "character_summary", "continuity")


def read_episode_context_slice(root_path: Path, project_id: str, episode_id: str = "") -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    episodes = read_checked_episode_texts(base)
    selected = episode_id or (str(episodes[0].get("episodeId") or "") if episodes else "")
    snapshot_path = episode_context_path(base, selected)
    snapshot = read_json(snapshot_path, {}) if selected else {}
    blockers: list[str] = []
    digest = ""
    try:
        source_payload = context_source_payload(root_path, project_id, selected)
        digest = context_source_digest(source_payload)
    except ValueError as exc:
        blockers.append(str(exc))
    snapshot_digest = str(snapshot.get("sourceDigest") or "") if isinstance(snapshot, dict) else ""
    return {
        "schemaVersion": 1,
        "episodeId": selected,
        "snapshot": snapshot if isinstance(snapshot, dict) and snapshot.get("episodeId") == selected else None,
        "status": {
            "exists": bool(snapshot),
            "stale": bool(snapshot) and (not digest or snapshot_digest != digest),
            "canCompile": not blockers,
            "compiledAt": str(snapshot.get("compiledAt") or "") if isinstance(snapshot, dict) else "",
            "blockers": blockers,
        },
    }


def compile_episode_context(root_path: Path, project_id: str, episode_id: str) -> dict[str, Any]:
    source_payload = context_source_payload(root_path, project_id, episode_id)
    document = build_episode_context_document(source_payload)
    base = get_project_base(root_path, project_id)
    write_json(episode_context_path(base, episode_id), document)
    return document


def context_source_payload(root_path: Path, project_id: str, episode_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    episodes = read_checked_episode_texts(base)
    episode = next((row for row in episodes if str(row.get("episodeId") or "") == episode_id), None)
    if not episode:
        raise ValueError(f"本集不存在或尚未形成正式剧本：{episode_id}")
    workflow_base = base / "artifacts" / "story_workflow"
    sources = {node_id: read_confirmed_source(workflow_base, node_id) for node_id in REQUIRED_SERIES_SOURCES}
    sources["screenplay_analysis"] = read_formal_series_source(base, "screenplay-analysis")
    sources["project_direction"] = read_formal_series_source(base, "project-direction")
    sources["project_art_direction"] = read_formal_series_source(base, "project-art-direction")
    chapter = chapter_for_episode(sources["story_map"]["output"], episode_id)
    if not chapter:
        raise ValueError(f"全集生产定位没有覆盖 {episode_id} 的生产章节。")
    chapter_id = str(chapter.get("chapter_id") or "chapter_01")
    story_arc = story_arc_for_episode(sources["screenplay_analysis"]["output"], episode_id)
    if not story_arc:
        raise ValueError(f"正式剧本分析的剧情篇章没有覆盖 {episode_id}。")
    sources["chapter_summary"] = read_confirmed_chapter_source(workflow_base, chapter_id)
    asset_slice = read_asset_production_slice(root_path, project_id, episode_id)
    asset_snapshot = asset_slice.get("snapshotProjection")
    asset_status = asset_slice.get("snapshot") or {}
    if not asset_snapshot:
        raise ValueError("本集正式资产快照尚未编译。")
    if asset_status.get("stale"):
        raise ValueError("本集正式资产快照已过期，请先重新编译资产快照。")
    project = read_json(base / "project.json", {})
    options = project.get("options") if isinstance(project, dict) and isinstance(project.get("options"), dict) else {}
    return {
        "projectId": project_id,
        "episode": {"episodeId": episode_id, "title": str(episode.get("title") or ""), "text": str(episode.get("text") or "")},
        "chapter": chapter,
        "storyArc": story_arc,
        "sources": sources,
        "assetSnapshot": asset_snapshot,
        "projectVisual": visual_standard_config(str(options.get("visualStandard") or "")),
    }


def build_episode_context_document(source_payload: dict[str, Any]) -> dict[str, Any]:
    episode = source_payload["episode"]
    episode_id = episode["episodeId"]
    chapter = source_payload["chapter"]
    sources = source_payload["sources"]
    story_map = sources["story_map"]["output"]
    character_constraints = relevant_contexts(sources["character_summary"]["output"].get("character_constraints"), episode_id)
    continuity_constraints = relevant_contexts(sources["continuity"]["output"].get("visual_continuity"), episode_id)
    chapter_contexts = relevant_contexts(sources["chapter_summary"]["output"].get("production_context"), episode_id)
    direction = sources["project_direction"]["output"]
    art_direction = sources["project_art_direction"]["output"]
    story_arc = source_payload["storyArc"]
    arc_guidance = relevant_arc_guidance(direction.get("arc_guidance"), str(story_arc.get("arc_id") or ""))
    source_digest = context_source_digest(source_payload)
    story_context = {
        "seriesNarrative": str(story_map.get("series_narrative") or ""),
        "episodeTitle": episode.get("title") or "",
        "chapterId": str(chapter.get("chapter_id") or ""),
        "chapterRange": str(chapter.get("episode_range") or ""),
        "chapterNarrative": str(chapter.get("chapter_note") or ""),
        "storyArcId": str(story_arc.get("arc_id") or ""),
        "storyArcTitle": str(story_arc.get("title") or ""),
        "directorGuidance": str(direction.get("direction_brief") or ""),
        "arcGuidance": arc_guidance,
        "artGuidance": str(art_direction.get("art_direction_brief") or ""),
        "visualStandard": source_payload.get("projectVisual") or {},
        "worldGuidance": str(story_map.get("world_setting_analysis") or ""),
        "visualGuidance": str(chapter.get("visual_note") or ""),
        "characterConstraints": character_constraints,
        "continuityConstraints": continuity_constraints,
        "chapterContexts": chapter_contexts,
    }
    return {
        "schemaVersion": SCHEMA_VERSION,
        "projectId": source_payload["projectId"],
        "episodeId": episode_id,
        "compiledAt": utc_now(),
        "sourceDigest": source_digest,
        "sourceRefs": {
            node_id: source_reference(source)
            for node_id, source in sources.items()
        },
        "scriptDigest": hashlib.sha256(str(episode.get("text") or "").encode("utf-8")).hexdigest(),
        "assetSnapshotRef": {
            "episodeId": episode_id,
            "sourceDigest": source_payload["assetSnapshot"].get("sourceDigest", ""),
            "compiledAt": source_payload["assetSnapshot"].get("compiledAt", ""),
        },
        "storyContext": story_context,
        "storyContextText": render_story_context_text(story_context),
    }


def read_confirmed_source(workflow_base: Path, node_id: str) -> dict[str, Any]:
    output = read_json(workflow_base / f"{node_id}.json", {})
    meta = read_json(workflow_base / f"{node_id}.meta.json", {})
    if not isinstance(output, dict) or not output:
        raise ValueError(f"{source_label(node_id)}尚未生成。")
    if not isinstance(meta, dict) or meta.get("reviewStatus") != "confirmed":
        raise ValueError(f"{source_label(node_id)}尚未人工确认。")
    return {"output": output, "meta": meta}


def read_confirmed_chapter_source(workflow_base: Path, chapter_id: str) -> dict[str, Any]:
    number_match = re.search(r"(\d+)", chapter_id)
    number = int(number_match.group(1)) if number_match else 1
    directory = workflow_base / "chapter_summary"
    output = read_json(directory / f"chapter_summary_{number:02d}.json", {})
    meta = read_json(directory / f"chapter_summary_{number:02d}.meta.json", {})
    if not isinstance(output, dict) or not output:
        raise ValueError(f"{chapter_id} 的章节生产上下文尚未生成。")
    if not isinstance(meta, dict) or meta.get("reviewStatus") != "confirmed":
        raise ValueError(f"{chapter_id} 的章节生产上下文尚未人工确认。")
    return {"output": output, "meta": meta}


def read_formal_series_source(base: Path, artifact_name: str) -> dict[str, Any]:
    path = base / "artifacts" / "series" / f"{artifact_name}.json"
    output = read_json(path, {})
    if not isinstance(output, dict) or not output:
        raise ValueError(f"{source_label(artifact_name.replace('-', '_'))}尚未生成。")
    meta = read_json(path.with_suffix(".meta.json"), {})
    return {
        "output": output,
        "meta": meta if isinstance(meta, dict) else {},
        "contentDigest": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def source_reference(source: dict[str, Any]) -> dict[str, str]:
    if source.get("contentDigest"):
        return {
            "contentDigest": str(source["contentDigest"]),
            "modifiedAt": str((source.get("meta") or {}).get("modifiedAt") or ""),
        }
    meta = source.get("meta") or {}
    return {
        "updatedAt": str(meta.get("updatedAt") or ""),
        "confirmedAt": str(meta.get("confirmedAt") or ""),
    }


def chapter_for_episode(story_map: dict[str, Any], episode_id: str) -> dict[str, Any]:
    for chapter in story_map.get("chapter_map") or []:
        if isinstance(chapter, dict) and scope_contains_episode(str(chapter.get("episode_range") or ""), episode_id):
            return chapter
    return {}


def story_arc_for_episode(screenplay_analysis: dict[str, Any], episode_id: str) -> dict[str, Any]:
    matches = [
        row for row in screenplay_analysis.get("story_arcs") or []
        if isinstance(row, dict) and episode_id in {str(value).upper() for value in row.get("episode_ids") or []}
    ]
    if len(matches) > 1:
        raise ValueError(f"正式剧本分析中 {episode_id} 同时属于多个剧情篇章。")
    return matches[0] if matches else {}


def relevant_contexts(value: Any, episode_id: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict) or not scope_contains_episode(str(item.get("scope") or ""), episode_id):
            continue
        rows.append({
            "target": str(item.get("target") or ""),
            "scope": str(item.get("scope") or ""),
            "note": str(item.get("note") or ""),
        })
    return rows


def relevant_arc_guidance(value: Any, arc_id: str) -> str:
    matches = [
        str(item.get("guidance") or "").strip()
        for item in value if isinstance(value, list)
        if isinstance(item, dict) and str(item.get("arc_id") or "").upper() == arc_id.upper()
    ]
    if len(matches) != 1:
        raise ValueError(f"项目导演指导必须为 {arc_id} 提供且只提供一条篇章指导。")
    return matches[0]


def scope_contains_episode(scope: str, episode_id: str) -> bool:
    episode_number = marker_number(episode_id)
    numbers = [int(value) for value in re.findall(r"\d+", scope)]
    if not numbers:
        return False
    return numbers[0] <= episode_number <= (numbers[-1] if len(numbers) > 1 else numbers[0])


def marker_number(value: str) -> int:
    match = re.search(r"\d+", value)
    return int(match.group(0)) if match else 0


def render_story_context_text(context: dict[str, Any]) -> str:
    lines: list[str] = []
    for title, key in (
        ("全集叙事", "seriesNarrative"),
        ("本章位置", "chapterNarrative"),
        ("导演总指导", "directorGuidance"),
        ("美术总指导", "artGuidance"),
        ("世界与空间", "worldGuidance"),
        ("本章视觉", "visualGuidance"),
    ):
        if context.get(key):
            lines.append(f"【{title}】{context[key]}")
    visual_standard = context.get("visualStandard") if isinstance(context.get("visualStandard"), dict) else {}
    if visual_standard.get("id"):
        storyboard_adapter = str((visual_standard.get("adapters") or {}).get("storyboard") or "")
        lines.append(f"【项目视觉制式】{visual_standard.get('label')}；故事板技术适配：{storyboard_adapter}")
    if context.get("arcGuidance"):
        arc_label = " · ".join(value for value in (str(context.get("storyArcId") or ""), str(context.get("storyArcTitle") or "")) if value)
        lines.append(f"【本章导演指导{f'：{arc_label}' if arc_label else ''}】{context['arcGuidance']}")
    for title, key in (("角色约束", "characterConstraints"), ("连续性约束", "continuityConstraints"), ("章节共享信息", "chapterContexts")):
        rows = context[key]
        if rows:
            lines.append(f"【{title}】")
            lines.extend(f"- {row['target']}（{row['scope']}）：{row['note']}" for row in rows)
    return "\n".join(lines)


def read_episode_context_text_for_workflow(project_base: Path, episode_id: str, episode_text: str) -> str:
    snapshot = read_json(episode_context_path(project_base, episode_id), {})
    if not isinstance(snapshot, dict) or not snapshot:
        raise ValueError("请先在单集工作台编译本集正式生产上下文。")
    stale_reason = episode_context_stale_reason(project_base, snapshot, episode_text)
    if stale_reason:
        raise ValueError(f"本集正式生产上下文已过期：{stale_reason}")
    text = str(snapshot.get("storyContextText") or "").strip()
    if not text:
        raise ValueError("本集正式生产上下文缺少可供下游消费的内容。")
    return text


def episode_context_stale_reason(project_base: Path, snapshot: dict[str, Any], episode_text: str) -> str:
    if hashlib.sha256(episode_text.encode("utf-8")).hexdigest() != str(snapshot.get("scriptDigest") or ""):
        return "本集正式剧本已经变化"
    workflow_base = project_base / "artifacts" / "story_workflow"
    source_refs = snapshot.get("sourceRefs") if isinstance(snapshot.get("sourceRefs"), dict) else {}
    chapter_id = str((snapshot.get("storyContext") or {}).get("chapterId") or "chapter_01")
    for node_id in ("story_map", "character_summary", "continuity", "chapter_summary"):
        if node_id == "chapter_summary":
            number_match = re.search(r"(\d+)", chapter_id)
            number = int(number_match.group(1)) if number_match else 1
            meta = read_json(workflow_base / "chapter_summary" / f"chapter_summary_{number:02d}.meta.json", {})
        else:
            meta = read_json(workflow_base / f"{node_id}.meta.json", {})
        expected = source_refs.get(node_id) if isinstance(source_refs.get(node_id), dict) else {}
        if not isinstance(meta, dict) or meta.get("reviewStatus") != "confirmed":
            return f"{source_label(node_id)}不再是已确认状态"
        if str(meta.get("updatedAt") or "") != str(expected.get("updatedAt") or "") or str(meta.get("confirmedAt") or "") != str(expected.get("confirmedAt") or ""):
            return f"{source_label(node_id)}已经更新"
    direction_path = project_base / "artifacts" / "series" / "project-direction.json"
    screenplay_analysis_path = project_base / "artifacts" / "series" / "screenplay-analysis.json"
    expected_screenplay_analysis = source_refs.get("screenplay_analysis") if isinstance(source_refs.get("screenplay_analysis"), dict) else {}
    if not screenplay_analysis_path.is_file():
        return "正式剧本分析已不存在"
    if hashlib.sha256(screenplay_analysis_path.read_bytes()).hexdigest() != str(expected_screenplay_analysis.get("contentDigest") or ""):
        return "正式剧本分析已经更新"
    expected_direction = source_refs.get("project_direction") if isinstance(source_refs.get("project_direction"), dict) else {}
    if not direction_path.is_file():
        return "项目导演指导已不存在"
    current_direction_digest = hashlib.sha256(direction_path.read_bytes()).hexdigest()
    if current_direction_digest != str(expected_direction.get("contentDigest") or ""):
        return "项目导演指导已经更新"
    art_path = project_base / "artifacts" / "series" / "project-art-direction.json"
    expected_art = source_refs.get("project_art_direction") if isinstance(source_refs.get("project_art_direction"), dict) else {}
    if not art_path.is_file():
        return "项目美术方案已不存在"
    if hashlib.sha256(art_path.read_bytes()).hexdigest() != str(expected_art.get("contentDigest") or ""):
        return "项目美术方案已经更新"
    asset_snapshot = read_json(project_base / "artifacts" / "episode_assets" / f"{snapshot.get('episodeId')}.json", {})
    expected_asset = snapshot.get("assetSnapshotRef") if isinstance(snapshot.get("assetSnapshotRef"), dict) else {}
    if not isinstance(asset_snapshot, dict) or str(asset_snapshot.get("sourceDigest") or "") != str(expected_asset.get("sourceDigest") or ""):
        return "本集正式资产快照已经更新"
    return ""


def digest_payload(payload: dict[str, Any]) -> str:
    stable = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(stable.encode("utf-8")).hexdigest()


def context_source_digest(payload: dict[str, Any]) -> str:
    stable_payload = {key: value for key, value in payload.items() if key != "projectVisual"}
    return digest_payload(stable_payload)


def episode_context_path(base: Path, episode_id: str) -> Path:
    return base / "artifacts" / "episode_context" / f"{episode_id}.json"


def source_label(node_id: str) -> str:
    return {
        "story_map": "全剧生产定位",
        "character_summary": "全集角色生产约束",
        "continuity": "全集视觉连续性约束",
        "chapter_summary": "章节生产上下文",
        "project_direction": "项目导演指导",
        "screenplay_analysis": "正式剧本分析",
        "project_art_direction": "项目美术方案",
    }.get(node_id, node_id)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
