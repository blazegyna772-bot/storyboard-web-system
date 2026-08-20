from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class BackendRoot(BaseModel):
    rootName: str
    rootPath: str
    isActive: bool


class RootState(BaseModel):
    roots: list[BackendRoot]
    activeRootPath: str = ""


class AnalysisOptions(BaseModel):
    aspectRatio: Literal["9:16", "16:9", "1:1", "4:3", "2.39:1"] = "9:16"
    contentType: Literal["短剧", "剧集", "电影", "短片", "广告"] = "短剧"
    contentLanguage: Literal["zh-CN", "en-US"] = "zh-CN"
    visualStandard: Literal["", "live_action", "3d_guoman", "2d_animation"] = ""

    model_config = {"extra": "ignore"}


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
