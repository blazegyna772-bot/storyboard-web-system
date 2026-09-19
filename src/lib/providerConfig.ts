export type LlmProviderMode = "openai-compatible";
export type ReasoningEffort = "default" | "none" | "low" | "medium" | "high" | "xhigh" | "max";

export interface LlmExecutorConfig {
  mode: LlmProviderMode;
  provider: string;
  name: string;
  protocol: "openai-chat-completions" | "openai-responses";
  model: string;
  baseUrl?: string;
  apiKey?: string;
  hasApiKey: boolean;
  temperature: number;
  reasoningEffort: ReasoningEffort;
  jsonMode: boolean;
}

export interface ImageGenerationConfig {
  mode: "provider";
  provider: string;
  model: string;
  baseUrl?: string;
  runtimeBaseUrl?: string;
  apiKey?: string;
  hasApiKey: boolean;
  aspectRatio: string;
  imageSize: string;
  quality: string;
  size: string;
  requestTimeout: number;
  downloadTimeout: number;
  profiles?: Record<string, ImageProviderProfile>;
  presets?: ImageGenerationPreset[];
}

export interface ImageGenerationPreset {
  id: string;
  name: string;
  provider: string;
  model: string;
  baseUrl?: string;
  runtimeBaseUrl?: string;
  aspectRatio: string;
  imageSize: string;
  quality: string;
  size: string;
  requestTimeout: number;
  downloadTimeout: number;
}

export interface ImageProviderProfile {
  name: string;
  baseUrl: string;
  runtimeBaseUrl: string;
  apiKey: string;
  hasApiKey: boolean;
  templateId?: string;
  protocol?: string;
  model?: string;
  models?: string[];
  builtin?: boolean;
}
