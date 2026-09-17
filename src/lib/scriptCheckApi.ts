import { backendRequest } from "./backendApi";

export type ScriptFormatCheckResult = {
  status: "pass" | "fail";
  validationIssues: string[];
  sourceMode: "formatted" | "original";
  checkPerformed: boolean;
  originalScript: string;
  formattedScript: string;
  promptId: string;
  savedAt: string;
  episodes: ScriptFormatEpisodeResult[];
};

export type ScriptFormatEpisodeResult = {
  episodeId: string;
  title: string;
  status: "pass" | "fail";
  changed: boolean;
  validationIssues: string[];
  llmError: string;
  originalScript: string;
  formattedScript: string;
  manuallyEdited: boolean;
  sourceMode: "formatted" | "original";
  checkPerformed: boolean;
};

export function runScriptFormatCheck(script: string) {
  return backendRequest<ScriptFormatCheckResult>("/api/script-check/format", {
    method: "POST",
    body: JSON.stringify({ script }),
  });
}

export async function loadProjectScriptFormatCheck(projectId: string) {
  const response = await backendRequest<{ result: ScriptFormatCheckResult | null }>(`/api/script-check/projects/${encodeURIComponent(projectId)}`);
  return response.result;
}

export async function runProjectScriptFormatCheck(projectId: string) {
  const response = await backendRequest<{ result: ScriptFormatCheckResult }>(`/api/script-check/projects/${encodeURIComponent(projectId)}/format`, {
    method: "POST",
  });
  return response.result;
}

export async function adoptProjectScriptFormat(
  projectId: string,
  episodes: Array<{ episodeId: string; script: string; llmError?: string }>,
  promptId: string,
) {
  const response = await backendRequest<{ result: ScriptFormatCheckResult }>(`/api/script-check/projects/${encodeURIComponent(projectId)}/adopt`, {
    method: "POST",
    body: JSON.stringify({ episodes, promptId }),
  });
  return response.result;
}

export async function retryProjectScriptFormatEpisode(projectId: string, episodeId: string) {
  const response = await backendRequest<{ episode: ScriptFormatEpisodeResult }>(
    `/api/script-check/projects/${encodeURIComponent(projectId)}/episodes/${encodeURIComponent(episodeId)}/retry`,
    { method: "POST" },
  );
  return response.episode;
}

export async function useProjectSourceAsScriptTruth(projectId: string) {
  const response = await backendRequest<{ result: ScriptFormatCheckResult }>(`/api/script-check/projects/${encodeURIComponent(projectId)}/use-source`, {
    method: "POST",
  });
  return response.result;
}

export async function saveProjectScriptFormatDraft(projectId: string, episodeId: string, script: string) {
  const response = await backendRequest<{ result: ScriptFormatCheckResult }>(
    `/api/script-check/projects/${encodeURIComponent(projectId)}/drafts/${encodeURIComponent(episodeId)}`,
    {
      method: "PUT",
      body: JSON.stringify({ script }),
    },
  );
  return response.result;
}
