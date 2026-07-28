export type LlmProviderMode = "openai-compatible";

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
  size: string;
  requestTimeout: number;
  downloadTimeout: number;
}
