from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from server.assets.service import get_project_base
from server.episode_panels.service import episode_panels_path
from server.panel_media.service import store_panel_media
from server.storage.json_io import read_json, write_json


TASK_SCHEMA = "panel-video-tasks/v1"
ACTIVE_STATUSES = {"submitting", "submitted", "processing", "awaiting_external"}


class VideoProviderError(Exception):
    pass


class VideoProviderAdapter(Protocol):
    id: str

    async def submit(self, request: dict[str, Any]) -> dict[str, Any]: ...

    async def poll(self, task: dict[str, Any]) -> dict[str, Any]: ...


class ManualVideoProvider:
    id = "manual"

    async def submit(self, request: dict[str, Any]) -> dict[str, Any]:
        return {
            "status": "awaiting_external",
            "providerTaskId": "",
            "message": "等待外部生成或人工导入视频。",
            "results": [],
        }

    async def poll(self, task: dict[str, Any]) -> dict[str, Any]:
        return {
            "status": task.get("status") or "awaiting_external",
            "providerTaskId": task.get("providerTaskId") or "",
            "message": task.get("message") or "等待外部生成或人工导入视频。",
            "results": [],
        }


_providers: dict[str, VideoProviderAdapter] = {"manual": ManualVideoProvider()}


def register_video_provider(adapter: VideoProviderAdapter) -> None:
    _providers[adapter.id] = adapter


def unregister_video_provider(provider_id: str) -> None:
    if provider_id != "manual":
        _providers.pop(provider_id, None)


def list_video_providers() -> list[dict[str, str]]:
    providers = [{"id": provider_id, "name": "手动/外部生成" if provider_id == "manual" else provider_id} for provider_id in sorted(_providers)]
    try:
        from server.settings.service import get_settings
        for provider_id, profile in get_settings().video.profiles.items():
            if provider_id not in _providers:
                providers.append({"id": provider_id, "name": profile.name or provider_id})
    except Exception:
        pass
    return providers


def video_tasks_path(base: Path, episode_id: str) -> Path:
    return base / "artifacts" / "video_tasks" / f"{episode_id}.json"


def load_video_tasks(root_path: Path, project_id: str, episode_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    payload = read_json(video_tasks_path(base, episode_id), {})
    if not isinstance(payload, dict):
        payload = {}
    return {
        "schemaVersion": TASK_SCHEMA,
        "projectId": project_id,
        "episodeId": episode_id,
        "updatedAt": str(payload.get("updatedAt") or ""),
        "tasks": [row for row in payload.get("tasks", []) if isinstance(row, dict)],
    }


async def create_video_task(
    root_path: Path,
    project_id: str,
    episode_id: str,
    panel_id: str,
    duration_seconds: int,
    provider_id: str = "manual",
) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    panel = require_panel(base, episode_id, panel_id)
    prompt = str(panel.get("videoPrompt") or "").strip()
    if not prompt:
        raise ValueError("当前 panel 尚未生成视频提示词。")
    if provider_id not in _providers:
        # Configured providers are accepted as external/manual adapters until a
        # provider-specific submit/poll implementation is enabled.
        _providers[provider_id] = ManualVideoProvider()
        _providers[provider_id].id = provider_id
    document = load_video_tasks(root_path, project_id, episode_id)
    if any(str(row.get("panelId")) == panel_id and str(row.get("status")) in ACTIVE_STATUSES for row in document["tasks"]):
        raise ValueError("当前 panel 已有进行中的视频任务。")
    now = utc_now()
    task = {
        "taskId": f"VID-{uuid4().hex[:12]}",
        "episodeId": episode_id,
        "panelId": panel_id,
        "provider": provider_id,
        "providerTaskId": "",
        "status": "submitting",
        "attempt": 1,
        "durationSeconds": max(1, min(int(duration_seconds), 60)),
        "prompt": prompt,
        "inputDigest": input_digest(panel, duration_seconds, provider_id),
        "mediaIds": [],
        "message": "正在提交视频任务。",
        "error": "",
        "createdAt": now,
        "updatedAt": now,
        "completedAt": "",
    }
    document["tasks"].append(task)
    persist_tasks(base, document)
    return await submit_existing_task(root_path, project_id, document, task)


async def refresh_video_task(root_path: Path, project_id: str, episode_id: str, task_id: str) -> dict[str, Any]:
    document = load_video_tasks(root_path, project_id, episode_id)
    task = require_task(document, task_id)
    if task.get("status") not in ACTIVE_STATUSES:
        return {"task": task, "document": document}
    adapter = _providers.get(str(task.get("provider") or ""))
    if not adapter:
        return update_failed_task(root_path, project_id, document, task, "视频 Provider 已不可用。")
    try:
        result = await adapter.poll(task)
        return finalize_provider_result(root_path, project_id, document, task, result)
    except Exception as exc:
        return update_failed_task(root_path, project_id, document, task, str(exc))


async def retry_video_task(root_path: Path, project_id: str, episode_id: str, task_id: str) -> dict[str, Any]:
    document = load_video_tasks(root_path, project_id, episode_id)
    task = require_task(document, task_id)
    if task.get("status") != "failed":
        raise ValueError("只有失败任务可以重试。")
    task.update({
        "status": "submitting",
        "providerTaskId": "",
        "attempt": int(task.get("attempt") or 1) + 1,
        "message": "正在重新提交视频任务。",
        "error": "",
        "updatedAt": utc_now(),
        "completedAt": "",
    })
    persist_tasks(get_project_base(root_path, project_id), document)
    return await submit_existing_task(root_path, project_id, document, task)


def attach_manual_video_result(
    root_path: Path,
    project_id: str,
    episode_id: str,
    task_id: str,
    media_id: str,
) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    document = load_video_tasks(root_path, project_id, episode_id)
    task = require_task(document, task_id)
    if task.get("status") != "awaiting_external":
        raise ValueError("只有等待外部结果的任务可以绑定导入视频。")
    panel = require_panel(base, episode_id, str(task.get("panelId") or ""))
    media = panel.get("media") if isinstance(panel.get("media"), dict) else {}
    videos = [row for row in media.get("videos", []) if isinstance(row, dict)]
    if not any(str(row.get("mediaId") or "") == media_id for row in videos):
        raise ValueError("导入视频不属于该任务的 panel。")
    task.update({
        "status": "completed",
        "mediaIds": [media_id],
        "message": "外部视频已导入并归档。",
        "error": "",
        "updatedAt": utc_now(),
        "completedAt": utc_now(),
    })
    persist_tasks(base, document)
    return {"task": task, "document": document}


async def submit_existing_task(root_path: Path, project_id: str, document: dict[str, Any], task: dict[str, Any]) -> dict[str, Any]:
    adapter = _providers[str(task["provider"])]
    try:
        result = await adapter.submit({
            "taskId": task["taskId"],
            "episodeId": task["episodeId"],
            "panelId": task["panelId"],
            "prompt": task["prompt"],
            "durationSeconds": task["durationSeconds"],
        })
        return finalize_provider_result(root_path, project_id, document, task, result)
    except Exception as exc:
        return update_failed_task(root_path, project_id, document, task, str(exc))


def finalize_provider_result(
    root_path: Path,
    project_id: str,
    document: dict[str, Any],
    task: dict[str, Any],
    result: dict[str, Any],
) -> dict[str, Any]:
    status = str(result.get("status") or "submitted")
    task.update({
        "providerTaskId": str(result.get("providerTaskId") or task.get("providerTaskId") or ""),
        "status": status,
        "message": str(result.get("message") or ""),
        "error": str(result.get("error") or ""),
        "updatedAt": utc_now(),
    })
    results = [row for row in result.get("results", []) if isinstance(row, dict)]
    if status == "completed":
        if not results:
            return update_failed_task(root_path, project_id, document, task, "Provider 报告完成，但没有返回视频文件。")
        media_ids: list[str] = []
        for index, item in enumerate(results, start=1):
            content = item.get("bytes")
            if not isinstance(content, bytes) or not content:
                continue
            stored = store_panel_media(
                root_path,
                project_id,
                str(task["episodeId"]),
                str(task["panelId"]),
                "video",
                str(item.get("filename") or f"{task['panelId']}-generated-{index}.mp4"),
                str(item.get("contentType") or "video/mp4"),
                content,
                role="candidate",
                label=str(item.get("label") or ""),
                note=str(item.get("note") or ""),
                source=f"generated:{task['provider']}",
            )
            media_ids.append(str(stored["item"]["mediaId"]))
        if not media_ids:
            return update_failed_task(root_path, project_id, document, task, "Provider 返回结果中没有可归档的视频数据。")
        task["mediaIds"] = media_ids
        task["completedAt"] = utc_now()
        task["message"] = f"已生成并归档 {len(media_ids)} 个视频版本。"
    persist_tasks(get_project_base(root_path, project_id), document)
    return {"task": task, "document": document}


def update_failed_task(root_path: Path, project_id: str, document: dict[str, Any], task: dict[str, Any], error: str) -> dict[str, Any]:
    task.update({"status": "failed", "error": error or "视频任务失败", "message": "视频任务失败。", "updatedAt": utc_now()})
    persist_tasks(get_project_base(root_path, project_id), document)
    return {"task": task, "document": document}


def require_panel(base: Path, episode_id: str, panel_id: str) -> dict[str, Any]:
    document = read_json(episode_panels_path(base, episode_id), {})
    panel = next((row for row in document.get("panels", []) if isinstance(row, dict) and str(row.get("panelId") or "") == panel_id), None) if isinstance(document, dict) else None
    if not panel:
        raise ValueError(f"panel 不存在：{panel_id}")
    return panel


def require_task(document: dict[str, Any], task_id: str) -> dict[str, Any]:
    task = next((row for row in document.get("tasks", []) if str(row.get("taskId") or "") == task_id), None)
    if not task:
        raise ValueError(f"视频任务不存在：{task_id}")
    return task


def persist_tasks(base: Path, document: dict[str, Any]) -> None:
    document["updatedAt"] = utc_now()
    write_json(video_tasks_path(base, str(document["episodeId"])), document)


def input_digest(panel: dict[str, Any], duration_seconds: int, provider_id: str) -> str:
    payload = json.dumps({
        "panelId": panel.get("panelId"),
        "videoPrompt": panel.get("videoPrompt"),
        "assetRefs": panel.get("assetRefs") or [],
        "durationSeconds": duration_seconds,
        "provider": provider_id,
    }, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
