from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from server.episode_panels.service import compile_episode_panels, compile_generation_packages, generate_panel_prompts, read_episode_panels_slice, save_episode_panels
from server.projects.service import require_active_root


router = APIRouter(prefix="/api/projects/{project_id}/episode-panels", tags=["episode-panels"])


class EpisodePanelsBody(BaseModel):
    episodeId: str


class SaveEpisodePanelsBody(BaseModel):
    episodeId: str
    panels: list[dict[str, Any]] = Field(default_factory=list)


class GeneratePanelPromptsBody(BaseModel):
    episodeId: str
    panelIds: list[str] = Field(default_factory=list)
    feedbackByPanel: dict[str, str] = Field(default_factory=dict)


@router.get("")
async def get_episode_panels(project_id: str, episodeId: str):
    try:
        return read_episode_panels_slice(require_active_root(), project_id, episodeId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/compile")
async def compile_project_episode_panels(project_id: str, body: EpisodePanelsBody):
    try:
        return compile_episode_panels(require_active_root(), project_id, body.episodeId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.put("")
async def save_project_episode_panels(project_id: str, body: SaveEpisodePanelsBody):
    try:
        return save_episode_panels(require_active_root(), project_id, body.episodeId, body.panels)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/prompts/generate")
async def generate_project_panel_prompts(project_id: str, body: GeneratePanelPromptsBody):
    try:
        return await generate_panel_prompts(require_active_root(), project_id, body.episodeId, body.panelIds, body.feedbackByPanel)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/generation-packages/compile")
async def compile_project_generation_packages(project_id: str, body: EpisodePanelsBody):
    try:
        return compile_generation_packages(require_active_root(), project_id, body.episodeId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")
