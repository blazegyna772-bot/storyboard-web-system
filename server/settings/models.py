from __future__ import annotations

from pydantic import BaseModel, Field


class LlmProviderProfile(BaseModel):
    name: str = ""
    protocol: str = "openai-chat-completions"
    builtin: bool = False
    templateId: str = ""
    model: str = ""
    baseUrl: str = ""
    apiKey: str = ""
    temperature: float = 0.2
    reasoningEffort: str = "default"
    jsonMode: bool = True


class LlmSettings(LlmProviderProfile):
    provider: str = "deepseek"
    hasApiKey: bool = False
    profiles: dict[str, LlmProviderProfile] = Field(default_factory=dict)


class LlmSettingsPublic(BaseModel):
    provider: str = "deepseek"
    name: str = "DeepSeek"
    protocol: str = "openai-chat-completions"
    model: str = "deepseek-chat"
    baseUrl: str = "https://api.deepseek.com"
    hasApiKey: bool = False
    temperature: float = 0.2
    reasoningEffort: str = "default"
    jsonMode: bool = True


class ImageSettings(BaseModel):
    provider: str = "geeknow"
    baseUrl: str = "https://api.geeknow.ai"
    runtimeBaseUrl: str = ""
    apiKey: str = ""
    hasApiKey: bool = False
    model: str = "gemini-3.1-flash-image-preview"
    aspectRatio: str = "16:9"
    imageSize: str = "1K"
    quality: str = "high"
    size: str = "1920x1080"
    requestTimeout: int = 300
    downloadTimeout: int = 300
    presets: list[dict] = Field(default_factory=list)
    profiles: dict[str, "ImageProviderProfile"] = Field(default_factory=dict)


class ImageProviderProfile(BaseModel):
    """Credentials are stored per site; provider is selected per generation run."""
    name: str = ""
    baseUrl: str = ""
    runtimeBaseUrl: str = ""
    apiKey: str = ""
    hasApiKey: bool = False
    templateId: str = ""
    protocol: str = "openai-images"
    model: str = ""
    models: list[str] = Field(default_factory=list)
    builtin: bool = False


class ImageSettingsPublic(BaseModel):
    provider: str = "geeknow"
    baseUrl: str = "https://api.geeknow.ai"
    runtimeBaseUrl: str = ""
    hasApiKey: bool = False
    model: str = "gemini-3.1-flash-image-preview"
    aspectRatio: str = "16:9"
    imageSize: str = "1K"
    quality: str = "high"
    size: str = "1920x1080"
    requestTimeout: int = 300
    downloadTimeout: int = 300
    presets: list[dict] = Field(default_factory=list)
    profiles: dict[str, ImageProviderProfile] = Field(default_factory=dict)


class VideoProviderProfile(BaseModel):
    name: str = ""
    baseUrl: str = ""
    apiKey: str = ""
    hasApiKey: bool = False
    protocol: str = "openai-videos"
    model: str = ""
    models: list[str] = Field(default_factory=list)
    builtin: bool = False


class VideoSettings(BaseModel):
    provider: str = "geeknow"
    baseUrl: str = "https://api.geeknow.ai"
    apiKey: str = ""
    hasApiKey: bool = False
    model: str = ""
    aspectRatio: str = "16:9"
    durationSeconds: int = 5
    quality: str = "standard"
    presets: list[dict] = Field(default_factory=list)
    profiles: dict[str, VideoProviderProfile] = Field(default_factory=dict)


class VideoSettingsPublic(BaseModel):
    provider: str = "geeknow"
    baseUrl: str = "https://api.geeknow.ai"
    hasApiKey: bool = False
    model: str = ""
    aspectRatio: str = "16:9"
    durationSeconds: int = 5
    quality: str = "standard"
    presets: list[dict] = Field(default_factory=list)
    profiles: dict[str, VideoProviderProfile] = Field(default_factory=dict)


class GeneralSettings(BaseModel):
    imageConcurrency: int = 2
    assetImageSelectionRule: str = "first"


class AgentProviderSettings(BaseModel):
    enabled: bool = False
    provider: str = "deepseek"
    name: str = "App Agent Provider"
    baseUrl: str = ""
    model: str = "deepseek-flash"
    apiKey: str = ""
    hasApiKey: bool = False
    reasoningEffort: str = "default"
    profiles: dict[str, "AgentProviderProfile"] = Field(default_factory=dict)


class AgentProviderProfile(BaseModel):
    name: str = ""
    baseUrl: str = ""
    model: str = ""
    apiKey: str = ""
    enabled: bool = False
    builtin: bool = False
    reasoningEffort: str = "default"


class AgentProviderSettingsPublic(BaseModel):
    enabled: bool = False
    provider: str = "deepseek"
    name: str = "App Agent Provider"
    baseUrl: str = ""
    model: str = ""
    apiKey: str = ""
    hasApiKey: bool = False
    reasoningEffort: str = "default"
    profiles: dict[str, AgentProviderProfile] = Field(default_factory=dict)


class AppSettings(BaseModel):
    general: GeneralSettings = GeneralSettings()
    llm: LlmSettings = LlmSettings()
    image: ImageSettings = ImageSettings()
    video: VideoSettings = VideoSettings()
    agent: AgentProviderSettings = AgentProviderSettings()


class AppSettingsPublic(BaseModel):
    general: GeneralSettings = GeneralSettings()
    llm: LlmSettingsPublic = LlmSettingsPublic()
    image: ImageSettingsPublic = ImageSettingsPublic()
    video: VideoSettingsPublic = VideoSettingsPublic()
    agent: AgentProviderSettingsPublic = AgentProviderSettingsPublic()
