from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from server.assets.models import AssetImageGenerateRequest, AssetProductionSaveRequest, AssetPromptGenerateRequest, AssetReviewBundle, AssetUsageSuggestRequest, EpisodeAssetCompileRequest, SeriesAssetCatalogDeleteRequest, SeriesAssetCatalogSaveRequest, SeriesAssetReferenceImageUploadRequest, SeriesAssetPromptRequest, SeriesAssetImageGenerateRequest
from server.assets.production import compile_episode_asset_snapshot, read_asset_production_slice, save_asset_production_documents, suggest_episode_asset_usage
from server.assets.series_catalog import attach_series_asset_reference_image, delete_series_asset_item, read_series_asset_catalog, save_series_asset_catalog, generate_series_asset_prompt, generate_series_asset_image
from server.assets.service import delete_asset_candidate_image, extract_chapter_asset_records, generate_asset_image, generate_character_asset_prompts, get_asset_image_path, get_project_base, read_asset_bundle, select_asset_image_and_confirm, store_asset_image, write_asset_bundle
from server.image_providers.service import ImageProviderError
from server.projects.service import require_active_root

router = APIRouter(prefix="/api/projects/{project_id}/assets", tags=["assets"])


class AssetImageUploadBody(BaseModel):
    kind: str
    assetId: str
    filename: str
    dataUrl: str


class AssetImageSelectBody(BaseModel):
    kind: str
    assetId: str
    sourcePath: str


class AssetImageDeleteBody(BaseModel):
    sourcePath: str


class AssetExtractBody(BaseModel):
    kind: Literal["characters", "scenes", "props"]
    mode: Literal["preserve", "overwrite"] = "preserve"


@router.get("")
async def get_project_assets(project_id: str):
    try:
        root = require_active_root()
        return read_asset_bundle(root, project_id).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.put("")
async def save_project_assets(project_id: str, bundle: AssetReviewBundle):
    try:
        root = require_active_root()
        return write_asset_bundle(root, project_id, bundle).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.get("/series-catalog")
async def get_series_asset_catalog(project_id: str):
    try:
        return read_series_asset_catalog(require_active_root(), project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="正式资产目录尚未生成")


@router.put("/series-catalog")
async def put_series_asset_catalog(project_id: str, body: SeriesAssetCatalogSaveRequest):
    try:
        return save_series_asset_catalog(
            require_active_root(),
            project_id,
            body.assets,
            body.revision,
            body.changeNote,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409 if "已被其他修改" in str(exc) else 400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="正式资产目录尚未生成")


@router.post("/series-catalog/delete")
async def delete_series_asset_catalog_item(project_id: str, body: SeriesAssetCatalogDeleteRequest):
    try:
        return delete_series_asset_item(
            require_active_root(),
            project_id,
            body.kind,
            body.assetId,
            body.versionId,
            body.revision,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409 if "已被其他修改" in str(exc) else 400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="正式资产目录尚未生成")


@router.post("/series-catalog/images")
async def upload_series_asset_catalog_image(project_id: str, body: SeriesAssetReferenceImageUploadRequest):
    root = require_active_root()
    stored = None
    try:
        stored = store_asset_image(root, project_id, body.kind, body.assetId, body.filename, body.dataUrl)
        stored["added_at"] = datetime.now(timezone.utc).isoformat()
        return attach_series_asset_reference_image(
            root,
            project_id,
            body.kind,
            body.assetId,
            body.versionId,
            stored,
            body.revision,
        )
    except ValueError as exc:
        if stored and stored.get("path"):
            try:
                (get_project_base(root, project_id) / str(stored["path"])).unlink(missing_ok=True)
            except (OSError, ValueError):
                pass
        raise HTTPException(status_code=409 if "已被其他修改" in str(exc) else 400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="正式资产目录尚未生成")

@router.post("/series-catalog/prompt")
async def generate_series_asset_catalog_prompt(project_id: str, body: SeriesAssetPromptRequest):
    try:
        return await generate_series_asset_prompt(require_active_root(), project_id, body.kind, body.assetId, body.versionId, body.revision)
    except ValueError as exc:
        raise HTTPException(status_code=409 if "已被其他修改" in str(exc) else 400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="正式资产目录尚未生成")

@router.post("/series-catalog/images/generate")
async def generate_series_asset_catalog_image(project_id: str, body: SeriesAssetImageGenerateRequest):
    try:
        return await generate_series_asset_image(require_active_root(), project_id, body.kind, body.assetId, body.versionId, body.revision, body.presetId)
    except ImageProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409 if "已被其他修改" in str(exc) else 400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="正式资产目录尚未生成")


@router.get("/production")
async def get_project_asset_production(project_id: str, episodeId: str = ""):
    try:
        root = require_active_root()
        return read_asset_production_slice(root, project_id, episodeId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.put("/production")
async def save_project_asset_production(project_id: str, body: AssetProductionSaveRequest):
    try:
        root = require_active_root()
        return save_asset_production_documents(
            root,
            project_id,
            body.usageAssignments,
            body.stateEvents,
            body.episodeId,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/production/compile")
async def compile_project_episode_assets(project_id: str, body: EpisodeAssetCompileRequest):
    try:
        root = require_active_root()
        return compile_episode_asset_snapshot(root, project_id, body.episodeId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/production/suggest")
async def suggest_project_episode_assets(project_id: str, body: AssetUsageSuggestRequest):
    try:
        root = require_active_root()
        return suggest_episode_asset_usage(root, project_id, body.episodeId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/extract/chapters")
async def extract_project_chapter_assets(project_id: str, body: AssetExtractBody | None = None):
    try:
        if body is None:
            raise ValueError("请选择要提取的资产类别")
        root = require_active_root()
        return (await extract_chapter_asset_records(root, project_id, body.kind, body.mode)).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/prompts/characters/generate")
async def generate_project_character_prompts(project_id: str, body: AssetPromptGenerateRequest):
    try:
        root = require_active_root()
        return (await generate_character_asset_prompts(
            root,
            project_id,
            body.targetVersionIds,
            body.feedbackByVersion,
        )).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")

@router.post("/images")
async def upload_project_asset_image(project_id: str, body: AssetImageUploadBody):
    try:
        root = require_active_root()
        return store_asset_image(root, project_id, body.kind, body.assetId, body.filename, body.dataUrl)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post("/images/select")
async def select_project_asset_image(project_id: str, body: AssetImageSelectBody):
    try:
        root = require_active_root()
        return select_asset_image_and_confirm(root, project_id, body.kind, body.assetId, body.sourcePath)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Image not found")


@router.post("/images/delete-candidate")
async def delete_project_asset_candidate_image(project_id: str, body: AssetImageDeleteBody):
    try:
        root = require_active_root()
        return delete_asset_candidate_image(root, project_id, body.sourcePath)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Image not found")


@router.post("/images/generate")
async def generate_project_asset_image(project_id: str, body: AssetImageGenerateRequest):
    try:
        root = require_active_root()
        return await generate_asset_image(root, project_id, body.kind, body.assetId, body.prompt)
    except ImageProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Project not found")


@router.get("/images/{bucket}/{kind}/{filename}")
async def get_project_asset_image(project_id: str, bucket: str, kind: str, filename: str):
    try:
        root = require_active_root()
        return FileResponse(get_asset_image_path(root, project_id, bucket, kind, filename))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Image not found")
