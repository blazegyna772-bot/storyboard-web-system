from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from server.delivery.service import compile_episode_dialogue, compile_episode_edit_manifest, load_episode_dialogue, save_episode_dialogue, store_delivery_media, store_dialogue_audio
from server.projects.service import require_active_root


router = APIRouter(prefix="/api/projects/{project_id}/delivery", tags=["delivery"])


class EpisodeDeliveryBody(BaseModel):
    episodeId: str


class SaveDialogueBody(BaseModel):
    episodeId: str
    lines: list[dict]


@router.post("/dialogue/compile")
async def compile_project_dialogue(project_id: str, body: EpisodeDeliveryBody):
    try:
        return compile_episode_dialogue(require_active_root(), project_id, body.episodeId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.get("/dialogue")
async def get_project_dialogue(project_id: str, episodeId: str):
    try:
        return load_episode_dialogue(require_active_root(), project_id, episodeId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.put("/dialogue")
async def put_project_dialogue(project_id: str, body: SaveDialogueBody):
    try:
        return save_episode_dialogue(require_active_root(), project_id, body.episodeId, body.lines)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/dialogue/audio")
async def post_dialogue_audio(project_id: str, request: Request, episodeId: str, lineId: str, filename: str):
    try:
        return store_dialogue_audio(require_active_root(), project_id, episodeId, lineId, filename, request.headers.get("content-type", "application/octet-stream"), await request.body())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/media")
async def post_delivery_media(project_id: str, request: Request, episodeId: str, kind: str, filename: str):
    try:
        return store_delivery_media(require_active_root(), project_id, episodeId, kind, filename, request.headers.get("content-type", "application/octet-stream"), await request.body())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/edit-manifest/compile")
async def compile_project_edit_manifest(project_id: str, body: EpisodeDeliveryBody):
    try:
        return compile_episode_edit_manifest(require_active_root(), project_id, body.episodeId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")
