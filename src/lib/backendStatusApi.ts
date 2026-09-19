import { backendRequest } from "./backendApi";
import type { ImageGenerationConfig, LlmExecutorConfig } from "./providerConfig";

export interface BackendHealth {
  status: string;
  service: string;
}

export interface BackendSettings {
  general: {
    imageConcurrency: number;
    assetImageSelectionRule: "first" | "latest";
  };
  llm: Omit<LlmExecutorConfig, "mode" | "apiKey">;
  image: Omit<ImageGenerationConfig, "mode" | "apiKey">;
  video: VideoGenerationConfig;
  agent: AgentProviderConfigPublic;
}

export interface VideoGenerationConfig {
  apiKey?: string;
  provider: string;
  baseUrl: string;
  hasApiKey: boolean;
  model: string;
  aspectRatio: string;
  durationSeconds: number;
  quality: string;
  profiles: Record<string, VideoProviderProfile>;
  presets?: VideoGenerationPreset[];
}

export interface VideoGenerationPreset {
  id: string;
  name: string;
  provider: string;
  model: string;
  baseUrl: string;
  aspectRatio: string;
  durationSeconds: number;
  quality: string;
}

export interface VideoProviderProfile {
  name: string;
  baseUrl: string;
  apiKey: string;
  hasApiKey: boolean;
  protocol: string;
  model: string;
  models: string[];
  builtin: boolean;
}

export interface VideoProviderCatalog {
  id: string;
  name: string;
  description: string;
  baseUrls: Array<{ label: string; url: string }>;
  protocol: string;
  builtin: boolean;
  hasApiKey: boolean;
  models: string[];
  selectedModelIds: string[];
  defaultModel: string;
}

export interface AgentProviderConfigPublic {
  enabled: boolean;
  provider: string;
  name: string;
  baseUrl: string;
  model: string;
  apiKey: string;
  hasApiKey: boolean;
  reasoningEffort: "default" | "minimal" | "low" | "medium" | "high" | "xhigh";
  profiles: Record<string, AgentProviderProfile>;
}

export interface AgentProviderProfile {
  name: string;
  baseUrl: string;
  model: string;
  apiKey: string;
  enabled: boolean;
  builtin: boolean;
  reasoningEffort: AgentProviderConfigPublic["reasoningEffort"];
}

export interface AgentProviderConfig extends AgentProviderConfigPublic {
  apiKey: string;
}

export interface ImageProviderField {
  key: keyof ImageGenerationConfig | "apiKey";
  label: string;
  type: "password" | "select" | "model-select" | "model-size" | "number";
  source?: "baseUrls" | "models" | "aspectRatios" | "imageSizes" | "sizeMap";
  required?: boolean;
  min?: number;
  max?: number;
}

export interface ImageProviderModel {
  id: string;
  label: string;
  protocol: string;
  endpointTemplate: string;
  aspectRatios: string[];
  imageSizes: string[];
  qualities?: string[];
  defaultQuality?: string;
  sizeMap?: Record<string, string>;
  defaultAspectRatio: string;
  defaultImageSize: string;
  defaultSize: string;
  supportsReferenceImages: boolean;
  supportsMultipleImages: boolean;
}

export interface ImageProviderCatalog {
  id: string;
  name: string;
  description: string;
  baseUrls: Array<{ label: string; url: string }>;
  models: ImageProviderModel[];
  selectedModelIds?: string[];
  defaultModel: string;
  fields: ImageProviderField[];
}

export interface LlmProviderModel {
  id: string;
  label: string;
}

export interface LlmProviderCatalog {
  id: string;
  name: string;
  description: string;
  protocol: "openai-chat-completions" | string;
  baseUrls: Array<{ label: string; url: string }>;
  models: LlmProviderModel[];
  defaultModel: string;
  allowCustomBaseUrl: boolean;
  allowCustomModel: boolean;
  builtin: boolean;
  hasApiKey: boolean;
  reasoningControl?: {
    type: "none" | "model" | "effort";
    options?: LlmExecutorConfig["reasoningEffort"][];
    description: string;
  };
  config: {
    name: string;
    protocol: "openai-chat-completions" | "openai-responses";
    model: string;
    baseUrl: string;
    temperature: number;
    reasoningEffort: LlmExecutorConfig["reasoningEffort"];
    jsonMode: boolean;
  };
}

export interface LlmConnectionTestResult {
  ok: boolean;
  provider: string;
  model: string;
  baseUrl: string;
  response: string;
}

export interface LlmModelListResult {
  provider: string;
  endpoint: string;
  models: string[];
}

export interface BackendRulepackPrompt {
  id: string;
  name: string;
  stage: string;
  path: string;
  variables: string[];
  source?: string;
  readonly?: boolean;
  activeVersionId?: string;
}

export interface BackendRulepack {
  id: string;
  name: string;
  path: string;
  prompts: BackendRulepackPrompt[];
}

export interface BackendPromptDetail {
  prompt: BackendRulepackPrompt;
  content: string;
  version?: BackendPromptVersion;
}

export interface BackendPromptVersion {
  id: string;
  promptId: string;
  name: string;
  description: string;
  content: string;
  source: "official" | "user" | string;
  readonly: boolean;
  variables: string[];
  createdAt: string;
  updatedAt: string;
}

export interface BackendPromptTemplateGroup {
  prompt: BackendRulepackPrompt;
  official: BackendPromptVersion;
  userVersions: BackendPromptVersion[];
  activeVersionId: string;
}

export interface BackendPromptLibrary {
  groups: BackendPromptTemplateGroup[];
}

export interface BackendLlmLog {
  id: string;
  time: string;
  level: "info" | "success" | "warning" | "error";
  stageId?: string;
  label?: string;
  promptId?: string;
  provider?: string;
  protocol?: string;
  model?: string;
  baseUrl?: string;
  statusCode?: number;
  durationMs?: number;
  message: string;
  detail?: string;
  responsePreview?: string;
  responseText?: string;
  messages?: Array<{ role: string; content: string }>;
  messagesPreview?: Array<{ role: string; chars: number; preview: string }>;
  responseChars?: number;
  request?: {
    messageCount?: number;
    systemChars?: number;
    userChars?: number;
    jsonMode?: boolean;
  };
}

export interface BackendImageLog {
  id: string;
  taskId?: string;
  time: string;
  level: "info" | "success" | "warning" | "error";
  message: string;
  provider?: string;
  model?: string;
  baseUrl?: string;
  protocol?: string;
  promptPreview?: string;
  url?: string;
  statusCode?: number;
  detail?: string;
  payload?: unknown;
  imageCount?: number;
}

export interface BackendImageTask {
  taskId: string;
  category?: "image";
  type?: string;
  status: "running" | "success" | "error" | "warning";
  provider?: string;
  model?: string;
  baseUrl?: string;
  protocol?: string;
  promptPreview?: string;
  startedAt: string;
  endedAt?: string;
  updatedAt?: string;
  message?: string;
  imageCount?: number;
  selected?: { id?: string; label?: string; url?: string; path?: string };
  candidates?: Array<{ id?: string; label?: string; url?: string; path?: string }>;
  assetId?: string;
  assetKind?: string;
  versionId?: string;
  projectId?: string;
}

export function getBackendHealth() {
  return backendRequest<BackendHealth>("/api/health");
}

export function getBackendSettings() {
  return backendRequest<BackendSettings>("/api/settings");
}

export function saveBackendLlmSettings(config: LlmExecutorConfig) {
  const { apiKey, ...rest } = config;
  const body = apiKey?.trim() && apiKey !== "******" ? { ...rest, apiKey } : rest;
  return backendRequest<BackendSettings>("/api/settings/llm", {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

export function listBackendLlmProviders() {
  return backendRequest<{ providers: LlmProviderCatalog[] }>("/api/settings/llm-providers");
}

export function createBackendLlmProvider(input: { name?: string; protocol?: LlmExecutorConfig["protocol"] } = {}) {
  return backendRequest<{ settings: BackendSettings; providers: LlmProviderCatalog[] }>("/api/settings/llm-providers", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function deleteBackendLlmProvider(providerId: string) {
  return backendRequest<{ settings: BackendSettings; providers: LlmProviderCatalog[] }>(`/api/settings/llm-providers/${encodeURIComponent(providerId)}`, {
    method: "DELETE",
  });
}

export function testBackendLlmSettings(config: LlmExecutorConfig) {
  const { apiKey, ...rest } = config;
  const body = apiKey?.trim() && apiKey !== "******" ? { ...rest, apiKey } : rest;
  return backendRequest<LlmConnectionTestResult>("/api/settings/llm/test", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function listBackendLlmModels(config: LlmExecutorConfig) {
  const { apiKey, ...rest } = config;
  const body = apiKey?.trim() && apiKey !== "******" ? { ...rest, apiKey } : rest;
  return backendRequest<LlmModelListResult>("/api/settings/llm/models", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function saveBackendGeneralSettings(config: BackendSettings["general"]) {
  return backendRequest<BackendSettings>("/api/settings/general", {
    method: "PUT",
    body: JSON.stringify(config),
  });
}

export function saveBackendAgentSettings(config: AgentProviderConfig) {
  const { apiKey, ...rest } = config;
  const body = apiKey?.trim() && apiKey !== "******" ? { ...rest, apiKey } : rest;
  return backendRequest<BackendSettings>("/api/settings/agent", {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

export function createBackendAgentProvider(input: Partial<AgentProviderConfig> = {}) {
  return backendRequest<{ settings: BackendSettings }>("/api/settings/agent-providers", { method: "POST", body: JSON.stringify(input) });
}

export function deleteBackendAgentProvider(providerId: string) {
  return backendRequest<{ settings: BackendSettings }>(`/api/settings/agent-providers/${encodeURIComponent(providerId)}`, { method: "DELETE" });
}

export function testBackendAgentSettings(config: AgentProviderConfig) {
  const { apiKey, ...rest } = config;
  const body = apiKey?.trim() && apiKey !== "******" ? { ...rest, apiKey } : rest;
  return backendRequest<LlmConnectionTestResult>("/api/settings/agent/test", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function listBackendAgentModels(config: AgentProviderConfig) {
  const { apiKey, ...rest } = config;
  const body = apiKey?.trim() && apiKey !== "******" ? { ...rest, apiKey } : rest;
  return backendRequest<LlmModelListResult>("/api/settings/agent/models", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function listBackendImageProviders() {
  return backendRequest<{ providers: ImageProviderCatalog[] }>("/api/settings/image-providers");
}

export function createBackendImageProvider(input: { name?: string; protocol?: string } = {}) {
  return backendRequest<{ settings: BackendSettings }>("/api/settings/image-providers", { method: "POST", body: JSON.stringify(input) });
}

export function deleteBackendImageProvider(providerId: string) {
  return backendRequest<{ settings: BackendSettings }>(`/api/settings/image-providers/${encodeURIComponent(providerId)}`, { method: "DELETE" });
}

export function listBackendImageModels(config: { protocol: string; baseUrl?: string; apiKey?: string }) {
  return backendRequest<{ endpoint: string; models: string[]; categories: Record<string, "image" | "video" | "llm" | "other"> }>("/api/settings/image/models", { method: "POST", body: JSON.stringify(config) });
}

export function testBackendImageSettings(config: { protocol: string; baseUrl?: string; apiKey?: string }) {
  return backendRequest<{ ok: boolean; protocol: string; endpoint: string; modelCount: number; models: string[]; categories: Record<string, "image" | "video" | "llm" | "other"> }>("/api/settings/image/test", { method: "POST", body: JSON.stringify(config) });
}

export function saveBackendImageSettings(config: ImageGenerationConfig) {
  const { apiKey, ...rest } = config;
  const body = apiKey?.trim() ? { ...rest, apiKey } : rest;
  return backendRequest<BackendSettings>("/api/settings/image", {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

export function getBackendImageApiKey(provider?: string) {
  const query = provider ? `?provider=${encodeURIComponent(provider)}` : "";
  return backendRequest<{ apiKey: string }>(`/api/settings/image/key${query}`);
}

export function listBackendVideoProviders() {
  return backendRequest<{ providers: VideoProviderCatalog[] }>("/api/settings/video-providers");
}

export function createBackendVideoProvider(input: { name?: string; protocol?: string } = {}) {
  return backendRequest<{ settings: BackendSettings; providers: VideoProviderCatalog[] }>("/api/settings/video-providers", { method: "POST", body: JSON.stringify(input) });
}

export function deleteBackendVideoProvider(providerId: string) {
  return backendRequest<{ settings: BackendSettings; providers: VideoProviderCatalog[] }>(`/api/settings/video-providers/${encodeURIComponent(providerId)}`, { method: "DELETE" });
}

export function saveBackendVideoSettings(config: VideoGenerationConfig & { apiKey?: string }) {
  const { apiKey, ...rest } = config;
  const body = apiKey?.trim() && apiKey !== "******" ? { ...rest, apiKey } : rest;
  return backendRequest<BackendSettings>("/api/settings/video", { method: "PUT", body: JSON.stringify(body) });
}

export function listBackendVideoModels(config: { baseUrl: string; apiKey?: string }) {
  return backendRequest<{ endpoint: string; models: string[] }>("/api/settings/video/models", { method: "POST", body: JSON.stringify(config) });
}

export function testBackendVideoSettings(config: { baseUrl: string; apiKey?: string }) {
  return backendRequest<{ ok: boolean; endpoint: string; modelCount: number }>("/api/settings/video/test", { method: "POST", body: JSON.stringify(config) });
}

export function getBackendLlmApiKey(provider?: string) {
  const query = provider ? `?provider=${encodeURIComponent(provider)}` : "";
  return backendRequest<{ apiKey: string }>(`/api/settings/llm/key${query}`);
}

export function listBackendRulepacks() {
  return backendRequest<{ rulepacks: BackendRulepack[] }>("/api/rulepacks");
}

export function loadBackendPromptLibrary() {
  return backendRequest<BackendPromptLibrary>("/api/rulepacks/library");
}

export function loadBackendPrompt(promptId: string) {
  return backendRequest<BackendPromptDetail>(`/api/rulepacks/prompts/${encodeURIComponent(promptId)}`);
}

export function createBackendPromptVersion(input: { promptId: string; sourceVersionId?: string; name?: string; description?: string; content?: string }) {
  return backendRequest<{ version: BackendPromptVersion; library: BackendPromptLibrary }>("/api/rulepacks/versions", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function updateBackendPromptVersion(versionId: string, input: { name?: string; description?: string; content?: string }) {
  return backendRequest<{ version: BackendPromptVersion; library: BackendPromptLibrary }>(`/api/rulepacks/versions/${encodeURIComponent(versionId)}`, {
    method: "PUT",
    body: JSON.stringify(input),
  });
}

export function deleteBackendPromptVersion(versionId: string) {
  return backendRequest<{ ok: true; library: BackendPromptLibrary }>(`/api/rulepacks/versions/${encodeURIComponent(versionId)}`, {
    method: "DELETE",
  });
}

export function activateBackendPromptVersion(promptId: string, versionId: string) {
  return backendRequest<{ version: BackendPromptVersion; library: BackendPromptLibrary }>("/api/rulepacks/prompts/active", {
    method: "PUT",
    body: JSON.stringify({ promptId, versionId }),
  });
}

export function listBackendLlmLogs(limit = 80) {
  return backendRequest<{ logs: BackendLlmLog[] }>(`/api/logs/llm?limit=${limit}`);
}

export function getBackendLlmLog(logId: string) {
  return backendRequest<{ log: BackendLlmLog }>(`/api/logs/llm/${encodeURIComponent(logId)}`);
}

export function clearBackendLlmLogs() {
  return backendRequest<{ ok: true }>("/api/logs/llm", { method: "DELETE" });
}

export function listBackendImageLogs(limit = 100) {
  return backendRequest<{ logs: BackendImageLog[] }>(`/api/logs/image?limit=${limit}`);
}

export function listBackendImageTasks(limit = 100) {
  return backendRequest<{ tasks: BackendImageTask[] }>(`/api/logs/image/tasks?limit=${limit}`);
}

export function getBackendImageLog(logId: string) {
  return backendRequest<{ log: BackendImageLog }>(`/api/logs/image/${encodeURIComponent(logId)}`);
}

export function clearBackendImageLogs() {
  return backendRequest<{ ok: true }>("/api/logs/image", { method: "DELETE" });
}
