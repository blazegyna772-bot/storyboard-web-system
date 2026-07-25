from __future__ import annotations

from fastapi import APIRouter, HTTPException

from server.script_import.models import ScriptImportBody
from server.script_import.service import convert_script_file


router = APIRouter(prefix="/api/script-import", tags=["script-import"])


@router.post("/convert")
async def convert_script(body: ScriptImportBody):
    try:
        return convert_script_file(body.filename, body.dataUrl).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
