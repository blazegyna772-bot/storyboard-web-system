from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class BackendRoot(BaseModel):
    rootName: str
    rootPath: str
    isActive: bool


class RootState(BaseModel):
    roots: list[BackendRoot]
    activeRootPath: str = ""


class AnalysisOptions(BaseModel):
    genreProfile: str = ""
    directorProfile: str = ""
    targetShotSeconds: int = 15
    aspectRatio: str = "9:16"
    contentType: str = "短剧"
    contentLanguage: str = "zh-CN"
    scriptPreparationMode: str = "production_ready"

    model_config = {"extra": "allow"}


class StoryboardProject(BaseModel):
    projectId: str
    name: str
    folderName: str | None = None
    rootName: str | None = None
    createdAt: str = ""
    updatedAt: str
    description: str = ""
    owner: str = ""
    status: str = "制作中"
    coverImage: str = ""
    script: str = ""
    options: dict[str, Any] = Field(default_factory=dict)
    analysis: dict[str, Any] = Field(default_factory=dict)
    stats: dict[str, Any] = Field(default_factory=dict)

    model_config = {"extra": "allow"}
