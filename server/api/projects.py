from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Literal

from server.projects.models import StoryboardProject
from server.projects.service import (
    activate_root,
    add_root,
    create_project_record,
    delete_project,
    get_root_state,
    list_projects,
    read_project,
    remove_root,
    require_active_root,
    summarize_project,
    get_project_cover_path,
    store_project_cover,
    write_project,
)

router = APIRouter(prefix="/api/projects", tags=["projects"])


class RootBody(BaseModel):
    rootPath: str


class CreateProjectBody(BaseModel):
    name: str = ""
    options: dict = {}


class SaveProjectBody(BaseModel):
    project: StoryboardProject
    sourceUpdateMode: Literal["replace", "incremental"] = "replace"


class ProjectCoverBody(BaseModel):
    filename: str
    dataUrl: str


@router.get("/roots")
async def roots():
    return get_root_state().model_dump()


@router.post("/roots")
async def create_root(body: RootBody):
    return add_root(body.rootPath).model_dump()


@router.post("/roots/active")
async def set_active_root(body: RootBody):
    return activate_root(body.rootPath).model_dump()


@router.post("/roots/remove")
async def delete_root(body: RootBody):
    return remove_root(body.rootPath).model_dump()


@router.get("")
async def projects():
    try:
        root = require_active_root()
        return {"projects": [summarize_project(project) for project in list_projects(root)]}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("")
async def create_project(body: CreateProjectBody):
    try:
        root = require_active_root()
        project = create_project_record(body.name, body.options)
        return {"project": write_project(root, project).model_dump()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{project_id}")
async def get_project(project_id: str):
    try:
        root = require_active_root()
        return {"project": read_project(root, project_id, include_script=True).model_dump()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.put("/{project_id}")
async def save_project(project_id: str, body: SaveProjectBody):
    if body.project.projectId != project_id:
        raise HTTPException(status_code=400, detail="Project id mismatch")
    try:
        root = require_active_root()
        return {"project": write_project(root, body.project, body.sourceUpdateMode).model_dump()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{project_id}/cover")
async def upload_project_cover(project_id: str, body: ProjectCoverBody):
    try:
        root = require_active_root()
        return {"project": store_project_cover(root, project_id, body.filename, body.dataUrl).model_dump()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.get("/{project_id}/cover/{filename}")
async def get_project_cover(project_id: str, filename: str):
    try:
        root = require_active_root()
        return FileResponse(get_project_cover_path(root, project_id, filename))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Cover not found")


@router.delete("/{project_id}")
async def remove_project(project_id: str):
    try:
        root = require_active_root()
        delete_project(root, project_id)
        return {"ok": True}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")
