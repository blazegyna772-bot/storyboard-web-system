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
  production_views?: Record<string, string>;
  first_seen?: { episode_id?: string; scene_id?: string; source_ref?: string };
  sources?: unknown[];
  reference_images?: SeriesAssetReferenceImage[];
  selected_reference_image?: string;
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
