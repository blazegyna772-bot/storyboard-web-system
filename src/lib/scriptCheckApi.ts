import { backendRequest } from "./backendApi";

export type ScriptFormatEdit = {
  startLine: string;
  endLine: string;
  sourceText: string;
  replacement: string;
};

export type ScriptFormatCheckResult = {
  status: "pass" | "fail";
  sourceMode: "formatted" | "original";
  checkPerformed: boolean;
  originalScript: string;
  formattedScript: string;
  edits: ScriptFormatEdit[];
  promptId: string;
  savedAt: string;
  episodes: ScriptFormatEpisodeResult[];
};

export type ScriptFormatEpisodeResult = {
  episodeId: string;
  title: string;
  status: "pass" | "fail";
  originalScript: string;
  formattedScript: string;
  edits: ScriptFormatEdit[];
  manuallyEdited: boolean;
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
  episodes: Array<{ episodeId: string; script: string }>,
  promptId: string,
) {
  const response = await backendRequest<{ result: ScriptFormatCheckResult }>(`/api/script-check/projects/${encodeURIComponent(projectId)}/adopt`, {
    method: "POST",
    body: JSON.stringify({ episodes, promptId }),
  });
  return response.result;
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
