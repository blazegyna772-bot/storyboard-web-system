import { backendRequest } from "./backendApi";
import type { AssetKind } from "./assetApi";

export interface SeriesAssetReferenceImage {
  id: string;
  label: string;
  url: string;
  path?: string;
  added_at?: string;
}

export interface SeriesAssetVersion {
  version_id: string;
  name: string;
  brief_description?: string;
  design_description?: string;
  version_trigger?: string;
  first_seen?: { episode_id?: string; scene_id?: string; source_ref?: string };
  sources?: unknown[];
  reference_images?: SeriesAssetReferenceImage[];
  selected_reference_image?: string;
  image_prompt?: string;
  image_preset_id?: string;
  [key: string]: unknown;
}

export interface SeriesAssetItem {
  asset_id: string;
  name: string;
  aliases: string[];
  basic_description?: string;
  first_seen?: { episode_id?: string; scene_id?: string; source_ref?: string };
  sources?: unknown[];
  versions: SeriesAssetVersion[];
  [key: string]: unknown;
}

export interface SeriesAssetCatalog {
  schemaVersion: string;
  projectId: string;
  revision: number;
  updatedAt: string;
  sourceHistory: Array<{ episode_ids?: string[]; screenplay_files?: string[]; applied_candidate_ref?: string }>;
  confirmation: { status?: string; confirmed_by?: string; confirmed_at?: string };
  assets: Record<AssetKind, SeriesAssetItem[]>;
  counts: Record<AssetKind, { assets: number; versions: number }>;
}

export function loadSeriesAssetCatalog(projectId: string) {
  return backendRequest<SeriesAssetCatalog>(`/api/projects/${encodeURIComponent(projectId)}/assets/series-catalog`);
}

export function saveSeriesAssetCatalog(projectId: string, catalog: SeriesAssetCatalog, changeNote: string) {
  return backendRequest<SeriesAssetCatalog>(`/api/projects/${encodeURIComponent(projectId)}/assets/series-catalog`, {
    method: "PUT",
    body: JSON.stringify({ revision: catalog.revision, assets: catalog.assets, changeNote }),
  });
}

export function generateSeriesAssetPrompt(projectId: string, catalog: SeriesAssetCatalog, kind: AssetKind, assetId: string, versionId: string) {
  return backendRequest<SeriesAssetCatalog>(`/api/projects/${encodeURIComponent(projectId)}/assets/series-catalog/prompt`, {
    method: "POST",
    body: JSON.stringify({ revision: catalog.revision, kind, assetId, versionId }),
  });
}

export function generateSeriesAssetImage(projectId: string, catalog: SeriesAssetCatalog, kind: AssetKind, assetId: string, versionId: string, presetId = "") {
  return backendRequest<SeriesAssetCatalog>(`/api/projects/${encodeURIComponent(projectId)}/assets/series-catalog/images/generate`, {
    method: "POST",
    body: JSON.stringify({ revision: catalog.revision, kind, assetId, versionId, presetId }),
  });
}

export function deleteSeriesAssetCatalogItem(projectId: string, catalog: SeriesAssetCatalog, kind: AssetKind, assetId: string, versionId = "") {
  return backendRequest<SeriesAssetCatalog>(`/api/projects/${encodeURIComponent(projectId)}/assets/series-catalog/delete`, {
    method: "POST",
    body: JSON.stringify({ revision: catalog.revision, kind, assetId, versionId }),
  });
}

export function uploadSeriesAssetCatalogImage(projectId: string, catalog: SeriesAssetCatalog, kind: AssetKind, assetId: string, versionId: string, filename: string, dataUrl: string) {
  return backendRequest<SeriesAssetCatalog>(`/api/projects/${encodeURIComponent(projectId)}/assets/series-catalog/images`, {
    method: "POST",
    body: JSON.stringify({ revision: catalog.revision, kind, assetId, versionId, filename, dataUrl }),
  });
}
