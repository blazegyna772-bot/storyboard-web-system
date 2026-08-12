from __future__ import annotations

import re
import secrets
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from server.assets.service import get_project_base
from server.episode_panels.service import episode_panels_path, validate_panel_document
from server.storage.json_io import read_json, write_json
from server.image_providers.service import generate_image_bytes


MEDIA_BUCKETS = {"image": "images", "video": "videos", "audio": "audio"}
ALLOWED_MIME_PREFIXES = {"image": "image/", "video": "video/", "audio": "audio/"}
MAX_UPLOAD_BYTES = 500 * 1024 * 1024


def store_panel_media(
    root_path: Path,
    project_id: str,
    episode_id: str,
    panel_id: str,
    kind: str,
    filename: str,
    content_type: str,
    content: bytes,
    role: str = "",
    label: str = "",
    note: str = "",
    source: str = "import",
) -> dict[str, Any]:
    if kind not in MEDIA_BUCKETS:
        raise ValueError("媒体类型只支持 image、video、audio。")
    if not content_type.lower().startswith(ALLOWED_MIME_PREFIXES[kind]):
        raise ValueError(f"上传内容与 {kind} 类型不一致。")
    if not content:
        raise ValueError("上传文件为空。")
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("单个媒体文件不能超过 500MB。")
    base = get_project_base(root_path, project_id)
    document = read_json(episode_panels_path(base, episode_id), {})
    if not isinstance(document, dict) or not document:
        raise ValueError("请先编译本集 panel。")
    panels = [dict(panel) for panel in document.get("panels", []) if isinstance(panel, dict)]
    panel_index = next((index for index, panel in enumerate(panels) if str(panel.get("panelId") or "") == panel_id), None)
    if panel_index is None:
        raise ValueError(f"panel 不存在：{panel_id}")
    safe_panel = safe_segment(panel_id)
    safe_name = safe_filename(filename)
    media_id = f"MED-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(4)}"
    stored_name = f"{media_id}-{safe_name}"
    path = base / "media" / "panels" / episode_id / safe_panel / kind / stored_name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    duration_us = probe_duration_us(path) if kind in {"video", "audio"} else 0
    item = {
        "mediaId": media_id,
        "kind": kind,
        "role": role.strip() or default_role(kind),
        "label": label.strip() or default_label(kind, panels[panel_index]),
        "note": note.strip(),
        "filename": safe_name,
        "contentType": content_type,
        "sizeBytes": len(content),
        "durationUs": duration_us,
        "path": path.relative_to(base).as_posix(),
        "createdAt": utc_now(),
        "source": source.strip() or "import",
    }
    panel = panels[panel_index]
    media = panel.get("media") if isinstance(panel.get("media"), dict) else {}
    bucket = MEDIA_BUCKETS[kind]
    rows = media.get(bucket) if isinstance(media.get(bucket), list) else []
    panel["media"] = {"images": [], "videos": [], "audio": [], **media, bucket: [*rows, item]}
    panels[panel_index] = panel
    updated = {**document, "updatedAt": utc_now(), "panels": panels}
    validate_panel_document(updated)
    write_json(episode_panels_path(base, episode_id), updated)
    return {"item": item, "document": updated}


async def generate_panel_storyboard_images(root_path: Path, project_id: str, episode_id: str, panel_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    document = read_json(episode_panels_path(base, episode_id), {})
    panel = next((row for row in document.get("panels", []) if isinstance(row, dict) and str(row.get("panelId") or "") == panel_id), None) if isinstance(document, dict) else None
    if not panel:
        raise ValueError(f"panel 不存在：{panel_id}")
    prompt = str(panel.get("imagePrompt") or "").strip()
    if not prompt:
        raise ValueError("当前 panel 尚未生成图片提示词。")
    generated = await generate_image_bytes(prompt)
    latest: dict[str, Any] = {}
    for index, image in enumerate(generated, start=1):
        mime = str(image.get("mimeType") or "image/png")
        suffix = {"image/jpeg": ".jpg", "image/webp": ".webp"}.get(mime, ".png")
        result = store_panel_media(
            root_path, project_id, episode_id, panel_id, "image", f"{panel_id}-generated-{index}{suffix}",
            mime, image["bytes"], role="storyboard", label=f"生成图第{index}版",
            source="generated",
        )
        latest = result
    if not latest:
        raise ValueError("图片服务没有返回有效结果。")
    return latest


def update_panel_media_metadata(
    root_path: Path,
    project_id: str,
    episode_id: str,
    panel_id: str,
    media_id: str,
    label: str,
    note: str,
) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    document = read_json(episode_panels_path(base, episode_id), {})
    if not isinstance(document, dict) or not document:
        raise ValueError("本集 panel 尚未编译。")
    found = False
    panels: list[dict[str, Any]] = []
    for raw_panel in document.get("panels", []):
        panel = dict(raw_panel) if isinstance(raw_panel, dict) else {}
        if str(panel.get("panelId") or "") != panel_id:
            panels.append(panel)
            continue
        media = panel.get("media") if isinstance(panel.get("media"), dict) else {}
        next_media = {"images": [], "videos": [], "audio": [], **media}
        for bucket in ("images", "videos", "audio"):
            rows = []
            for raw_item in next_media.get(bucket, []):
                item = dict(raw_item) if isinstance(raw_item, dict) else {}
                if str(item.get("mediaId") or "") == media_id:
                    item["label"] = label.strip()
                    item["note"] = note.strip()
                    found = True
                rows.append(item)
            next_media[bucket] = rows
        panel["media"] = next_media
        panels.append(panel)
    if not found:
        raise ValueError(f"媒体版本不存在：{media_id}")
    updated = {**document, "updatedAt": utc_now(), "panels": panels}
    write_json(episode_panels_path(base, episode_id), updated)
    return updated


def get_panel_media_path(root_path: Path, project_id: str, relative_path: str) -> Path:
    base = get_project_base(root_path, project_id).resolve()
    candidate = (base / relative_path).resolve()
    media_root = (base / "media" / "panels").resolve()
    if media_root not in candidate.parents or not candidate.is_file():
        raise FileNotFoundError("Media not found")
    return candidate


def safe_segment(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-.") or "panel"


def safe_filename(value: str) -> str:
    name = Path(value).name
    cleaned = re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+", "-", name).strip("-.")
    return cleaned or "media.bin"


def default_role(kind: str) -> str:
    return {"image": "storyboard", "video": "candidate", "audio": "reference"}[kind]


def probe_duration_us(path: Path) -> int:
    try:
        completed = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        if completed.returncode != 0:
            return 0
        payload = json.loads(completed.stdout or "{}")
        seconds = float((payload.get("format") or {}).get("duration") or 0)
        return max(0, int(seconds * 1_000_000))
    except (OSError, ValueError, json.JSONDecodeError, subprocess.SubprocessError):
        return 0


def default_label(kind: str, panel: dict[str, Any]) -> str:
    media = panel.get("media") if isinstance(panel.get("media"), dict) else {}
    bucket = MEDIA_BUCKETS[kind]
    count = len(media.get(bucket, [])) if isinstance(media.get(bucket), list) else 0
    name = {"image": "图片", "video": "视频", "audio": "音频"}[kind]
    return f"{name}第{count + 1}版"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
