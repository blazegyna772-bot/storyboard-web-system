import { backendRequest } from "./backendApi";
import type { AssetKind } from "./assetApi";

export interface AssetCatalogItem {
  kind: AssetKind;
  assetId: string;
  versionId: string;
  name: string;
  displayName: string;
  versionName: string;
  description: string;
  referenceImage: string;
  status: string;
  aliases: string[];
}

export interface AssetUsageAssignment {
  assignmentId: string;
  episodeId: string;
  sceneId: string;
  kind: AssetKind;
  assetId: string;
  versionId: string;
  source: string;
  note: string;
}

export interface AssetStateEvent {
  eventId: string;
  episodeId: string;
  sceneId: string;
  kind: AssetKind;
  assetId: string;
  versionId: string;
  intrinsicState: string;
  relationState: string;
  source: string;
  note: string;
  sequence: number;
  sourceQuote: string;
}

export interface AssetUsageConflict {
  episodeId: string;
  sceneId: string;
  kind: AssetKind;
  assetId: string;
  displayName: string;
  matchedAliases: string[];
  candidateVersions: Array<{ versionId: string; versionName: string }>;
  reason: string;
}

export interface AssetUsageSuggestionResult {
  episodeId: string;
  suggestions: AssetUsageAssignment[];
  conflicts: AssetUsageConflict[];
  summary: { suggestionCount: number; conflictCount: number };
}

export interface AssetProductionEpisode {
  episodeId: string;
  title: string;
  scenes: Array<{ sceneId: string; title: string }>;
}

export interface EpisodeAssetItem extends AssetCatalogItem {
  scopes: string[];
  assignmentIds: string[];
  notes: string[];
  initialState: { intrinsicState: string; relationState: string; source: string };
  stateEvents: AssetStateEvent[];
}

export interface EpisodeAssetProjection {
  schemaVersion: string;
  episodeId: string;
  compiledAt: string;
  sourceDigest: string;
  assets: Record<AssetKind, EpisodeAssetItem[]>;
}

export interface AssetProductionSlice {
  schemaVersion: number;
  episodes: AssetProductionEpisode[];
  selectedEpisodeId: string;
  catalog: AssetCatalogItem[];
  usageAssignments: AssetUsageAssignment[];
  stateEvents: AssetStateEvent[];
  projection: EpisodeAssetProjection;
  snapshotProjection: EpisodeAssetProjection | null;
  snapshot: { path: string; exists: boolean; stale: boolean; compiledAt: string };
}

export function loadAssetProductionSlice(projectId: string, episodeId = "") {
  const query = episodeId ? `?episodeId=${encodeURIComponent(episodeId)}` : "";
  return backendRequest<AssetProductionSlice>(`/api/projects/${encodeURIComponent(projectId)}/assets/production${query}`);
}

export function saveAssetProductionSlice(
  projectId: string,
  episodeId: string,
  usageAssignments: AssetUsageAssignment[],
  stateEvents: AssetStateEvent[],
) {
  return backendRequest<AssetProductionSlice>(`/api/projects/${encodeURIComponent(projectId)}/assets/production`, {
    method: "PUT",
    body: JSON.stringify({ episodeId, usageAssignments, stateEvents }),
  });
}

export function compileEpisodeAssets(projectId: string, episodeId: string) {
  return backendRequest<EpisodeAssetProjection>(`/api/projects/${encodeURIComponent(projectId)}/assets/production/compile`, {
    method: "POST",
    body: JSON.stringify({ episodeId }),
  });
}

export function suggestEpisodeAssetUsage(projectId: string, episodeId: string) {
  return backendRequest<AssetUsageSuggestionResult>(`/api/projects/${encodeURIComponent(projectId)}/assets/production/suggest`, {
    method: "POST",
    body: JSON.stringify({ episodeId }),
  });
}
