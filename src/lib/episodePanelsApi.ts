import { backendApiBaseUrl, backendRequest } from "./backendApi";

export interface PanelMediaItem {
  mediaId: string;
  kind: "image" | "video" | "audio";
  role: string;
  label: string;
  note: string;
  filename: string;
  contentType: string;
  sizeBytes: number;
  durationUs: number;
  path: string;
  createdAt: string;
  source: string;
}

export interface EpisodePanel {
  panelId: string;
  sequence: number;
  sceneId: string;
  sourceSceneId: string;
  sourceBlockId: string;
  sourcePaperwork: string;
  paperwork: string;
  estimatedSeconds: number;
  endState: string;
  flowOverrides: Record<string, unknown>;
  assetRefMode: "auto" | "manual";
  assetRefs: Array<Record<string, string>>;
  storyboardText: string;
  imagePrompt: string;
  videoPrompt: string;
  notes: string;
  media: { images: PanelMediaItem[]; videos: PanelMediaItem[]; audio: PanelMediaItem[] };
}

export interface EpisodePanelsDocument {
  schemaVersion: string;
  projectId: string;
  episodeId: string;
  compiledAt: string;
  updatedAt: string;
  sourceDigest: string;
  panels: EpisodePanel[];
}

export interface EpisodePanelsSlice {
  schemaVersion: number;
  episodeId: string;
  document: EpisodePanelsDocument | null;
  status: { exists: boolean; stale: boolean; canCompile: boolean; blockers: string[]; compiledAt: string };
}

export function loadEpisodePanels(projectId: string, episodeId: string) {
  return backendRequest<EpisodePanelsSlice>(`/api/projects/${encodeURIComponent(projectId)}/episode-panels?episodeId=${encodeURIComponent(episodeId)}`);
}

export function compileEpisodePanels(projectId: string, episodeId: string) {
  return backendRequest<EpisodePanelsDocument>(`/api/projects/${encodeURIComponent(projectId)}/episode-panels/compile`, {
    method: "POST",
    body: JSON.stringify({ episodeId }),
  });
}

export function saveEpisodePanels(projectId: string, episodeId: string, panels: EpisodePanel[]) {
  return backendRequest<EpisodePanelsDocument>(`/api/projects/${encodeURIComponent(projectId)}/episode-panels`, {
    method: "PUT",
    body: JSON.stringify({ episodeId, panels }),
  });
}

export function generateEpisodePanelPrompts(projectId: string, episodeId: string, panelIds: string[], feedbackByPanel: Record<string, string> = {}) {
  return backendRequest<EpisodePanelsDocument>(`/api/projects/${encodeURIComponent(projectId)}/episode-panels/prompts/generate`, {
    method: "POST",
    body: JSON.stringify({ episodeId, panelIds, feedbackByPanel }),
  });
}

export function compileEpisodeGenerationPackages(projectId: string, episodeId: string) {
  return backendRequest<{ schemaVersion: string; episodeId: string; items: unknown[] }>(`/api/projects/${encodeURIComponent(projectId)}/episode-panels/generation-packages/compile`, {
    method: "POST",
    body: JSON.stringify({ episodeId }),
  });
}

export async function uploadEpisodePanelMedia(
  projectId: string,
  episodeId: string,
  panelId: string,
  kind: "image" | "video" | "audio",
  file: File,
) {
  const params = new URLSearchParams({ episodeId, panelId, kind, filename: file.name });
  const response = await fetch(`${backendApiBaseUrl}/api/projects/${encodeURIComponent(projectId)}/panel-media?${params.toString()}`, {
    method: "POST",
    headers: { "Content-Type": file.type || `${kind}/octet-stream` },
    body: file,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : "媒体上传失败");
  return payload as { item: PanelMediaItem; document: EpisodePanelsDocument };
}

export function panelMediaUrl(projectId: string, path: string) {
  return `${backendApiBaseUrl}/api/projects/${encodeURIComponent(projectId)}/panel-media/file?path=${encodeURIComponent(path)}`;
}

export function generateEpisodePanelImage(projectId: string, episodeId: string, panelId: string) {
  return backendRequest<{ item: PanelMediaItem; document: EpisodePanelsDocument }>(`/api/projects/${encodeURIComponent(projectId)}/panel-media/generate-image`, {
    method: "POST",
    body: JSON.stringify({ episodeId, panelId }),
  });
}

export function updateEpisodePanelMedia(projectId: string, episodeId: string, panelId: string, mediaId: string, label: string, note: string) {
  return backendRequest<{ item: PanelMediaItem; document: EpisodePanelsDocument }>(`/api/projects/${encodeURIComponent(projectId)}/panel-media`, {
    method: "PUT",
    body: JSON.stringify({ episodeId, panelId, mediaId, label, note }),
  });
}
