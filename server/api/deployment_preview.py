from __future__ import annotations

from fastapi import APIRouter, HTTPException

from server.deployment_preview.service import build_project_deployment_preview


router = APIRouter(prefix="/api/deployment-preview", tags=["deployment-preview"])


@router.get("/{project_id}")
async def get_deployment_preview(project_id: str):
    try:
        return build_project_deployment_preview(project_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")
