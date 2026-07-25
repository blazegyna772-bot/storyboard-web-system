from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ScriptFormatCheckBody(BaseModel):
    script: str


class ScriptFormatEdit(BaseModel):
    startLine: str
    endLine: str
    sourceText: str
    replacement: str


class ScriptFormatEpisodeResult(BaseModel):
    episodeId: str
    title: str = ""
    status: Literal["pass", "fail"]
    originalScript: str
    formattedScript: str
    edits: list[ScriptFormatEdit] = Field(default_factory=list)
    manuallyEdited: bool = False


class ScriptFormatCheckResult(BaseModel):
    status: Literal["pass", "fail"]
    sourceMode: Literal["formatted", "original"] = "formatted"
    checkPerformed: bool = True
    originalScript: str
    formattedScript: str
    edits: list[ScriptFormatEdit] = Field(default_factory=list)
    promptId: str = ""
    savedAt: str = ""
    episodes: list[ScriptFormatEpisodeResult] = Field(default_factory=list)


class SaveScriptFormatDraftBody(BaseModel):
    script: str


class AdoptScriptFormatEpisode(BaseModel):
    episodeId: str
    script: str


class AdoptProjectScriptFormatBody(BaseModel):
    episodes: list[AdoptScriptFormatEpisode]
    promptId: str = ""
