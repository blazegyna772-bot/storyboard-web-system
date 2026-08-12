from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from server.api.projects import router as projects_router
from server.api.rulepacks import router as rulepacks_router
from server.api.settings import router as settings_router
from server.api.logs import router as logs_router
from server.api.llm import router as llm_router
from server.api.system import router as system_router
from server.api.assets import router as assets_router
from server.api.story_workflow import router as story_workflow_router
from server.api.script_check import router as script_check_router
from server.api.script_import import router as script_import_router
from server.api.deployment_preview import router as deployment_preview_router
from server.api.typetale_snapshot import router as typetale_snapshot_router
from server.api.episode_context import router as episode_context_router
from server.api.episode_panels import router as episode_panels_router
from server.api.panel_media import router as panel_media_router
from server.api.delivery import router as delivery_router
from server.api.video_generation import router as video_generation_router
from server.api.jianying_export import router as jianying_export_router
from server.api.agent_runtime import router as agent_runtime_router

app = FastAPI(title="Script Storyboard Backend", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^http://(localhost|127\.0\.0\.1):\d+$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(projects_router)
app.include_router(rulepacks_router)
app.include_router(settings_router)
app.include_router(logs_router)
app.include_router(llm_router)
app.include_router(system_router)
app.include_router(assets_router)
app.include_router(story_workflow_router)
app.include_router(script_check_router)
app.include_router(script_import_router)
app.include_router(deployment_preview_router)
app.include_router(typetale_snapshot_router)
app.include_router(episode_context_router)
app.include_router(episode_panels_router)
app.include_router(panel_media_router)
app.include_router(delivery_router)
app.include_router(video_generation_router)
app.include_router(jianying_export_router)
app.include_router(agent_runtime_router)


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "script-storyboard-backend"}
