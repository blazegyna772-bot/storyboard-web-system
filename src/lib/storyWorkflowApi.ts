import { backendRequest } from "./backendApi";

export type StoryWorkflowNodeId =
  | "story_map"
  | "character_summary"
  | "continuity"
  | "chapter_summary"
  | "episode_summary"
  | "scene_summary"
  | "storyboard_design"
  | "video_prompt";

export interface StoryWorkflowNode {
  id: StoryWorkflowNodeId;
  title: string;
  page: "planning" | "storyboard" | "video";
  scope: string;
  inputSummary: string;
  outputSummary: string;
  promptPath: string;
  dependsOn: StoryWorkflowNodeId[];
}

export interface StoryWorkflowArtifact {
  nodeId: StoryWorkflowNodeId;
  title: string;
  status: "idle" | "running" | "done" | "error";
  updatedAt: string;
  inputSummary: string;
  output: Record<string, unknown>;
  rawText: string;
  error: string;
  reviewStatus: "unreviewed" | "confirmed" | "stale";
  confirmedAt: string;
  reviewNote: string;
}

export interface StoryWorkflowSceneRef {
  sceneId: string;
  title: string;
}

export interface StoryWorkflowEpisodeRef {
  episodeId: string;
  title: string;
  scenes: StoryWorkflowSceneRef[];
}

export interface StoryWorkflowState {
  projectId: string;
  nodes: StoryWorkflowNode[];
  episodes: StoryWorkflowEpisodeRef[];
  artifacts: Partial<Record<StoryWorkflowNodeId, StoryWorkflowArtifact>>;
  videoBlockCount: number;
}

export interface RunStoryWorkflowNodeInput {
  nodeId: StoryWorkflowNodeId;
  episodeId?: string;
  sceneId?: string;
  chapterId?: string;
  chapterIds?: string[];
  blockId?: string;
  blockStart?: string;
  blockEnd?: string;
  executionMode?: "integrated" | "separate";
  maxTokens?: number;
  targetChapterCount?: number;
}

export function loadStoryWorkflowState(projectId: string) {
  return backendRequest<StoryWorkflowState>(`/api/story-workflow/${encodeURIComponent(projectId)}`);
}

export function loadStoryWorkflowArtifact(
  projectId: string,
  nodeId: StoryWorkflowNodeId,
  input: { chapterId?: string; episodeId?: string; sceneId?: string } = {},
) {
  const params = new URLSearchParams();
  if (input.chapterId) params.set("chapterId", input.chapterId);
  if (input.episodeId) params.set("episodeId", input.episodeId);
  if (input.sceneId) params.set("sceneId", input.sceneId);
  const query = params.toString() ? `?${params.toString()}` : "";
  return backendRequest<{ artifact: StoryWorkflowArtifact | null }>(`/api/story-workflow/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(nodeId)}${query}`);
}

export function runStoryWorkflowNode(projectId: string, input: RunStoryWorkflowNodeInput) {
  return backendRequest<{ artifact: StoryWorkflowArtifact }>(`/api/story-workflow/${encodeURIComponent(projectId)}/run`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function runStoryWorkflowAll(projectId: string, input: RunStoryWorkflowNodeInput & { nodeIds?: StoryWorkflowNodeId[] }) {
  return backendRequest<{ artifacts: StoryWorkflowArtifact[] }>(`/api/story-workflow/${encodeURIComponent(projectId)}/run-all`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function saveStoryWorkflowArtifact(
  projectId: string,
  nodeId: StoryWorkflowNodeId,
  input: { output?: Record<string, unknown>; rawText?: string; chapterId?: string; episodeId?: string; sceneId?: string },
) {
  return backendRequest<{ artifact: StoryWorkflowArtifact }>(`/api/story-workflow/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(nodeId)}`, {
    method: "PUT",
    body: JSON.stringify(input),
  });
}

export function reviewStoryWorkflowArtifact(
  projectId: string,
  nodeId: StoryWorkflowNodeId,
  input: { confirmed: boolean; note?: string; chapterId?: string; episodeId?: string; sceneId?: string },
) {
  return backendRequest<{ artifact: StoryWorkflowArtifact }>(`/api/story-workflow/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(nodeId)}/review`, {
    method: "PUT",
    body: JSON.stringify(input),
  });
}
