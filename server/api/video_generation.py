from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from server.projects.service import require_active_root
from server.video_generation.service import attach_manual_video_result, create_video_task, list_video_providers, load_video_tasks, refresh_video_task, retry_video_task


router = APIRouter(prefix="/api/projects/{project_id}/video-tasks", tags=["video-tasks"])


class CreateVideoTaskBody(BaseModel):
    episodeId: str
    panelId: str
    durationSeconds: int = 5
    provider: str = "manual"


class TaskActionBody(BaseModel):
    episodeId: str


class AttachVideoTaskBody(TaskActionBody):
    mediaId: str


@router.get("")
async def get_video_tasks(project_id: str, episodeId: str):
    try:
        return load_video_tasks(require_active_root(), project_id, episodeId)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.get("/providers")
async def get_video_providers(project_id: str):
    return {"providers": list_video_providers()}


@router.post("")
async def post_video_task(project_id: str, body: CreateVideoTaskBody):
    try:
        return await create_video_task(require_active_root(), project_id, body.episodeId, body.panelId, body.durationSeconds, body.provider)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/{task_id}/refresh")
async def post_refresh_video_task(project_id: str, task_id: str, body: TaskActionBody):
    try:
        return await refresh_video_task(require_active_root(), project_id, body.episodeId, task_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/{task_id}/retry")
async def post_retry_video_task(project_id: str, task_id: str, body: TaskActionBody):
    try:
        return await retry_video_task(require_active_root(), project_id, body.episodeId, task_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/{task_id}/attach")
async def post_attach_video_task(project_id: str, task_id: str, body: AttachVideoTaskBody):
    try:
        return attach_manual_video_result(require_active_root(), project_id, body.episodeId, task_id, body.mediaId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")
