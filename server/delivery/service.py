from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from server.assets.service import get_project_base
from server.episode_panels.service import episode_panels_path
from server.panel_media.service import probe_duration_us, safe_filename, safe_segment
from server.storage.json_io import read_json, write_json


AUDIO_MANIFEST_SCHEMA = "episode-dialogue/v2"
EDIT_MANIFEST_SCHEMA = "episode-edit-manifest/v2"
DELIVERY_MEDIA_SCHEMA = "episode-delivery-media/v1"


def compile_episode_dialogue(root_path: Path, project_id: str, episode_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    document = require_panel_document(base, episode_id)
    previous = read_json(dialogue_manifest_path(base, episode_id), {})
    previous_by_id = {
        str(row.get("lineId") or ""): row
        for row in previous.get("lines", [])
        if isinstance(row, dict) and row.get("lineId")
    } if isinstance(previous, dict) else {}
    lines: list[dict[str, Any]] = []
    for panel in document["panels"]:
        panel_id = str(panel.get("panelId") or "")
        extracted = extract_dialogue_lines(str(panel.get("paperwork") or ""))
        for index, row in enumerate(extracted, start=1):
            line_id = stable_line_id(panel_id, index, row["text"])
            old = previous_by_id.get(line_id, {})
            lines.append({
                "lineId": line_id,
                "panelId": panel_id,
                "sequence": len(lines) + 1,
                "kind": row["kind"],
                "speaker": row["speaker"],
                "text": row["text"],
                "timing": old.get("timing") if isinstance(old.get("timing"), dict) else {"status": "pending", "startUs": None, "durationUs": None},
                "voiceIdentity": str(old.get("voiceIdentity") or ""),
                "audioVersions": [item for item in old.get("audioVersions", []) if isinstance(item, dict)],
                "selectedAudioId": str(old.get("selectedAudioId") or ""),
                "confirmed": bool(old.get("confirmed")),
                "note": str(old.get("note") or ""),
            })
    manifest = {
        "schemaVersion": AUDIO_MANIFEST_SCHEMA,
        "projectId": project_id,
        "episodeId": episode_id,
        "compiledAt": utc_now(),
        "sourcePanelUpdatedAt": document.get("updatedAt", ""),
        "lines": lines,
    }
    write_json(dialogue_manifest_path(base, episode_id), manifest)
    return manifest


def load_episode_dialogue(root_path: Path, project_id: str, episode_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    manifest = read_json(dialogue_manifest_path(base, episode_id), {})
    if not isinstance(manifest, dict) or not manifest:
        raise ValueError("本集尚未提取台词。")
    return manifest


def save_episode_dialogue(root_path: Path, project_id: str, episode_id: str, lines: list[dict[str, Any]]) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    current = load_episode_dialogue(root_path, project_id, episode_id)
    current_by_id = {str(row.get("lineId") or ""): row for row in current.get("lines", []) if isinstance(row, dict)}
    next_lines: list[dict[str, Any]] = []
    for raw in lines:
        line_id = str(raw.get("lineId") or "")
        if line_id not in current_by_id:
            raise ValueError(f"台词不存在：{line_id}")
        stored = current_by_id[line_id]
        timing = raw.get("timing") if isinstance(raw.get("timing"), dict) else stored.get("timing")
        next_lines.append({
            **stored,
            "kind": str(raw.get("kind") or stored.get("kind") or "台词"),
            "speaker": str(raw.get("speaker") or ""),
            "text": str(raw.get("text") or "").strip(),
            "confirmed": bool(raw.get("confirmed")),
            "voiceIdentity": str(raw.get("voiceIdentity") or ""),
            "selectedAudioId": str(raw.get("selectedAudioId") or ""),
            "note": str(raw.get("note") or ""),
            "timing": normalize_timing(timing),
        })
    if len(next_lines) != len(current_by_id):
        raise ValueError("保存时不能遗漏已提取台词。")
    updated = {**current, "updatedAt": utc_now(), "lines": sorted(next_lines, key=lambda row: int(row.get("sequence") or 0))}
    write_json(dialogue_manifest_path(base, episode_id), updated)
    return updated


def store_dialogue_audio(
    root_path: Path,
    project_id: str,
    episode_id: str,
    line_id: str,
    filename: str,
    content_type: str,
    content: bytes,
) -> dict[str, Any]:
    if not content_type.lower().startswith("audio/"):
        raise ValueError("请选择音频文件。")
    if not content:
        raise ValueError("音频文件为空。")
    base = get_project_base(root_path, project_id)
    manifest = load_episode_dialogue(root_path, project_id, episode_id)
    line = next((row for row in manifest.get("lines", []) if str(row.get("lineId") or "") == line_id), None)
    if not line:
        raise ValueError(f"台词不存在：{line_id}")
    audio_id = f"AUD-{secrets.token_hex(6)}"
    stored_name = f"{audio_id}-{safe_filename(filename)}"
    path = base / "media" / "dialogue" / episode_id / safe_segment(line_id) / stored_name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    item = {
        "audioId": audio_id,
        "filename": safe_filename(filename),
        "contentType": content_type,
        "sizeBytes": len(content),
        "durationUs": probe_duration_us(path),
        "path": path.relative_to(base).as_posix(),
        "createdAt": utc_now(),
        "source": "external-import",
    }
    line["audioVersions"] = [*[row for row in line.get("audioVersions", []) if isinstance(row, dict)], item]
    line["selectedAudioId"] = audio_id
    manifest["updatedAt"] = utc_now()
    write_json(dialogue_manifest_path(base, episode_id), manifest)
    return {"item": item, "manifest": manifest}


def store_delivery_media(
    root_path: Path,
    project_id: str,
    episode_id: str,
    kind: str,
    filename: str,
    content_type: str,
    content: bytes,
) -> dict[str, Any]:
    allowed = {"bgm": ("audio/", "BGM"), "external_audio": ("audio/", "外部音频"), "subtitle": ("", "字幕")}
    if kind not in allowed:
        raise ValueError("交付媒体类型只支持 bgm、external_audio、subtitle。")
    expected_prefix, label = allowed[kind]
    if expected_prefix and not content_type.lower().startswith(expected_prefix):
        raise ValueError(f"{label}文件类型不正确。")
    if kind == "subtitle" and Path(filename).suffix.lower() not in {".srt", ".ass", ".vtt"}:
        raise ValueError("字幕只支持 SRT、ASS 或 VTT。")
    if not content:
        raise ValueError("文件为空。")
    base = get_project_base(root_path, project_id)
    path = base / "media" / "delivery" / episode_id / kind / f"DEL-{secrets.token_hex(6)}-{safe_filename(filename)}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    item = {
        "mediaId": f"DEL-{secrets.token_hex(6)}",
        "kind": kind,
        "label": label,
        "filename": safe_filename(filename),
        "contentType": content_type,
        "sizeBytes": len(content),
        "durationUs": probe_duration_us(path) if kind != "subtitle" else 0,
        "path": path.relative_to(base).as_posix(),
        "createdAt": utc_now(),
    }
    manifest = load_delivery_media(base, project_id, episode_id)
    manifest["items"].append(item)
    manifest["updatedAt"] = utc_now()
    write_json(delivery_media_path(base, episode_id), manifest)
    return {"item": item, "manifest": manifest}


def compile_episode_edit_manifest(root_path: Path, project_id: str, episode_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    panel_document = require_panel_document(base, episode_id)
    dialogue = read_json(dialogue_manifest_path(base, episode_id), {})
    delivery_media = load_delivery_media(base, project_id, episode_id)
    manifest = build_edit_manifest(project_id, episode_id, panel_document, dialogue if isinstance(dialogue, dict) else {}, delivery_media)
    write_json(base / "artifacts" / "delivery" / f"{episode_id}.edit-manifest.json", manifest)
    return manifest


def build_edit_manifest(project_id: str, episode_id: str, panel_document: dict[str, Any], dialogue: dict[str, Any] | None = None, delivery_media: dict[str, Any] | None = None) -> dict[str, Any]:
    video_tracks: list[dict[str, Any]] = []
    track_end_us: list[int] = []
    panel_slots: list[dict[str, Any]] = []
    timeline_start = 0
    for panel in panel_document.get("panels", []):
        if not isinstance(panel, dict):
            continue
        slot_duration = max(1, int(panel.get("estimatedSeconds") or 1)) * 1_000_000
        panel_id = str(panel.get("panelId") or "")
        media = panel.get("media") if isinstance(panel.get("media"), dict) else {}
        videos = sorted(
            [item for item in media.get("videos", []) if isinstance(item, dict)],
            key=lambda item: (str(item.get("createdAt") or ""), str(item.get("mediaId") or "")),
        )
        used_tracks: set[int] = set()
        placements: list[dict[str, Any]] = []
        for version_index, video in enumerate(videos):
            source_duration = max(0, int(video.get("durationUs") or 0))
            target_duration = source_duration or slot_duration
            track_index = choose_track(track_end_us, timeline_start, version_index, used_tracks)
            while len(video_tracks) <= track_index:
                index = len(video_tracks)
                video_tracks.append({"trackIndex": index, "name": "主视频" if index == 0 else f"备选视频轨{index}", "segments": []})
                track_end_us.append(0)
            segment = {
                "segmentId": f"{panel_id}-V{version_index + 1:02d}",
                "panelId": panel_id,
                "versionIndex": version_index + 1,
                "mediaId": video.get("mediaId"),
                "label": video.get("label"),
                "note": video.get("note"),
                "sourcePath": video.get("path"),
                "sourceDurationUs": source_duration or None,
                "targetStartUs": timeline_start,
                "targetDurationUs": target_duration,
                "preserveOriginalAudio": True,
                "trimmed": False,
                "speedChanged": False,
            }
            video_tracks[track_index]["segments"].append(segment)
            track_end_us[track_index] = timeline_start + target_duration
            used_tracks.add(track_index)
            placements.append({"mediaId": video.get("mediaId"), "trackIndex": track_index})
        panel_slots.append({
            "panelId": panel_id,
            "sequence": panel.get("sequence"),
            "startUs": timeline_start,
            "slotDurationUs": slot_duration,
            "videoVersionCount": len(videos),
            "placements": placements,
        })
        timeline_start += slot_duration
    dialogue_rows = dialogue.get("lines", []) if isinstance(dialogue, dict) and isinstance(dialogue.get("lines"), list) else []
    delivery_items = delivery_media.get("items", []) if isinstance(delivery_media, dict) and isinstance(delivery_media.get("items"), list) else []
    return {
        "schemaVersion": EDIT_MANIFEST_SCHEMA,
        "projectId": project_id,
        "episodeId": episode_id,
        "compiledAt": utc_now(),
        "timelineDurationUs": timeline_start,
        "policy": {
            "videoHistory": "same-panel-same-start-multitrack",
            "preserveOriginalAudio": True,
            "trimAlternativeVideos": False,
            "mixAudio": False,
        },
        "panelSlots": panel_slots,
        "videoTracks": video_tracks,
        "subtitles": [row for row in dialogue_rows if row.get("confirmed") and row.get("timing", {}).get("status") == "confirmed"],
        "voiceTracks": build_voice_tracks(dialogue_rows),
        "bgmTracks": [row for row in delivery_items if row.get("kind") == "bgm"],
        "externalAudioTracks": [row for row in delivery_items if row.get("kind") == "external_audio"],
        "externalSubtitles": [row for row in delivery_items if row.get("kind") == "subtitle"],
        "warnings": delivery_warnings(panel_slots, dialogue_rows),
    }


def choose_track(track_end_us: list[int], start_us: int, preferred: int, used_tracks: set[int]) -> int:
    index = preferred
    while True:
        if index not in used_tracks and (index >= len(track_end_us) or track_end_us[index] <= start_us):
            return index
        index += 1


def extract_dialogue_lines(text: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    active_kind = ""
    for raw_line in text.splitlines():
        line = raw_line.strip().lstrip("-• ")
        if not line:
            continue
        marker = re.match(r"^【(台词|对白|旁白|OS|VO)】\s*(.*)$", line, re.IGNORECASE)
        if marker:
            active_kind = marker.group(1).upper()
            remainder = marker.group(2).strip()
            if remainder:
                append_dialogue(rows, active_kind, remainder)
                active_kind = ""
            continue
        if line.startswith("【"):
            active_kind = ""
            continue
        quoted = re.match(r"^([^：:]{1,20})(?:说)?[：:]\s*[“\"](.+?)[”\"]\s*$", line)
        if quoted:
            rows.append({"kind": "台词", "speaker": quoted.group(1).strip(), "text": quoted.group(2).strip()})
            continue
        if active_kind:
            append_dialogue(rows, active_kind, line)
    return deduplicate_dialogue(rows)


def append_dialogue(rows: list[dict[str, str]], kind: str, value: str) -> None:
    speaker = ""
    text = value.strip().strip("“”\"")
    speaker_match = re.match(r"^([^：:]{1,20})[：:]\s*(.+)$", text)
    if speaker_match:
        speaker = speaker_match.group(1).strip()
        text = speaker_match.group(2).strip().strip("“”\"")
    if text:
        rows.append({"kind": kind, "speaker": speaker, "text": text})


def deduplicate_dialogue(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for row in rows:
        key = (row["kind"], row["speaker"], row["text"])
        if key not in seen:
            seen.add(key)
            result.append(row)
    return result


def delivery_warnings(panel_slots: list[dict[str, Any]], dialogue_rows: list[dict[str, Any]]) -> list[str]:
    warnings: list[str] = []
    empty_panels = [row["panelId"] for row in panel_slots if not row["videoVersionCount"]]
    if empty_panels:
        warnings.append(f"{len(empty_panels)} 个 panel 没有视频版本，仅保留时间槽。")
    pending_dialogue = [row for row in dialogue_rows if not row.get("confirmed")]
    if pending_dialogue:
        warnings.append(f"{len(pending_dialogue)} 条台词尚未人工确认，不导出字幕或配音轨。")
    missing_audio = [row for row in dialogue_rows if row.get("confirmed") and not selected_dialogue_audio(row)]
    if missing_audio:
        warnings.append(f"{len(missing_audio)} 条已确认台词没有选定音频，仅导出字幕信息。")
    return warnings


def build_voice_tracks(dialogue_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tracks: list[dict[str, Any]] = []
    for row in dialogue_rows:
        if not row.get("confirmed"):
            continue
        audio = selected_dialogue_audio(row)
        if audio:
            tracks.append({
                "lineId": row.get("lineId"),
                "panelId": row.get("panelId"),
                "speaker": row.get("speaker"),
                "voiceIdentity": row.get("voiceIdentity"),
                "text": row.get("text"),
                "timing": row.get("timing"),
                "audio": audio,
            })
    return tracks


def selected_dialogue_audio(row: dict[str, Any]) -> dict[str, Any] | None:
    versions = [item for item in row.get("audioVersions", []) if isinstance(item, dict)]
    selected = str(row.get("selectedAudioId") or "")
    if selected:
        return next((item for item in versions if str(item.get("audioId") or "") == selected), None)
    return versions[0] if len(versions) == 1 else None


def normalize_timing(value: Any) -> dict[str, Any]:
    timing = value if isinstance(value, dict) else {}
    status = str(timing.get("status") or "pending")
    if status not in {"pending", "confirmed"}:
        status = "pending"
    start = timing.get("startUs")
    duration = timing.get("durationUs")
    return {
        "status": status,
        "startUs": max(0, int(start)) if isinstance(start, (int, float)) else None,
        "durationUs": max(0, int(duration)) if isinstance(duration, (int, float)) else None,
    }


def dialogue_manifest_path(base: Path, episode_id: str) -> Path:
    return base / "artifacts" / "dialogue" / f"{episode_id}.json"


def delivery_media_path(base: Path, episode_id: str) -> Path:
    return base / "artifacts" / "delivery_media" / f"{episode_id}.json"


def load_delivery_media(base: Path, project_id: str, episode_id: str) -> dict[str, Any]:
    stored = read_json(delivery_media_path(base, episode_id), {})
    return {
        "schemaVersion": DELIVERY_MEDIA_SCHEMA,
        "projectId": project_id,
        "episodeId": episode_id,
        "updatedAt": str(stored.get("updatedAt") or "") if isinstance(stored, dict) else "",
        "items": [row for row in stored.get("items", []) if isinstance(row, dict)] if isinstance(stored, dict) else [],
    }


def require_panel_document(base: Path, episode_id: str) -> dict[str, Any]:
    document = read_json(episode_panels_path(base, episode_id), {})
    if not isinstance(document, dict) or not document.get("panels"):
        raise ValueError("本集尚未形成正式 panel。")
    return document


def stable_line_id(panel_id: str, index: int, text: str) -> str:
    digest = hashlib.sha1(f"{panel_id}|{index}|{text}".encode("utf-8")).hexdigest()[:10]
    return f"LINE-{digest}"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
