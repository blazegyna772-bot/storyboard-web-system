from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from server.jianying_export.service import export_jianying_draft, preview_jianying_export
from server.projects.service import require_active_root


router = APIRouter(prefix="/api/projects/{project_id}/jianying-export", tags=["jianying-export"])


class JianyingExportBody(BaseModel):
    episodeId: str
    outputRoot: str
    draftName: str
    width: int = 1920
    height: int = 1080
    fps: int = 30


@router.post("/preview")
async def post_jianying_preview(project_id: str, body: JianyingExportBody):
    try:
        return preview_jianying_export(require_active_root(), project_id, body.episodeId, body.outputRoot, body.draftName)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("")
async def post_jianying_export(project_id: str, body: JianyingExportBody):
    try:
        return export_jianying_draft(require_active_root(), project_id, body.episodeId, body.outputRoot, body.draftName, body.width, body.height, body.fps)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")
