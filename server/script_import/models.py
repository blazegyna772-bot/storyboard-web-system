from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ScriptImportBody(BaseModel):
    filename: str
    dataUrl: str


class ScriptImportResult(BaseModel):
    filename: str
    sourceFormat: Literal["txt", "md", "docx"]
    text: str
    characterCount: int
    warnings: list[str] = Field(default_factory=list)
