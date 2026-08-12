from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


WorkflowNodeId = Literal[
    "story_map",
    "character_summary",
    "continuity",
    "chapter_summary",
    "episode_summary",
    "scene_summary",
    "storyboard_design",
    "video_prompt",
]


class StrictWorkflowOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ScopedProductionContext(StrictWorkflowOutput):
    target: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    note: str = Field(min_length=1)


class StoryMapChapter(StrictWorkflowOutput):
    chapter_id: str = ""
    episode_range: str = Field(min_length=1)
    chapter_note: str = Field(min_length=1)
    visual_note: str = Field(min_length=1)


class StoryMapOutput(StrictWorkflowOutput):
    series_narrative: str = Field(min_length=1)
    genre_analysis: str = Field(min_length=1)
    world_setting_analysis: str = Field(min_length=1)
    art_direction_analysis: str = Field(min_length=1)
    director_direction_analysis: str = Field(min_length=1)
    style_pack_guidance: str = Field(min_length=1)
    chapter_map: list[StoryMapChapter] = Field(min_length=1)


class CharacterConstraintsOutput(StrictWorkflowOutput):
    character_constraints: list[ScopedProductionContext] = Field(default_factory=list)


class VisualContinuityOutput(StrictWorkflowOutput):
    visual_continuity: list[ScopedProductionContext] = Field(default_factory=list)


class ChapterContextOutput(StrictWorkflowOutput):
    chapter_id: str = ""
    episode_range: str = ""
    production_context: list[ScopedProductionContext] = Field(default_factory=list)


class WorkflowNode(BaseModel):
    id: WorkflowNodeId
    title: str
    page: Literal["planning", "storyboard", "video"]
    scope: str
    inputSummary: str
    outputSummary: str
    promptPath: str
    dependsOn: list[WorkflowNodeId] = Field(default_factory=list)


class WorkflowArtifact(BaseModel):
    nodeId: WorkflowNodeId
    title: str
    status: Literal["idle", "running", "done", "error"] = "idle"
    updatedAt: str = ""
    inputSummary: str = ""
    output: dict[str, Any] = Field(default_factory=dict)
    rawText: str = ""
    error: str = ""
    reviewStatus: Literal["unreviewed", "confirmed", "stale"] = "unreviewed"
    confirmedAt: str = ""
    reviewNote: str = ""


class WorkflowSceneRef(BaseModel):
    sceneId: str
    title: str


class WorkflowEpisodeRef(BaseModel):
    episodeId: str
    title: str
    scenes: list[WorkflowSceneRef] = Field(default_factory=list)


class WorkflowState(BaseModel):
    projectId: str
    nodes: list[WorkflowNode]
    episodes: list[WorkflowEpisodeRef] = Field(default_factory=list)
    artifacts: dict[str, WorkflowArtifact] = Field(default_factory=dict)
    videoBlockCount: int = 0


class RunWorkflowNodeBody(BaseModel):
    nodeId: WorkflowNodeId
    episodeId: str | None = None
    sceneId: str | None = None
    chapterId: str | None = None
    blockId: str | None = None
    blockStart: str | None = None
    blockEnd: str | None = None
    executionMode: Literal["integrated", "separate"] = "separate"
    maxTokens: int | None = None
    targetChapterCount: int | None = None


class RunWorkflowAllBody(BaseModel):
    nodeIds: list[WorkflowNodeId] = Field(default_factory=list)
    episodeId: str | None = None
    sceneId: str | None = None
    chapterId: str | None = None
    chapterIds: list[str] = Field(default_factory=list)
    executionMode: Literal["integrated", "separate"] = "separate"
    maxTokens: int | None = None
    targetChapterCount: int | None = None


class UpdateWorkflowArtifactBody(BaseModel):
    output: dict[str, Any] = Field(default_factory=dict)
    rawText: str = ""
    chapterId: str | None = None
    episodeId: str | None = None
    sceneId: str | None = None


class ReviewWorkflowArtifactBody(BaseModel):
    confirmed: bool = True
    note: str = ""
    chapterId: str | None = None
    episodeId: str | None = None
    sceneId: str | None = None
