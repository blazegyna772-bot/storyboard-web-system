import { backendRequest } from "./backendApi";

export interface PanelVideoTask {
  taskId: string;
  episodeId: string;
  panelId: string;
  provider: string;
  providerTaskId: string;
  status: "submitting" | "submitted" | "processing" | "awaiting_external" | "completed" | "failed";
  attempt: number;
  durationSeconds: number;
  prompt: string;
  inputDigest: string;
  mediaIds: string[];
  message: string;
  error: string;
  createdAt: string;
  updatedAt: string;
  completedAt: string;
}

export interface PanelVideoTaskDocument {
  schemaVersion: string;
  projectId: string;
  episodeId: string;
  updatedAt: string;
  tasks: PanelVideoTask[];
}

export function loadPanelVideoTasks(projectId: string, episodeId: string) {
  return backendRequest<PanelVideoTaskDocument>(`/api/projects/${encodeURIComponent(projectId)}/video-tasks?episodeId=${encodeURIComponent(episodeId)}`);
}

export function listVideoProviders(projectId: string) {
  return backendRequest<{ providers: Array<{ id: string; name: string }> }>(`/api/projects/${encodeURIComponent(projectId)}/video-tasks/providers`);
}

export function createPanelVideoTask(projectId: string, episodeId: string, panelId: string, durationSeconds: number, provider = "manual") {
  return backendRequest<{ task: PanelVideoTask; document: PanelVideoTaskDocument }>(`/api/projects/${encodeURIComponent(projectId)}/video-tasks`, {
    method: "POST",
    body: JSON.stringify({ episodeId, panelId, durationSeconds, provider }),
  });
}

export function refreshPanelVideoTask(projectId: string, episodeId: string, taskId: string) {
  return backendRequest<{ task: PanelVideoTask; document: PanelVideoTaskDocument }>(`/api/projects/${encodeURIComponent(projectId)}/video-tasks/${encodeURIComponent(taskId)}/refresh`, {
    method: "POST",
    body: JSON.stringify({ episodeId }),
  });
}

export function retryPanelVideoTask(projectId: string, episodeId: string, taskId: string) {
  return backendRequest<{ task: PanelVideoTask; document: PanelVideoTaskDocument }>(`/api/projects/${encodeURIComponent(projectId)}/video-tasks/${encodeURIComponent(taskId)}/retry`, {
    method: "POST",
    body: JSON.stringify({ episodeId }),
  });
}

export function attachPanelVideoTaskResult(projectId: string, episodeId: string, taskId: string, mediaId: string) {
  return backendRequest<{ task: PanelVideoTask; document: PanelVideoTaskDocument }>(`/api/projects/${encodeURIComponent(projectId)}/video-tasks/${encodeURIComponent(taskId)}/attach`, {
    method: "POST",
    body: JSON.stringify({ episodeId, mediaId }),
  });
}
