import { backendApiBaseUrl, backendRequest } from "./backendApi";

export interface DialogueAudioVersion {
  audioId: string;
  filename: string;
  contentType: string;
  sizeBytes: number;
  durationUs: number;
  path: string;
  createdAt: string;
  source: string;
}

export interface DialogueLine {
  lineId: string;
  panelId: string;
  sequence: number;
  kind: string;
  speaker: string;
  text: string;
  timing: { status: "pending" | "confirmed"; startUs: number | null; durationUs: number | null };
  voiceIdentity: string;
  audioVersions: DialogueAudioVersion[];
  selectedAudioId: string;
  confirmed: boolean;
  note: string;
}

export interface DialogueManifest {
  schemaVersion: string;
  episodeId: string;
  compiledAt: string;
  updatedAt?: string;
  lines: DialogueLine[];
}

export interface EditManifest {
  schemaVersion: string;
  episodeId: string;
  timelineDurationUs: number;
  panelSlots: unknown[];
  videoTracks: Array<{ trackIndex: number; name: string; segments: unknown[] }>;
  voiceTracks: unknown[];
  bgmTracks: unknown[];
  externalAudioTracks: unknown[];
  externalSubtitles: unknown[];
  warnings: string[];
}

export function loadEpisodeDialogue(projectId: string, episodeId: string) {
  return backendRequest<DialogueManifest>(`/api/projects/${encodeURIComponent(projectId)}/delivery/dialogue?episodeId=${encodeURIComponent(episodeId)}`);
}

export function compileEpisodeDialogue(projectId: string, episodeId: string) {
  return backendRequest<DialogueManifest>(`/api/projects/${encodeURIComponent(projectId)}/delivery/dialogue/compile`, {
    method: "POST",
    body: JSON.stringify({ episodeId }),
  });
}

export function saveEpisodeDialogue(projectId: string, episodeId: string, lines: DialogueLine[]) {
  return backendRequest<DialogueManifest>(`/api/projects/${encodeURIComponent(projectId)}/delivery/dialogue`, {
    method: "PUT",
    body: JSON.stringify({ episodeId, lines }),
  });
}

export async function uploadDialogueAudio(projectId: string, episodeId: string, lineId: string, file: File) {
  const query = new URLSearchParams({ episodeId, lineId, filename: file.name });
  const response = await fetch(`${backendApiBaseUrl}/api/projects/${encodeURIComponent(projectId)}/delivery/dialogue/audio?${query}`, {
    method: "POST",
    headers: { "Content-Type": file.type || "audio/octet-stream" },
    body: file,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : "台词音频导入失败");
  return payload as { item: DialogueAudioVersion; manifest: DialogueManifest };
}

export async function uploadEpisodeDeliveryMedia(projectId: string, episodeId: string, kind: "bgm" | "external_audio" | "subtitle", file: File) {
  const query = new URLSearchParams({ episodeId, kind, filename: file.name });
  const response = await fetch(`${backendApiBaseUrl}/api/projects/${encodeURIComponent(projectId)}/delivery/media?${query}`, {
    method: "POST",
    headers: { "Content-Type": file.type || "application/octet-stream" },
    body: file,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : "交付媒体导入失败");
  return payload as { item: Record<string, unknown>; manifest: Record<string, unknown> };
}

export function compileEpisodeEditManifest(projectId: string, episodeId: string) {
  return backendRequest<EditManifest>(`/api/projects/${encodeURIComponent(projectId)}/delivery/edit-manifest/compile`, {
    method: "POST",
    body: JSON.stringify({ episodeId }),
  });
}
