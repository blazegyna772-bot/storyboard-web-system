import { backendRequest } from "./backendApi";

export interface EpisodeStoryContext {
  seriesNarrative: string;
  episodeTitle: string;
  chapterId: string;
  chapterRange: string;
  chapterNarrative: string;
  directorGuidance: string;
  performanceGuidance: Array<{ characters: string[]; episodeIds: string[]; guidance: string }>;
  artGuidance: string;
  visualStandard: { id: string; label: string; adapters: Record<string, string> };
  worldGuidance: string;
  visualGuidance: string;
  characterConstraints: Array<{ target: string; scope: string; note: string }>;
  continuityConstraints: Array<{ target: string; scope: string; note: string }>;
  chapterContexts: Array<{ target: string; scope: string; note: string }>;
}

export interface EpisodeContextSnapshot {
  schemaVersion: string;
  projectId: string;
  episodeId: string;
  compiledAt: string;
  sourceDigest: string;
  storyContext: EpisodeStoryContext;
  storyContextText: string;
}

export interface EpisodeContextSlice {
  schemaVersion: number;
  episodeId: string;
  snapshot: EpisodeContextSnapshot | null;
  status: {
    exists: boolean;
    stale: boolean;
    canCompile: boolean;
    compiledAt: string;
    blockers: string[];
  };
}

export function loadEpisodeContext(projectId: string, episodeId: string) {
  return backendRequest<EpisodeContextSlice>(`/api/projects/${encodeURIComponent(projectId)}/episode-context?episodeId=${encodeURIComponent(episodeId)}`);
}

export function compileEpisodeContext(projectId: string, episodeId: string) {
  return backendRequest<EpisodeContextSnapshot>(`/api/projects/${encodeURIComponent(projectId)}/episode-context/compile`, {
    method: "POST",
    body: JSON.stringify({ episodeId }),
  });
}
