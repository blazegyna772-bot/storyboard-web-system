from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AssetReviewBundle(BaseModel):
    records: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    trueSources: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)


class AssetExtractExecution(BaseModel):
    kind: str
    mode: str
    resumedChapters: list[str] = Field(default_factory=list)
    executedChapters: list[str] = Field(default_factory=list)


class AssetExtractResult(BaseModel):
    bundle: AssetReviewBundle
    execution: AssetExtractExecution


class AssetPromptGenerateRequest(BaseModel):
    targetVersionIds: list[str] = Field(default_factory=list)
    feedbackByVersion: dict[str, str] = Field(default_factory=dict)


class AssetPromptGenerateResult(BaseModel):
    bundle: AssetReviewBundle
    generatedVersionIds: list[str] = Field(default_factory=list)


class AssetImageGenerateRequest(BaseModel):
    kind: str
    assetId: str
    prompt: str


class AssetProductionSaveRequest(BaseModel):
    episodeId: str = ""
    usageAssignments: list[dict[str, Any]] = Field(default_factory=list)
    stateEvents: list[dict[str, Any]] = Field(default_factory=list)


class EpisodeAssetCompileRequest(BaseModel):
    episodeId: str


class AssetUsageSuggestRequest(BaseModel):
    episodeId: str


class SeriesAssetCatalogSaveRequest(BaseModel):
    revision: int = 0
    assets: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    changeNote: str = "人工修订正式资产目录"


class SeriesAssetCatalogDeleteRequest(BaseModel):
    revision: int = 0
    kind: str
    assetId: str
    versionId: str = ""


class SeriesAssetReferenceImageUploadRequest(BaseModel):
    revision: int = 0
    kind: str
    assetId: str
    versionId: str
    filename: str
    dataUrl: str


class SeriesAssetPromptRequest(BaseModel):
    revision: int = 0
    kind: str
    assetId: str
    versionId: str


class SeriesAssetImageGenerateRequest(SeriesAssetPromptRequest):
    presetId: str = ""
