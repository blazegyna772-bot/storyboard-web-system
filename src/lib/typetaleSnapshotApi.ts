import { backendRequest } from "./backendApi";

export type TypeTaleSnapshot = {
  connection?: Record<string, unknown>;
  projects?: unknown;
  panels?: unknown;
  entities?: Record<string, unknown>;
};

export type TypeTaleSnapshotDiff = {
  mode: "preview_only";
  connection: Record<string, unknown>;
  targetProject: Record<string, unknown> | null;
  summary: { projectFound: boolean; expectedPanelCount: number; actualPanelCount: number; differenceCount: number };
  differences: Array<{ code: string; severity: "blocker" | "warning"; message: string; panelIndex?: number }>;
  snapshot: Record<string, unknown>;
};

export function diffTypeTaleSnapshot(projectId: string, selectedEpisodeId: string, host: TypeTaleSnapshot) {
  return backendRequest<TypeTaleSnapshotDiff>(`/api/typetale-snapshot/${encodeURIComponent(projectId)}/diff`, {
    method: "POST",
    body: JSON.stringify({ host, selectedEpisodeId }),
  });
}
