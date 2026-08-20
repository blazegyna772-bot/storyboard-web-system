import { backendRequest } from "./backendApi";

export type AgentRunStage =
  | "series-screenplay"
  | "series-assets"
  | "series-direction"
  | "series-art"
  | "series-continuity"
  | "episode-review"
  | "panel-review"
  | "delivery-review";

export type SeriesAgentStage = Extract<AgentRunStage, "series-screenplay" | "series-direction" | "series-art" | "series-assets" | "series-continuity">;

export interface AgentEvidence {
  sourceType?: "screenplay" | "asset-catalog" | "series-analysis";
  sourceRef?: string;
  episodeId?: string;
  sceneId?: string;
  evidenceType?: "exact" | "paraphrase" | "analysis" | "catalog";
  text?: string;
  quote?: string;
}

export interface AgentConflict {
  conflictType?: "fact" | "identity" | "version" | "continuity" | "coverage" | "design";
  scope?: string;
  description?: string;
  finding?: string;
  blocking?: boolean;
  evidence?: AgentEvidence[];
}

export interface AgentRuntimeCoverage {
  schemaVersion: string;
  manifestDigest: string;
  manifestRead: boolean;
  expectedEpisodeIds: string[];
  readEpisodeIds: string[];
  episodeDigests: Record<string, string>;
  assetCatalogKinds: string[];
  analysisArtifacts: string[];
  confirmedAssetCandidateRead: boolean;
  toolCallCount: number;
  complete: boolean;
  errors: string[];
}

export interface AgentRunOutput {
  summary?: string;
  suggestions?: Array<{ target: string; proposal: string; evidence: string }>;
  risks?: string[];
  domain?: "direction" | "art";
  assetDrafts?: Array<{
    operation: "create" | "update" | "merge" | "keep";
    kind: "characters" | "scenes" | "props";
    assetId: string;
    versionId: string;
    mergeTargetAssetId?: string;
    mergeTargetVersionId?: string;
    name: string;
    versionName: string;
    aliases: string[];
    briefDescription: string;
    changes?: Array<{ field: string; value: string }>;
    evidence: AgentEvidence[];
    confidence: "high" | "medium" | "low";
  }>;
  usageDrafts?: unknown[];
  stateDrafts?: unknown[];
  principles?: Array<{ target: string; scope?: string; guidanceType?: string; priority?: string; guidance: string; evidence: AgentEvidence[] }>;
  chapterGuidance?: Array<{ chapterId?: string; episodeRange: string; sceneIds?: string[]; target?: string; guidanceType?: string; priority?: string; guidance: string; evidence: AgentEvidence[] }>;
  exceptions?: Array<string | { scope: string; target: string; reason: string; replacementGuidance: string; evidence: AgentEvidence[] }>;
  conflicts?: Array<string | AgentConflict>;
  candidateMeta?: {
    schemaVersion: string;
    stage: string;
    sourceManifestDigest: string;
    prerequisites: Record<string, unknown>;
    runtimeCoverage: AgentRuntimeCoverage;
    targetMappings: Array<{ target: string; mode: string; candidateCount: number }>;
  };
  [key: string]: unknown;
}

export interface AgentRuntimeCapabilities {
  codexFound: boolean;
  runnable: boolean;
  executable: string;
  version: string;
  blockedReason: string;
  stages: AgentRunStage[];
  interactiveSessions: boolean;
}

export interface AgentChatContext {
  projectName: string;
  stage: string;
  stageLabel: string;
  assetId?: string;
  assetName?: string;
  versionId?: string;
  versionName?: string;
  sceneId?: string;
}

export interface AgentChatMessage {
  messageId: string;
  role: "user" | "assistant";
  content: string;
  appliedUpdates?: string[];
  createdAt: string;
}

export interface AgentChatSession {
  schemaVersion: string;
  sessionId: string;
  projectId: string;
  title: string;
  stage: string;
  status: "idle" | "queued" | "running" | "failed";
  messages: AgentChatMessage[];
  context: AgentChatContext | Record<string, never>;
  createdAt: string;
  updatedAt: string;
  error: string;
}

export interface AgentRunRecord {
  schemaVersion: string;
  runId: string;
  projectId: string;
  stage: AgentRunStage;
  episodeId: string;
  panelId: string;
  status: "queued" | "running" | "completed" | "execution_failed" | "cancelled";
  reviewStatus: "unreviewed" | "confirmed";
  formalizationMode?: "automatic" | "manual";
  runMode?: "initial" | "incremental" | "candidate_revision" | "formal_revision";
  baseRunId?: string;
  baseArtifact?: string;
  seriesCohortId?: string;
  instruction: string;
  parameters?: Record<string, unknown>;
  model: string;
  context: { sources: Array<{ path: string; sha256: string; sizeBytes: number }> };
  events: Array<{ time: string; kind: string; message: string }>;
  createdAt: string;
  startedAt: string;
  finishedAt: string;
  error: string;
  rawOutput?: AgentRunOutput | null;
  candidateOutput?: AgentRunOutput | null;
  runtimeCoverage?: AgentRuntimeCoverage | null;
  validation?: { status: "not_run" | "passed" | "failed"; errors: string[]; validationProfile?: string };
  formalArtifact?: string;
  conflictResolutions?: ContinuityConflictResolution[];
  conflictResolutionOptions?: Array<{ conflictId: string; targets: Array<{ ref: string; label: string }>; scenes: string[] }>;
  progress?: {
    phase: "queued" | "reading" | "inputs" | "generating" | "verification" | "completed" | "failed" | "cancelled";
    label: string;
    episodesRead: number;
    episodeCount: number;
    artifactReads: string[];
    searchCount: number;
    currentAction: string;
    canCancel: boolean;
  };
}

export interface ContinuityConflict {
  conflict_id: string;
  conflict_type: "missing_asset" | "missing_version" | "ambiguous_identity" | "ambiguous_version" | "continuity_break" | "missing_scene" | "source_ambiguity";
  blocking: boolean;
  target_refs: string[];
  scene_ids: string[];
  finding: string;
  impact: string;
  recommendation: string;
  review_question: string;
}

export interface ContinuityConflictResolution {
  conflictId: string;
  conflictType?: string;
  decision: string;
  selectedTargetRef: string;
  effectiveSceneId: string;
  resultingState?: string;
  applyAt?: "scene_start" | "scene_end";
  sceneIds?: string[];
  targetRefs?: string[];
  resolvedAt?: string;
}

export type SeriesStageStatus = "not_ready" | "ready" | "running" | "awaiting_review" | "confirmed" | "failed" | "stale";

export interface SeriesPipelineState {
  schemaVersion: string;
  source: {
    episodeIds: string[];
    episodeCount: number;
    characterCount: number;
    manifestDigest: string;
    chapterCount: number;
    sceneCount: number;
    assetCount: number;
  };
  stages: Record<SeriesAgentStage, {
    status: SeriesStageStatus;
    formal: boolean;
    artifactPath: string;
    confirmedAt: string;
    latestRunId: string;
    updateSuggested?: boolean;
  }>;
  complete: boolean;
}

export function loadAgentCapabilities(projectId: string) {
  return backendRequest<AgentRuntimeCapabilities>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/capabilities`);
}

export function loadSeriesPipelineState(projectId: string) {
  return backendRequest<SeriesPipelineState>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/series-state`);
}

export type SeriesArtifactName = "screenplay-analysis" | "project-direction" | "project-art-direction" | "asset-catalog" | "continuity-sheet";

export function loadSeriesFormalArtifact<T extends Record<string, unknown>>(projectId: string, artifactName: SeriesArtifactName) {
  return backendRequest<T>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/series-artifacts/${artifactName}`);
}

export function saveSeriesScreenplayAnalysis<T extends Record<string, unknown>>(projectId: string, artifact: T) {
  return backendRequest<T>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/series-artifacts/screenplay-analysis`, {
    method: "PUT",
    body: JSON.stringify({ artifact }),
  });
}

export function saveSeriesProjectDirection<T extends Record<string, unknown>>(projectId: string, artifact: T) {
  return backendRequest<T>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/series-artifacts/project-direction`, {
    method: "PUT",
    body: JSON.stringify({ artifact }),
  });
}

export function saveSeriesProjectArtDirection<T extends Record<string, unknown>>(projectId: string, artifact: T, runId = "") {
  return backendRequest<T>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/series-artifacts/project-art-direction`, {
    method: "PUT",
    body: JSON.stringify({ artifact, runId }),
  });
}

export function listAgentRuns(projectId: string, stage = "") {
  const query = stage ? `?stage=${encodeURIComponent(stage)}` : "";
  return backendRequest<{ runs: AgentRunRecord[] }>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/runs${query}`);
}

export function loadAgentRun(projectId: string, stage: AgentRunStage, runId: string) {
  return backendRequest<AgentRunRecord>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/runs/${stage}/${encodeURIComponent(runId)}`);
}

export function createAgentRun(projectId: string, input: { stage: AgentRunStage; episodeId: string; panelId?: string; instruction?: string; model?: string; baseRunId?: string }) {
  return backendRequest<AgentRunRecord>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/runs`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function reviewAgentRun(projectId: string, stage: AgentRunStage, runId: string, confirmed: boolean) {
  return backendRequest<AgentRunRecord>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/runs/${stage}/${encodeURIComponent(runId)}/review`, {
    method: "PUT",
    body: JSON.stringify({ stage, confirmed }),
  });
}

export function resolveAgentRunConflicts(projectId: string, stage: AgentRunStage, runId: string, resolutions: ContinuityConflictResolution[]) {
  return backendRequest<AgentRunRecord>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/runs/${stage}/${encodeURIComponent(runId)}/conflict-resolutions`, {
    method: "PUT",
    body: JSON.stringify({ resolutions }),
  });
}

export function cancelAgentRun(projectId: string, stage: AgentRunStage, runId: string) {
  return backendRequest<AgentRunRecord>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/runs/${stage}/${encodeURIComponent(runId)}/cancel`, {
    method: "POST",
  });
}

export function listAgentChatSessions(projectId: string) {
  return backendRequest<{ sessions: AgentChatSession[] }>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/chat/sessions`);
}

export function createAgentChatSession(projectId: string, stage: string, title = "") {
  return backendRequest<AgentChatSession>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/chat/sessions`, {
    method: "POST",
    body: JSON.stringify({ stage, title }),
  });
}

export function loadAgentChatSession(projectId: string, sessionId: string) {
  return backendRequest<AgentChatSession>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/chat/sessions/${encodeURIComponent(sessionId)}`);
}

export function sendAgentChatMessage(projectId: string, sessionId: string, content: string, context: AgentChatContext) {
  return backendRequest<AgentChatSession>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/chat/sessions/${encodeURIComponent(sessionId)}/messages`, {
    method: "POST",
    body: JSON.stringify({ content, context }),
  });
}

export function cancelAgentChatMessage(projectId: string, sessionId: string) {
  return backendRequest<AgentChatSession>(`/api/projects/${encodeURIComponent(projectId)}/agent-runtime/chat/sessions/${encodeURIComponent(sessionId)}/cancel`, {
    method: "POST",
  });
}
