from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any
from uuid import uuid4

from server.assets.service import get_project_base
from server.delivery.service import compile_episode_edit_manifest


def preview_jianying_export(
    root_path: Path,
    project_id: str,
    episode_id: str,
    output_root: str,
    draft_name: str,
) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    manifest = compile_episode_edit_manifest(root_path, project_id, episode_id)
    name = safe_draft_name(draft_name or f"{project_id}-{episode_id}")
    target_root = Path(output_root).expanduser() if output_root.strip() else None
    target_path = target_root / name if target_root else None
    source_paths = collect_source_paths(manifest)
    missing = [relative for relative in source_paths if not resolve_project_media(base, relative).is_file()]
    blockers: list[str] = []
    if not target_root:
        blockers.append("请选择剪映草稿根目录。")
    elif target_path and target_path.exists():
        blockers.append("目标草稿目录已经存在；为避免覆盖，请更换草稿名。")
    if not manifest.get("videoTracks") or not any(track.get("segments") for track in manifest.get("videoTracks", [])):
        blockers.append("本集没有可导出的视频历史版本。")
    if missing:
        blockers.append(f"有 {len(missing)} 个媒体文件缺失。")
    return {
        "schemaVersion": "jianying-export-preview/v1",
        "projectId": project_id,
        "episodeId": episode_id,
        "draftName": name,
        "outputRoot": str(target_root) if target_root else "",
        "targetPath": str(target_path) if target_path else "",
        "ready": not blockers,
        "blockers": blockers,
        "summary": {
            "videoTrackCount": len(manifest.get("videoTracks", [])),
            "videoSegmentCount": sum(len(track.get("segments", [])) for track in manifest.get("videoTracks", [])),
            "voiceTrackCount": len(manifest.get("voiceTracks", [])),
            "bgmCount": len(manifest.get("bgmTracks", [])),
            "externalAudioCount": len(manifest.get("externalAudioTracks", [])),
            "externalSubtitleCount": len(manifest.get("externalSubtitles", [])),
            "timelineDurationUs": int(manifest.get("timelineDurationUs") or 0),
        },
        "missingMedia": missing,
        "warnings": manifest.get("warnings", []),
    }


def export_jianying_draft(
    root_path: Path,
    project_id: str,
    episode_id: str,
    output_root: str,
    draft_name: str,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
) -> dict[str, Any]:
    preview = preview_jianying_export(root_path, project_id, episode_id, output_root, draft_name)
    if not preview["ready"]:
        raise ValueError("；".join(preview["blockers"]))
    try:
        import pyJianYingDraft as draft
    except ImportError as exc:
        raise RuntimeError("剪映导出组件未安装，请安装 pyJianYingDraft==0.3.0。") from exc

    base = get_project_base(root_path, project_id)
    manifest = compile_episode_edit_manifest(root_path, project_id, episode_id)
    output_base = Path(preview["outputRoot"]).resolve()
    output_base.mkdir(parents=True, exist_ok=True)
    draft_name_safe = preview["draftName"]
    draft_folder = output_base / draft_name_safe
    if draft_folder.exists():
        raise ValueError("目标草稿目录已经存在，不会覆盖已有剪映项目。")

    script = draft.DraftFolder(str(output_base)).create_draft(
        draft_name_safe,
        max(16, int(width)),
        max(16, int(height)),
        max(1, min(int(fps), 120)),
        maintrack_adsorb=False,
        allow_replace=False,
    )
    assets_dir = draft_folder / "Assets"
    copied_by_source: dict[str, Path] = {}

    for track in manifest.get("videoTracks", []):
        track_ref = script.append_track(draft.TrackSpec(draft.TrackType.video, str(track.get("name") or "视频轨")))
        for segment in track.get("segments", []):
            source = materialize_media(base, assets_dir / "video", str(segment.get("sourcePath") or ""), copied_by_source)
            duration = media_duration(segment)
            material = draft.VideoMaterial(str(source), material_name=source.name)
            video = draft.VideoSegment(
                material,
                draft.Timerange(int(segment.get("targetStartUs") or 0), duration),
                source_timerange=draft.Timerange(0, duration),
                volume=1.0,
            )
            script.add_segment(video, track_ref)

    add_voice_tracks(draft, script, base, assets_dir, manifest, copied_by_source)
    add_optional_audio_tracks(draft, script, base, assets_dir, manifest, copied_by_source)
    add_subtitle_tracks(draft, script, base, assets_dir, manifest, copied_by_source)
    script.save()

    content_path = draft_folder / "draft_content.json"
    meta_path = draft_folder / "draft_meta_info.json"
    if not content_path.is_file() or not meta_path.is_file():
        raise RuntimeError("剪映草稿组件没有生成完整草稿文件。")
    return {
        "schemaVersion": "jianying-export-result/v1",
        "projectId": project_id,
        "episodeId": episode_id,
        "draftName": draft_name_safe,
        "targetPath": str(draft_folder),
        "contentPath": str(content_path),
        "metaPath": str(meta_path),
        "assetDirectory": str(assets_dir),
        "copiedMediaCount": len(copied_by_source),
        "summary": preview["summary"],
        "warnings": preview["warnings"],
    }


def add_voice_tracks(draft: Any, script: Any, base: Path, assets_dir: Path, manifest: dict[str, Any], copied: dict[str, Path]) -> None:
    panel_starts = {str(row.get("panelId") or ""): int(row.get("startUs") or 0) for row in manifest.get("panelSlots", [])}
    for index, voice in enumerate(manifest.get("voiceTracks", []), start=1):
        audio = voice.get("audio") if isinstance(voice.get("audio"), dict) else {}
        source = materialize_media(base, assets_dir / "voice", str(audio.get("path") or ""), copied)
        duration = max(1, int(audio.get("durationUs") or 0))
        if duration <= 1:
            duration = probe_package_duration(source)
        timing = voice.get("timing") if isinstance(voice.get("timing"), dict) else {}
        start = timing.get("startUs") if timing.get("status") == "confirmed" else None
        start_us = int(start) if isinstance(start, (int, float)) else panel_starts.get(str(voice.get("panelId") or ""), 0)
        track_ref = script.append_track(draft.TrackSpec(draft.TrackType.audio, f"配音{index}"))
        script.add_segment(draft.AudioSegment(draft.AudioMaterial(str(source), material_name=source.name), draft.Timerange(start_us, duration), source_timerange=draft.Timerange(0, duration)), track_ref)


def add_optional_audio_tracks(draft: Any, script: Any, base: Path, assets_dir: Path, manifest: dict[str, Any], copied: dict[str, Path]) -> None:
    rows = [("BGM", item) for item in manifest.get("bgmTracks", [])] + [("外部音频", item) for item in manifest.get("externalAudioTracks", [])]
    for index, (label, item) in enumerate(rows, start=1):
        source = materialize_media(base, assets_dir / "audio", str(item.get("path") or ""), copied)
        duration = max(1, int(item.get("durationUs") or 0))
        if duration <= 1:
            duration = probe_package_duration(source)
        track_ref = script.append_track(draft.TrackSpec(draft.TrackType.audio, f"{label}{index}"))
        script.add_segment(draft.AudioSegment(draft.AudioMaterial(str(source), material_name=source.name), draft.Timerange(0, duration), source_timerange=draft.Timerange(0, duration)), track_ref)


def add_subtitle_tracks(draft: Any, script: Any, base: Path, assets_dir: Path, manifest: dict[str, Any], copied: dict[str, Path]) -> None:
    for index, item in enumerate(manifest.get("externalSubtitles", []), start=1):
        source = materialize_media(base, assets_dir / "subtitle", str(item.get("path") or ""), copied)
        if source.suffix.lower() == ".srt":
            script.import_srt(str(source), f"外部字幕{index}")
    timed = [row for row in manifest.get("subtitles", []) if isinstance(row, dict) and row.get("timing", {}).get("status") == "confirmed"]
    if timed:
        track_ref = script.append_track(draft.TrackSpec(draft.TrackType.text, "确认字幕"))
        for row in timed:
            timing = row["timing"]
            duration = max(1, int(timing.get("durationUs") or 0))
            script.add_segment(draft.TextSegment(str(row.get("text") or ""), draft.Timerange(int(timing.get("startUs") or 0), duration)), track_ref)


def materialize_media(base: Path, target_dir: Path, relative_path: str, copied: dict[str, Path]) -> Path:
    source = resolve_project_media(base, relative_path)
    if not source.is_file():
        raise ValueError(f"媒体文件不存在：{relative_path}")
    key = str(source)
    if key in copied:
        return copied[key]
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{uuid4().hex[:8]}-{source.name}"
    shutil.copy2(source, target)
    copied[key] = target
    return target


def resolve_project_media(base: Path, relative_path: str) -> Path:
    project_base = base.resolve()
    candidate = (project_base / relative_path).resolve()
    if project_base != candidate and project_base not in candidate.parents:
        return project_base / "__invalid_media_path__"
    return candidate


def collect_source_paths(manifest: dict[str, Any]) -> list[str]:
    paths: list[str] = []
    for track in manifest.get("videoTracks", []):
        paths.extend(str(row.get("sourcePath") or "") for row in track.get("segments", []))
    for voice in manifest.get("voiceTracks", []):
        audio = voice.get("audio") if isinstance(voice.get("audio"), dict) else {}
        paths.append(str(audio.get("path") or ""))
    for key in ("bgmTracks", "externalAudioTracks", "externalSubtitles"):
        paths.extend(str(row.get("path") or "") for row in manifest.get(key, []))
    return [path for path in paths if path]


def media_duration(segment: dict[str, Any]) -> int:
    return max(1, int(segment.get("sourceDurationUs") or segment.get("targetDurationUs") or 1))


def probe_package_duration(path: Path) -> int:
    import pyJianYingDraft as draft
    material = draft.AudioMaterial(str(path))
    return max(1, int(material.duration))


def safe_draft_name(value: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", value).strip(" .")
    return cleaned[:100] or "动画项目"
