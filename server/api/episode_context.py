from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from server.episode_context.service import compile_episode_context, read_episode_context_slice
from server.projects.service import require_active_root


router = APIRouter(prefix="/api/projects/{project_id}/episode-context", tags=["episode-context"])


class CompileEpisodeContextBody(BaseModel):
    episodeId: str


@router.get("")
async def get_episode_context(project_id: str, episodeId: str = ""):
    try:
        return read_episode_context_slice(require_active_root(), project_id, episodeId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/compile")
async def compile_project_episode_context(project_id: str, body: CompileEpisodeContextBody):
    try:
        return compile_episode_context(require_active_root(), project_id, body.episodeId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")
