from __future__ import annotations

from fastapi import APIRouter, HTTPException

from server.script_check.models import AdoptProjectScriptFormatBody, SaveScriptFormatDraftBody, ScriptFormatCheckBody
from server.script_check.service import (
    adopt_project_script_format,
    check_project_script_format,
    check_script_format,
    load_project_script_check,
    retry_project_script_episode,
    save_project_script_draft,
    use_source_episodes_as_truth,
)


router = APIRouter(prefix="/api/script-check", tags=["script-check"])


@router.post("/format")
async def format_script(body: ScriptFormatCheckBody):
    try:
        return (await check_script_format(body.script)).model_dump()
    except HTTPException:
        raise
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/projects/{project_id}")
async def get_project_script_check(project_id: str):
    try:
        result = load_project_script_check(project_id)
        return {"result": result.model_dump() if result else None}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/projects/{project_id}/format")
async def format_project_script(project_id: str):
    try:
        return {"result": (await check_project_script_format(project_id)).model_dump()}
    except HTTPException:
        raise
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/projects/{project_id}/episodes/{episode_id}/retry")
async def retry_project_episode(project_id: str, episode_id: str):
    try:
        return {"episode": (await retry_project_script_episode(project_id, episode_id)).model_dump()}
    except HTTPException:
        raise
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/projects/{project_id}/adopt")
async def adopt_project_script(project_id: str, body: AdoptProjectScriptFormatBody):
    try:
        drafts = [episode.model_dump() for episode in body.episodes]
        return {"result": adopt_project_script_format(project_id, drafts, body.promptId).model_dump()}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/projects/{project_id}/use-source")
async def use_project_source(project_id: str):
    try:
        return {"result": use_source_episodes_as_truth(project_id).model_dump()}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.put("/projects/{project_id}/drafts/{episode_id}")
async def save_project_draft(project_id: str, episode_id: str, body: SaveScriptFormatDraftBody):
    try:
        return {"result": save_project_script_draft(project_id, episode_id, body.script).model_dump()}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
