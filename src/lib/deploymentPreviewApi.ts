import { backendRequest } from "./backendApi";

export type DeploymentIssue = {
  code: string;
  message: string;
};

export type DeploymentAsset = {
  assetId: string;
  versionId: string;
  name: string;
  versionName: string;
  description: string;
  selectedImage: string;
  status: string;
};

export type DeploymentPanel = {
  panelKey: string;
  panelIndex: number;
  sceneId: string;
  blockId: string;
  durationSeconds: number | null;
  paperwork: string;
  endState: string;
  assetRefs: Array<{ assetId: string; versionId: string; name: string; type: string }>;
  imagePrompt: string;
  videoPrompt: string;
  source: string;
};

export type DeploymentEpisode = {
  episodeId: string;
  title: string;
  status: "ready" | "review" | "blocked";
  source: { path: string; characterCount: number };
  storyPlot: { content: string; sources: string[]; confirmed: boolean };
  chapters: Array<{
    title: string;
    start: number;
    end: number;
    plot: string;
    strategy: string;
    confirmed: boolean;
  }>;
  assets: Record<"characters" | "scenes" | "props", DeploymentAsset[]>;
  panels: DeploymentPanel[];
  readiness: {
    contextReady: boolean;
    chapterRangeReady: boolean;
    assetBindingReady: boolean;
    completeImagePromptCount: number;
    completeVideoPromptCount: number;
    promptMode: string;
  };
  delivery?: {
    compiled: boolean;
    timelineDurationUs: number;
    videoTrackCount: number;
    videoSegmentCount: number;
    videoTracks: Array<{
      trackIndex: number;
      name: string;
      segments: Array<{
        panelId: string;
        versionIndex: number;
        label: string;
        note: string;
        targetStartUs: number;
        targetDurationUs: number;
      }>;
    }>;
    voiceTrackCount: number;
    bgmCount: number;
    externalAudioCount: number;
    externalSubtitleCount: number;
    warnings: string[];
  };
  blockers: DeploymentIssue[];
  warnings: DeploymentIssue[];
};

export type DeploymentPreview = {
  version: number;
  mode: "preview_only";
  project: { projectId: string; name: string; folderName?: string };
  globalAssetCounts: Record<"characters" | "scenes" | "props", number>;
  episodes: DeploymentEpisode[];
};

export function loadDeploymentPreview(projectId: string) {
  return backendRequest<DeploymentPreview>(`/api/deployment-preview/${encodeURIComponent(projectId)}`);
}
