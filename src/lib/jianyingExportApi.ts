import { backendRequest } from "./backendApi";

export interface JianyingExportPreview {
  schemaVersion: string;
  projectId: string;
  episodeId: string;
  draftName: string;
  outputRoot: string;
  targetPath: string;
  ready: boolean;
  blockers: string[];
  summary: {
    videoTrackCount: number;
    videoSegmentCount: number;
    voiceTrackCount: number;
    bgmCount: number;
    externalAudioCount: number;
    externalSubtitleCount: number;
    timelineDurationUs: number;
  };
  missingMedia: string[];
  warnings: string[];
}

export interface JianyingExportResult {
  schemaVersion: string;
  projectId: string;
  episodeId: string;
  draftName: string;
  targetPath: string;
  contentPath: string;
  metaPath: string;
  assetDirectory: string;
  copiedMediaCount: number;
  summary: JianyingExportPreview["summary"];
  warnings: string[];
}

export type JianyingExportInput = { episodeId: string; outputRoot: string; draftName: string; width?: number; height?: number; fps?: number };

export function previewJianyingExport(projectId: string, input: JianyingExportInput) {
  return backendRequest<JianyingExportPreview>(`/api/projects/${encodeURIComponent(projectId)}/jianying-export/preview`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function runJianyingExport(projectId: string, input: JianyingExportInput) {
  return backendRequest<JianyingExportResult>(`/api/projects/${encodeURIComponent(projectId)}/jianying-export`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}
