from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from server.panel_media.service import generate_panel_storyboard_images, get_panel_media_path, store_panel_media, update_panel_media_metadata
from server.image_providers.service import ImageProviderError
from server.projects.service import require_active_root


router = APIRouter(prefix="/api/projects/{project_id}/panel-media", tags=["panel-media"])


class UpdatePanelMediaBody(BaseModel):
    episodeId: str
    panelId: str
    mediaId: str
    label: str = ""
    note: str = ""


class GeneratePanelImageBody(BaseModel):
    episodeId: str
    panelId: str


@router.post("")
async def upload_panel_media(
    project_id: str,
    request: Request,
    episodeId: str,
    panelId: str,
    kind: str,
    filename: str,
    role: str = "",
    label: str = "",
    note: str = "",
):
    try:
        content = await request.body()
        return store_panel_media(
            require_active_root(), project_id, episodeId, panelId, kind, filename,
            request.headers.get("content-type", "application/octet-stream"), content, role, label, note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project or panel not found")


@router.put("")
async def update_panel_media(project_id: str, body: UpdatePanelMediaBody):
    try:
        return update_panel_media_metadata(require_active_root(), project_id, body.episodeId, body.panelId, body.mediaId, body.label, body.note)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.get("/file")
async def read_panel_media(project_id: str, path: str):
    try:
        return FileResponse(get_panel_media_path(require_active_root(), project_id, path))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Media not found")


@router.post("/generate-image")
async def generate_panel_image(project_id: str, body: GeneratePanelImageBody):
    try:
        return await generate_panel_storyboard_images(require_active_root(), project_id, body.episodeId, body.panelId)
    except ImageProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")
