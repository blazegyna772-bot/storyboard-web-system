from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from server.assets.service import ASSET_KINDS, get_project_base
from server.assets.series_catalog import flatten_series_asset_catalog
from server.script_check.service import read_checked_episode_texts
from server.storage.json_io import read_json, write_json


USAGE_SCHEMA = "asset-usage/v1"
STATE_SCHEMA = "asset-states/v2"
EPISODE_ASSETS_SCHEMA = "episode-assets/v1"


def read_asset_production_slice(root_path: Path, project_id: str, episode_id: str = "") -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    episodes = episode_catalog(base)
    selected_episode_id = episode_id or (episodes[0]["episodeId"] if episodes else "")
    usage = normalize_usage_document(read_json(base / "asset_usage.json", {}))
    states = normalize_state_document(read_json(base / "asset_states.json", {}))
    catalog = asset_catalog(base)
    projection, digest = compile_episode_projection_from_documents(
        base,
        selected_episode_id,
        usage,
        states,
        catalog,
        persist=False,
    )
    snapshot_path = episode_snapshot_path(base, selected_episode_id)
    snapshot = read_json(snapshot_path, {}) if selected_episode_id else {}
    snapshot_digest = str(snapshot.get("sourceDigest") or "") if isinstance(snapshot, dict) else ""
    snapshot_projection = snapshot if isinstance(snapshot, dict) and snapshot.get("episodeId") == selected_episode_id else None
    return {
        "schemaVersion": 1,
        "episodes": episodes,
        "selectedEpisodeId": selected_episode_id,
        "catalog": catalog,
        "usageAssignments": usage["assignments"],
        "stateEvents": states["events"],
        "projection": projection,
        "snapshotProjection": snapshot_projection,
        "snapshot": {
            "path": relative_path(base, snapshot_path) if selected_episode_id else "",
            "exists": bool(snapshot),
            "stale": bool(snapshot) and snapshot_digest != digest,
            "compiledAt": str(snapshot.get("compiledAt") or "") if isinstance(snapshot, dict) else "",
        },
    }


def save_asset_production_documents(
    root_path: Path,
    project_id: str,
    assignments: list[dict[str, Any]],
    events: list[dict[str, Any]],
    episode_id: str = "",
) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    catalog = asset_catalog(base)
    episodes = episode_catalog(base)
    normalized_assignments = normalize_assignments(assignments)
    normalized_events = normalize_state_events(events)
    validate_asset_relations(normalized_assignments, normalized_events, catalog, episodes)
    now = utc_now()
    write_json(base / "asset_usage.json", {
        "schemaVersion": USAGE_SCHEMA,
        "updatedAt": now,
        "assignments": normalized_assignments,
    })
    write_json(base / "asset_states.json", {
        "schemaVersion": STATE_SCHEMA,
        "updatedAt": now,
        "events": normalized_events,
    })
    return read_asset_production_slice(root_path, project_id, episode_id)


def compile_episode_asset_snapshot(root_path: Path, project_id: str, episode_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    episodes = episode_catalog(base)
    if episode_id not in {item["episodeId"] for item in episodes}:
        raise ValueError(f"本集不存在或尚未形成正式剧本：{episode_id}")
    usage = normalize_usage_document(read_json(base / "asset_usage.json", {}))
    states = normalize_state_document(read_json(base / "asset_states.json", {}))
    catalog = asset_catalog(base)
    validate_asset_relations(usage["assignments"], states["events"], catalog, episodes)
    projection, _ = compile_episode_projection_from_documents(
        base,
        episode_id,
        usage,
        states,
        catalog,
        persist=True,
    )
    return projection


def suggest_episode_asset_usage(root_path: Path, project_id: str, episode_id: str) -> dict[str, Any]:
    """Build reviewable, non-persisted usage suggestions from exact script mentions.

    The matcher deliberately refuses to guess between multiple versions of the
    same asset unless the scene contains version-specific evidence.  Ambiguous
    matches are returned as conflicts for a human to resolve.
    """
    base = get_project_base(root_path, project_id)
    episodes = read_checked_episode_texts(base)
    episode = next((row for row in episodes if str(row.get("episodeId") or "") == episode_id), None)
    if not episode:
        raise ValueError(f"本集不存在或尚未形成正式剧本：{episode_id}")
    catalog = asset_catalog(base)
    existing = normalize_usage_document(read_json(base / "asset_usage.json", {}))["assignments"]
    existing_keys = {
        (row["episodeId"], row.get("sceneId", ""), row["kind"], row["assetId"], row["versionId"])
        for row in existing
    }
    existing_identity_scopes = {
        (row["episodeId"], row.get("sceneId", ""), row["kind"], row["assetId"])
        for row in existing
    }
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for asset in catalog:
        groups.setdefault((asset["kind"], asset["assetId"]), []).append(asset)

    suggestions: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    for scene in parse_scene_blocks(str(episode.get("text") or "")):
        for (kind, asset_id), versions in groups.items():
            if (episode_id, scene["sceneId"], kind, asset_id) in existing_identity_scopes:
                continue
            evidence_text = scene_evidence_text(kind, scene)
            aliases = unique_aliases(alias for version in versions for alias in version.get("aliases", []))
            if kind != "characters":
                aliases = [alias for alias in aliases if len(alias) >= 2]
            matched_aliases = [alias for alias in aliases if alias and alias in evidence_text]
            if not matched_aliases:
                continue
            selected = select_version_from_scene(versions, evidence_text)
            if selected is None:
                conflicts.append({
                    "episodeId": episode_id,
                    "sceneId": scene["sceneId"],
                    "kind": kind,
                    "assetId": asset_id,
                    "displayName": versions[0].get("name") or asset_id,
                    "matchedAliases": matched_aliases,
                    "candidateVersions": [
                        {"versionId": row["versionId"], "versionName": row["versionName"]}
                        for row in versions
                    ],
                    "reason": "剧本命中了资产身份，但没有足够信息确定具体版本",
                })
                continue
            key = (episode_id, scene["sceneId"], kind, asset_id, selected["versionId"])
            if key in existing_keys:
                continue
            evidence = next((alias for alias in matched_aliases if alias in evidence_text), matched_aliases[0])
            suggestions.append({
                "assignmentId": deterministic_assignment_id(*key),
                "episodeId": episode_id,
                "sceneId": scene["sceneId"],
                "kind": kind,
                "assetId": asset_id,
                "versionId": selected["versionId"],
                "source": "script-match",
                "note": f"剧本文本命中：{evidence}",
            })
    return {
        "episodeId": episode_id,
        "suggestions": suggestions,
        "conflicts": conflicts,
        "summary": {
            "suggestionCount": len(suggestions),
            "conflictCount": len(conflicts),
        },
    }


def compile_episode_projection_from_documents(
    base: Path,
    episode_id: str,
    usage: dict[str, Any],
    states: dict[str, Any],
    catalog: list[dict[str, Any]],
    persist: bool,
) -> tuple[dict[str, Any], str]:
    assignments = [row for row in usage["assignments"] if row.get("episodeId") == episode_id]
    catalog_by_key = {
        (row["kind"], row["assetId"], row["versionId"]): row
        for row in catalog
    }
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for assignment in assignments:
        key = (assignment["kind"], assignment["assetId"], assignment["versionId"])
        asset = catalog_by_key.get(key)
        if not asset:
            continue
        target = grouped.setdefault(key, {
            **asset,
            "scopes": [],
            "assignmentIds": [],
            "notes": [],
            "initialState": {"intrinsicState": "", "relationState": "", "source": ""},
            "stateEvents": [],
        })
        scene_id = str(assignment.get("sceneId") or "").strip()
        if scene_id and scene_id not in target["scopes"]:
            target["scopes"].append(scene_id)
        target["assignmentIds"].append(assignment["assignmentId"])
        note = str(assignment.get("note") or "").strip()
        if note and note not in target["notes"]:
            target["notes"].append(note)

    all_events = sorted(states["events"], key=state_sort_key)
    for key, target in grouped.items():
        kind, asset_id, _ = key
        episode_events = [
            event for event in all_events
            if event["kind"] == kind and event["assetId"] == asset_id and event["episodeId"] == episode_id
        ]
        first_scope = min(target["scopes"], key=scene_sort_key) if target["scopes"] else ""
        previous = [
            event for event in all_events
            if event["kind"] == kind
            and event["assetId"] == asset_id
            and state_position(event["episodeId"], event.get("sceneId", "")) < state_position(episode_id, first_scope)
        ]
        if previous:
            latest = previous[-1]
            target["initialState"] = {
                "intrinsicState": latest.get("intrinsicState", ""),
                "relationState": latest.get("relationState", ""),
                "source": latest.get("source", ""),
            }
        target["stateEvents"] = episode_events
        target["scopes"].sort(key=scene_sort_key)

    digest = source_digest(catalog, usage, states, episode_id)
    projection = {
        "schemaVersion": EPISODE_ASSETS_SCHEMA,
        "episodeId": episode_id,
        "compiledAt": utc_now() if persist else "",
        "sourceDigest": digest,
        "assets": {
            kind: sorted(
                [row for (row_kind, _, _), row in grouped.items() if row_kind == kind],
                key=lambda row: (row.get("name", ""), row.get("versionId", "")),
            )
            for kind in ASSET_KINDS
        },
    }
    if persist:
        write_json(episode_snapshot_path(base, episode_id), projection)
    return projection, digest


def episode_catalog(base: Path) -> list[dict[str, Any]]:
    result = []
    for episode in read_checked_episode_texts(base):
        text = str(episode.get("text") or "")
        result.append({
            "episodeId": str(episode.get("episodeId") or ""),
            "title": str(episode.get("title") or episode.get("episodeId") or ""),
            "scenes": parse_scene_catalog(text),
        })
    return result


def parse_scene_catalog(text: str) -> list[dict[str, str]]:
    return [{"sceneId": row["sceneId"], "title": row["title"]} for row in parse_scene_blocks(text)]


def parse_scene_blocks(text: str) -> list[dict[str, str]]:
    matches = list(re.finditer(r"(?m)^\s*(\d+\s*[-－—]\s*\d+)\s*(.*)$", text))
    scenes: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, match in enumerate(matches):
        scene_id = re.sub(r"\s+", "", match.group(1)).replace("－", "-").replace("—", "-")
        if scene_id in seen:
            continue
        seen.add(scene_id)
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        scenes.append({
            "sceneId": scene_id,
            "title": match.group(2).strip() or scene_id,
            "text": text[match.end():end].strip(),
        })
    return scenes


def scene_evidence_text(kind: str, scene: dict[str, str]) -> str:
    title = str(scene.get("title") or "")
    lines = [line.strip() for line in str(scene.get("text") or "").splitlines() if line.strip()]
    if kind == "scenes":
        return title
    action_lines = [line for line in lines if line.startswith(("△", "▲"))]
    if kind == "props":
        return "\n".join([title, *action_lines])
    cast_lines = [line for line in lines if re.match(r"^人物\s*[：:]", line)]
    speaker_lines = []
    for line in lines:
        match = re.match(r"^([^△▲：:\n]{1,12})(?:（[^）]*）)?\s*[：:]", line)
        if match:
            speaker_lines.append(match.group(1).strip())
    return "\n".join([*cast_lines, *speaker_lines, *action_lines])


def asset_catalog(base: Path) -> list[dict[str, Any]]:
    series_catalog = flatten_series_asset_catalog(base)
    if series_catalog:
        return series_catalog
    rows: list[dict[str, Any]] = []
    for kind in ASSET_KINDS:
        source_rows = read_json(base / "true_sources" / f"{kind}.json", [])
        if not isinstance(source_rows, list):
            continue
        for raw in source_rows:
            if not isinstance(raw, dict):
                continue
            asset_id = str(raw.get("asset_id") or raw.get("id") or "").strip()
            version_id = str(raw.get("version_id") or raw.get("id") or "").strip()
            if not asset_id or not version_id:
                continue
            rows.append({
                "kind": kind,
                "assetId": asset_id,
                "versionId": version_id,
                "name": str(raw.get("base_name") or raw.get("name") or asset_id),
                "displayName": str(raw.get("name") or raw.get("base_name") or asset_id),
                "versionName": str(raw.get("version_name") or "默认版"),
                "description": str(raw.get("brief_description") or raw.get("basic_description") or raw.get("description") or ""),
                "referenceImage": str(raw.get("selected_image") or raw.get("image_path") or raw.get("image_url") or ""),
                "status": str(raw.get("status") or "draft"),
                "aliases": asset_aliases(raw),
            })
    return rows


def normalize_usage_document(value: Any) -> dict[str, Any]:
    document = value if isinstance(value, dict) else {}
    return {
        "schemaVersion": USAGE_SCHEMA,
        "updatedAt": str(document.get("updatedAt") or ""),
        "assignments": normalize_assignments(document.get("assignments") or []),
    }


def normalize_state_document(value: Any) -> dict[str, Any]:
    document = value if isinstance(value, dict) else {}
    return {
        "schemaVersion": STATE_SCHEMA,
        "updatedAt": str(document.get("updatedAt") or ""),
        "events": normalize_state_events(document.get("events") or []),
    }


def normalize_assignments(value: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in value if isinstance(value, list) else []:
        if not isinstance(raw, dict):
            continue
        assignment_id = str(raw.get("assignmentId") or "").strip() or f"AUS-{secrets.token_hex(4).upper()}"
        if assignment_id in seen:
            raise ValueError(f"资产使用关系 ID 重复：{assignment_id}")
        seen.add(assignment_id)
        rows.append({
            "assignmentId": assignment_id,
            "episodeId": str(raw.get("episodeId") or "").strip(),
            "sceneId": str(raw.get("sceneId") or "").strip(),
            "kind": str(raw.get("kind") or "").strip(),
            "assetId": str(raw.get("assetId") or "").strip(),
            "versionId": str(raw.get("versionId") or "").strip(),
            "source": str(raw.get("source") or "manual").strip(),
            "note": str(raw.get("note") or "").strip(),
        })
    return rows


def normalize_state_events(value: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in value if isinstance(value, list) else []:
        if not isinstance(raw, dict):
            continue
        event_id = str(raw.get("eventId") or "").strip() or f"AST-{secrets.token_hex(4).upper()}"
        if event_id in seen:
            raise ValueError(f"资产状态事件 ID 重复：{event_id}")
        seen.add(event_id)
        rows.append({
            "eventId": event_id,
            "episodeId": str(raw.get("episodeId") or "").strip(),
            "sceneId": str(raw.get("sceneId") or "").strip(),
            "kind": str(raw.get("kind") or "").strip(),
            "assetId": str(raw.get("assetId") or "").strip(),
            "versionId": str(raw.get("versionId") or "").strip(),
            "intrinsicState": str(raw.get("intrinsicState") or "").strip(),
            "relationState": str(raw.get("relationState") or "").strip(),
            "source": str(raw.get("source") or "manual").strip(),
            "note": str(raw.get("note") or "").strip(),
            "sequence": max(0, safe_int(raw.get("sequence"))),
            "sourceQuote": str(raw.get("sourceQuote") or "").strip(),
        })
    return rows


def validate_asset_relations(
    assignments: list[dict[str, Any]],
    events: list[dict[str, Any]],
    catalog: list[dict[str, Any]],
    episodes: list[dict[str, Any]],
) -> None:
    valid_assets = {(row["kind"], row["assetId"], row["versionId"]) for row in catalog}
    episode_by_id = {row["episodeId"]: row for row in episodes}
    for label, rows in (("资产使用关系", assignments), ("资产状态事件", events)):
        for row in rows:
            if row["kind"] not in ASSET_KINDS:
                raise ValueError(f"{label}包含未知资产类别：{row['kind']}")
            key = (row["kind"], row["assetId"], row["versionId"])
            if key not in valid_assets:
                raise ValueError(f"{label}引用了不存在的资产版本：{row['assetId']}/{row['versionId']}")
            episode = episode_by_id.get(row["episodeId"])
            if not episode:
                raise ValueError(f"{label}引用了不存在的正式剧本集：{row['episodeId']}")
            valid_scenes = {scene["sceneId"] for scene in episode.get("scenes", [])}
            if row.get("sceneId") and valid_scenes and row["sceneId"] not in valid_scenes:
                raise ValueError(f"{label}引用了不存在的场次：{row['episodeId']}/{row['sceneId']}")
            if label == "资产状态事件" and not (row["intrinsicState"] or row["relationState"]):
                raise ValueError(f"资产状态事件 {row['eventId']} 至少填写一种状态变化")


def source_digest(catalog: list[dict[str, Any]], usage: dict[str, Any], states: dict[str, Any], episode_id: str) -> str:
    payload = {
        "catalog": catalog,
        "assignments": [row for row in usage["assignments"] if row.get("episodeId") == episode_id],
        "events": states["events"],
        "episodeId": episode_id,
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def episode_snapshot_path(base: Path, episode_id: str) -> Path:
    return base / "artifacts" / "episode_assets" / f"{episode_id}.json"


def state_sort_key(event: dict[str, Any]) -> tuple[int, tuple[int, ...], int, str]:
    return (
        *state_position(str(event.get("episodeId") or ""), str(event.get("sceneId") or "")),
        int(event.get("sequence") or 0),
        str(event.get("eventId") or ""),
    )


def state_position(episode_id: str, scene_id: str) -> tuple[int, tuple[int, ...]]:
    episode_match = re.search(r"(\d+)", episode_id)
    scene_numbers = tuple(int(value) for value in re.findall(r"\d+", scene_id)) or (0,)
    return (int(episode_match.group(1)) if episode_match else 0, scene_numbers)


def scene_sort_key(scene_id: str) -> tuple[int, ...]:
    return tuple(int(value) for value in re.findall(r"\d+", scene_id)) or (0,)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def relative_path(base: Path, path: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return str(path)


def asset_aliases(raw: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for key in ("base_name", "name", "display_name"):
        value = str(raw.get(key) or "").strip()
        if value:
            values.append(value)
    aliases = raw.get("aliases")
    if isinstance(aliases, list):
        values.extend(str(value).strip() for value in aliases)
    elif isinstance(aliases, str):
        values.extend(value.strip() for value in re.split(r"[,，、;；/\n]", aliases))
    return unique_aliases(values)


def unique_aliases(values: Any) -> list[str]:
    result: list[str] = []
    for value in values:
        normalized = str(value or "").strip()
        if not normalized or normalized in result:
            continue
        result.append(normalized)
    return result


def select_version_from_scene(versions: list[dict[str, Any]], scene_text: str) -> dict[str, Any] | None:
    if len(versions) == 1:
        return versions[0]
    evidence: list[dict[str, Any]] = []
    for version in versions:
        label = str(version.get("versionName") or "").strip()
        tokens = unique_aliases([label, re.sub(r"(?:默认|基础)?版$", "", label)])
        if any(token and token in scene_text for token in tokens):
            evidence.append(version)
    return evidence[0] if len(evidence) == 1 else None


def deterministic_assignment_id(episode_id: str, scene_id: str, kind: str, asset_id: str, version_id: str) -> str:
    payload = "|".join((episode_id, scene_id, kind, asset_id, version_id)).encode("utf-8")
    return f"AUS-{hashlib.sha1(payload).hexdigest()[:10].upper()}"


def safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0
