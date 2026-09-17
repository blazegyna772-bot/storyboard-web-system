from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from server.agent_runtime.service import acknowledge_current_asset_catalog, append_agent_chat_message, chat_session_path, codex_capabilities, create_agent_chat_session, create_agent_run, execute_agent_chat_turn, execute_agent_run, get_agent_chat_session, get_agent_run, get_formal_series_artifact, get_series_pipeline_state, list_agent_chat_sessions, list_agent_runs, resolve_continuity_conflicts, review_agent_run, save_formal_project_art_direction, save_formal_project_direction, save_formal_screenplay_analysis, utc_now
from server.assets.service import get_project_base
from server.projects.service import require_active_root
from server.storage.json_io import write_json


router = APIRouter(prefix="/api/projects/{project_id}/agent-runtime", tags=["agent-runtime"])
ACTIVE_RUNS: set[str] = set()
BACKGROUND_TASKS: set[asyncio.Task] = set()
RUN_TASKS: dict[str, asyncio.Task] = {}
CHAT_TASKS: dict[str, asyncio.Task] = {}


class CreateAgentRunBody(BaseModel):
    stage: str
    episodeId: str
    panelId: str = ""
    instruction: str = ""
    model: str = ""
    baseRunId: str = ""
    freshStart: bool = False


class ReviewAgentRunBody(BaseModel):
    stage: str
    confirmed: bool


class ConflictResolutionBody(BaseModel):
    conflictId: str
    decision: str
    selectedTargetRef: str = ""
    effectiveSceneId: str = ""
    resultingState: str = ""


class ResolveConflictsBody(BaseModel):
    resolutions: list[ConflictResolutionBody]


class CreateChatSessionBody(BaseModel):
    stage: str = "series-screenplay"
    title: str = ""


class ChatContextBody(BaseModel):
    projectName: str = ""
    stage: str = ""
    stageLabel: str = ""
    assetId: str = ""
    assetName: str = ""
    versionId: str = ""
    versionName: str = ""
    sceneId: str = ""
    focusPath: str = ""
    focusLabel: str = ""


class SendChatMessageBody(BaseModel):
    content: str
    context: ChatContextBody


class SaveScreenplayAnalysisBody(BaseModel):
    artifact: dict


class SaveProjectDirectionBody(BaseModel):
    artifact: dict


class SaveProjectArtDirectionBody(BaseModel):
    artifact: dict
    runId: str = ""


@router.get("/capabilities")
async def get_agent_capabilities(project_id: str):
    return await codex_capabilities()


@router.get("/runs")
async def get_agent_runs(project_id: str, stage: str = ""):
    try:
        return {"runs": list_agent_runs(require_active_root(), project_id, stage)}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.get("/series-state")
async def get_series_state(project_id: str):
    try:
        return get_series_pipeline_state(require_active_root(), project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.get("/series-artifacts/{artifact_name}")
async def get_series_artifact(project_id: str, artifact_name: str):
    try:
        return get_formal_series_artifact(require_active_root(), project_id, artifact_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="全集正式产物尚未生成")


@router.post("/series-artifacts/asset-catalog/acknowledge-current")
async def post_acknowledge_current_asset_catalog(project_id: str):
    try:
        return acknowledge_current_asset_catalog(require_active_root(), project_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="正式资产目录尚未生成")


@router.put("/series-artifacts/screenplay-analysis")
async def put_screenplay_analysis(project_id: str, body: SaveScreenplayAnalysisBody):
    try:
        return save_formal_screenplay_analysis(require_active_root(), project_id, body.artifact)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="全集正式产物尚未生成")


@router.put("/series-artifacts/project-direction")
async def put_project_direction(project_id: str, body: SaveProjectDirectionBody):
    try:
        return save_formal_project_direction(require_active_root(), project_id, body.artifact)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="全集正式产物尚未生成")


@router.put("/series-artifacts/project-art-direction")
async def put_project_art_direction(project_id: str, body: SaveProjectArtDirectionBody):
    try:
        return save_formal_project_art_direction(require_active_root(), project_id, body.artifact, body.runId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Agent Run 不存在")


@router.get("/chat/sessions")
async def get_chat_sessions(project_id: str):
    try:
        return {"sessions": list_agent_chat_sessions(require_active_root(), project_id)}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/chat/sessions", status_code=201)
async def post_chat_session(project_id: str, body: CreateChatSessionBody):
    try:
        return create_agent_chat_session(require_active_root(), project_id, body.stage, body.title)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/chat/sessions/{session_id}")
async def get_chat_session(project_id: str, session_id: str):
    try:
        record = get_agent_chat_session(require_active_root(), project_id, session_id)
        if record.get("status") in {"queued", "running"} and session_id not in CHAT_TASKS:
            record.update({"status": "failed", "updatedAt": utc_now(), "error": "上次 Agent 回答已中断，请重新发送。"})
            write_json(chat_session_path(get_project_base(require_active_root(), project_id), session_id), record)
        return record
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Agent Chat not found")


@router.post("/chat/sessions/{session_id}/messages", status_code=202)
async def post_chat_message(project_id: str, session_id: str, body: SendChatMessageBody):
    capabilities = await codex_capabilities()
    if not capabilities["runnable"]:
        raise HTTPException(status_code=503, detail=capabilities["blockedReason"])
    if session_id in CHAT_TASKS:
        raise HTTPException(status_code=409, detail="当前对话正在回答。")
    try:
        record = append_agent_chat_message(require_active_root(), project_id, session_id, body.content, body.context.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Agent Chat not found")

    async def execute():
        await execute_agent_chat_turn(require_active_root(), project_id, session_id, capabilities["executable"])

    task = asyncio.create_task(execute())
    CHAT_TASKS[session_id] = task
    task.add_done_callback(lambda _done: CHAT_TASKS.pop(session_id, None))
    return record


@router.post("/chat/sessions/{session_id}/cancel")
async def cancel_chat_message(project_id: str, session_id: str):
    task = CHAT_TASKS.get(session_id)
    if task is not None:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    try:
        return get_agent_chat_session(require_active_root(), project_id, session_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Agent Chat not found")


@router.get("/runs/{stage}/{run_id}")
async def get_agent_run_detail(project_id: str, stage: str, run_id: str):
    try:
        return get_agent_run(require_active_root(), project_id, stage, run_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Agent Run not found")


@router.post("/runs", status_code=202)
async def post_agent_run(project_id: str, body: CreateAgentRunBody):
    capabilities = await codex_capabilities()
    if not capabilities["runnable"]:
        raise HTTPException(status_code=503, detail=capabilities["blockedReason"])
    active_key = f"{project_id}:{body.stage}:{body.episodeId}"
    if active_key in ACTIVE_RUNS:
        raise HTTPException(status_code=409, detail="当前阶段已有 Agent Run 正在执行。")
    try:
        record = create_agent_run(
            require_active_root(),
            project_id,
            body.stage,
            body.episodeId,
            body.panelId,
            body.instruction,
            body.model,
            base_run_id=body.baseRunId,
            fresh_start=body.freshStart,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    ACTIVE_RUNS.add(active_key)

    async def execute():
        try:
            await execute_agent_run(require_active_root(), project_id, body.stage, record["runId"], capabilities["executable"])
        finally:
            ACTIVE_RUNS.discard(active_key)

    task = asyncio.create_task(execute())
    BACKGROUND_TASKS.add(task)
    RUN_TASKS[record["runId"]] = task
    def cleanup(done: asyncio.Task):
        BACKGROUND_TASKS.discard(done)
        RUN_TASKS.pop(record["runId"], None)
    task.add_done_callback(cleanup)
    return record


@router.post("/runs/{stage}/{run_id}/cancel")
async def cancel_agent_run(project_id: str, stage: str, run_id: str):
    try:
        record = get_agent_run(require_active_root(), project_id, stage, run_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Agent Run not found")
    if record.get("status") not in {"queued", "running"}:
        return record
    task = RUN_TASKS.get(run_id)
    if task is None:
        raise HTTPException(status_code=409, detail="运行进程已中断，请重新启动本阶段。")
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    return get_agent_run(require_active_root(), project_id, stage, run_id)


@router.put("/runs/{stage}/{run_id}/review")
async def put_agent_run_review(project_id: str, stage: str, run_id: str, body: ReviewAgentRunBody):
    if body.stage != stage:
        raise HTTPException(status_code=400, detail="阶段不一致。")
    try:
        return review_agent_run(require_active_root(), project_id, stage, run_id, body.confirmed)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Agent Run not found")


@router.put("/runs/{stage}/{run_id}/conflict-resolutions")
async def put_agent_run_conflict_resolutions(project_id: str, stage: str, run_id: str, body: ResolveConflictsBody):
    try:
        return resolve_continuity_conflicts(
            require_active_root(), project_id, stage, run_id, [row.model_dump() for row in body.resolutions]
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Agent Run not found")
