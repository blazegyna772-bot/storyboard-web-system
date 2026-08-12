from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from server.deployment_preview.service import build_project_deployment_preview
from server.projects.service import require_active_root
from server.projects.service import read_project
from server.typetale_snapshot.service import build_snapshot_diff


router = APIRouter(prefix="/api/typetale-snapshot", tags=["typetale-snapshot"])


class SnapshotBody(BaseModel):
    host: dict = Field(default_factory=dict)
    selectedEpisodeId: str = ""


@router.post("/{project_id}/diff")
async def diff_snapshot(project_id: str, body: SnapshotBody):
    root = require_active_root()
    read_project(root, project_id, include_script=False)
    preview = build_project_deployment_preview(project_id)
    preview["selectedEpisodeId"] = body.selectedEpisodeId
    return build_snapshot_diff(preview, body.host)
