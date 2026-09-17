from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ScriptFormatCheckBody(BaseModel):
    script: str


class ScriptFormatEpisodeResult(BaseModel):
    episodeId: str
    title: str = ""
    status: Literal["pass", "fail"]
    changed: bool = False
    validationIssues: list[str] = Field(default_factory=list)
    llmError: str = ""
    originalScript: str
    formattedScript: str
    manuallyEdited: bool = False
    sourceMode: Literal["formatted", "original"] = "formatted"
    checkPerformed: bool = True


class ScriptFormatCheckResult(BaseModel):
    status: Literal["pass", "fail"]
    validationIssues: list[str] = Field(default_factory=list)
    sourceMode: Literal["formatted", "original"] = "formatted"
    checkPerformed: bool = True
    originalScript: str
    formattedScript: str
    promptId: str = ""
    savedAt: str = ""
    episodes: list[ScriptFormatEpisodeResult] = Field(default_factory=list)


class SaveScriptFormatDraftBody(BaseModel):
    script: str


class AdoptScriptFormatEpisode(BaseModel):
    episodeId: str
    script: str
    llmError: str = ""


class AdoptProjectScriptFormatBody(BaseModel):
    episodes: list[AdoptScriptFormatEpisode]
    promptId: str = ""
