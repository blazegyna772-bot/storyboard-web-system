from __future__ import annotations

from uuid import uuid4

from server.core.config import APP_SETTINGS_FILE
from server.image_providers.registry import get_model_catalog, get_provider_catalog, list_provider_catalogs
from server.llm_providers.registry import SUPPORTED_LLM_PROTOCOLS, SUPPORTED_REASONING_EFFORTS, get_llm_provider_catalog, list_llm_provider_catalogs
from server.settings.models import AgentProviderProfile, AgentProviderSettings, AgentProviderSettingsPublic, AppSettings, AppSettingsPublic, GeneralSettings, ImageProviderProfile, ImageSettings, ImageSettingsPublic, LlmProviderProfile, LlmSettings, LlmSettingsPublic, VideoProviderProfile, VideoSettings, VideoSettingsPublic
from server.storage.json_io import read_json, write_json


def default_llm_profile(provider_id: str) -> LlmProviderProfile:
    provider = get_llm_provider_catalog(provider_id)
    if not provider:
        return LlmProviderProfile(name=provider_id)
    return LlmProviderProfile(
        name=str(provider.get("name") or provider_id),
        protocol=str(provider.get("protocol") or "openai-chat-completions"),
        builtin=bool(provider.get("builtin")),
        templateId=provider_id,
        model=str(provider.get("defaultModel") or ""),
        baseUrl=str((provider.get("baseUrls") or [{}])[0].get("url") or "") if provider.get("baseUrls") else "",
    )


def normalize_llm_profile(provider_id: str, data: dict | None) -> LlmProviderProfile:
    incoming = data or {}
    direct_provider = get_llm_provider_catalog(provider_id)
    template_id = str(incoming.get("templateId") or (provider_id if direct_provider else ""))
    provider = get_llm_provider_catalog(template_id) if template_id else direct_provider
    profile = LlmProviderProfile(**incoming)
    if provider:
        profile.name = profile.name.strip() or str(provider.get("name") or provider_id)
        profile.protocol = str(profile.protocol or provider.get("protocol") or "openai-chat-completions")
        profile.builtin = bool(provider.get("builtin")) and provider_id == provider.get("id")
        profile.templateId = str(provider.get("id") or template_id)
        base_urls = [str(item.get("url") or "") for item in provider.get("baseUrls", []) if item.get("url")]
        if not provider.get("allowCustomBaseUrl") and base_urls:
            profile.baseUrl = profile.baseUrl if profile.baseUrl in base_urls else base_urls[0]
        profile.baseUrl = profile.baseUrl.strip()
        models = [str(item.get("id") or "") for item in provider.get("models", []) if item.get("id")]
        default_model = str(provider.get("defaultModel") or (models[0] if models else ""))
        if not profile.model or (not provider.get("allowCustomModel") and models and profile.model not in models):
            profile.model = default_model
    else:
        profile.name = profile.name.strip() or provider_id
        profile.builtin = False
    if profile.protocol not in SUPPORTED_LLM_PROTOCOLS:
        profile.protocol = "openai-chat-completions"
    profile.model = profile.model.strip()
    profile.baseUrl = profile.baseUrl.strip()
    profile.temperature = max(0.0, min(float(profile.temperature), 2.0))
    if profile.reasoningEffort not in SUPPORTED_REASONING_EFFORTS:
        profile.reasoningEffort = "default"
    if profile.protocol != "openai-responses":
        profile.reasoningEffort = "default"
    profile.apiKey = profile.apiKey.strip()
    return profile


def normalize_llm_settings(data: dict | None) -> LlmSettings:
    incoming = data or {}
    raw_profiles = incoming.get("profiles") if isinstance(incoming.get("profiles"), dict) else {}
    profiles: dict[str, LlmProviderProfile] = {}
    for stored_provider, stored_profile in raw_profiles.items():
        if isinstance(stored_profile, dict):
            profiles[stored_provider] = normalize_llm_profile(stored_provider, stored_profile)

    for catalog in list_llm_provider_catalogs():
        provider_id = str(catalog["id"])
        if catalog.get("builtin") and provider_id not in profiles:
            profiles[provider_id] = default_llm_profile(provider_id)

    provider_id = str(incoming.get("provider") or "deepseek")
    if provider_id not in profiles and get_llm_provider_catalog(provider_id):
        profiles[provider_id] = default_llm_profile(provider_id)
    if provider_id not in profiles:
        provider_id = "deepseek" if "deepseek" in profiles else next(iter(profiles), "deepseek")

    active_base = profiles.get(provider_id, default_llm_profile(provider_id)).model_dump()
    for field in ("name", "protocol", "builtin", "templateId", "model", "baseUrl", "apiKey", "temperature", "reasoningEffort", "jsonMode"):
        if field in incoming:
            active_base[field] = incoming[field]
    active_profile = normalize_llm_profile(provider_id, active_base)
    profiles[provider_id] = active_profile
    return LlmSettings(
        provider=provider_id,
        **active_profile.model_dump(),
        hasApiKey=bool(active_profile.apiKey),
        profiles=profiles,
    )


def normalize_image_settings(data: dict | None) -> ImageSettings:
    incoming = data or {}
    raw_profiles = incoming.get("profiles") if isinstance(incoming.get("profiles"), dict) else {}
    profiles: dict[str, ImageProviderProfile] = {}
    for provider_id, raw_profile in raw_profiles.items():
        if not isinstance(raw_profile, dict):
            continue
        profile = ImageProviderProfile(**raw_profile)
        profile.name = profile.name.strip() or str(provider_id)
        profile.baseUrl = profile.baseUrl.strip().rstrip("/")
        profile.runtimeBaseUrl = profile.runtimeBaseUrl.strip().rstrip("/")
        profile.apiKey = profile.apiKey.strip()
        profile.hasApiKey = bool(profile.apiKey)
        profile.templateId = profile.templateId.strip()
        profile.protocol = profile.protocol if profile.protocol in {"openai-images", "gemini-generate-content"} else "openai-images"
        profile.model = profile.model.strip()
        profile.models = [str(item).strip() for item in profile.models if str(item).strip()]
        profiles[str(provider_id)] = profile

    settings = ImageSettings(**{key: value for key, value in incoming.items() if key != "profiles"})
    provider = get_provider_catalog(settings.provider)
    if provider is None and settings.provider in profiles:
        stored_profile = profiles[settings.provider]
        provider = {
            "id": settings.provider,
            "name": stored_profile.name or settings.provider,
            "models": [],
            "baseUrls": [],
            "defaultModel": stored_profile.model,
        }
    provider = provider or get_provider_catalog("geeknow")
    if provider:
        settings.provider = provider["id"]
        selected_profile = profiles.get(settings.provider)
        if selected_profile and selected_profile.models and settings.model not in selected_profile.models:
            settings.model = selected_profile.models[0]
        if provider["models"] and not any(model["id"] == settings.model for model in provider["models"]):
            settings.model = provider["defaultModel"]
        model = get_model_catalog(settings.provider, settings.model)
        if model:
            settings.aspectRatio = settings.aspectRatio if settings.aspectRatio in model.get("aspectRatios", []) else model.get("defaultAspectRatio", settings.aspectRatio)
            image_sizes = model.get("imageSizes", [])
            if image_sizes:
                settings.imageSize = settings.imageSize if settings.imageSize in image_sizes else model.get("defaultImageSize", image_sizes[0])
            else:
                settings.imageSize = ""
            qualities = model.get("qualities", [])
            if qualities:
                settings.quality = settings.quality if settings.quality in qualities else model.get("defaultQuality", qualities[0])
            size_map = model.get("sizeMap") or {}
            if size_map:
                settings.size = size_map.get(settings.aspectRatio, model.get("defaultSize", settings.size))
            else:
                settings.size = model.get("defaultSize", settings.size)
            if not settings.baseUrl:
                settings.baseUrl = provider["baseUrls"][0]["url"]
            if settings.runtimeBaseUrl and not any(item.get("url") == settings.runtimeBaseUrl for item in provider.get("baseUrls", [])):
                settings.runtimeBaseUrl = ""
        # Keep the selected site credentials in the profile map. The selected
        # provider is only the current run target, not a globally activated site.
        profile = profiles.get(settings.provider, ImageProviderProfile(name=str(provider.get("name") or settings.provider)))
        profile.name = profile.name.strip() or str(provider.get("name") or settings.provider)
        profile.templateId = str(provider.get("id") or settings.provider)
        profile.protocol = str((get_model_catalog(settings.provider, settings.model) or {}).get("protocol") or profile.protocol)
        profile.model = settings.model
        profile.baseUrl = settings.baseUrl
        profile.runtimeBaseUrl = settings.runtimeBaseUrl
        if settings.apiKey.strip():
            profile.apiKey = settings.apiKey.strip()
        profile.hasApiKey = bool(profile.apiKey)
        profiles[settings.provider] = profile
    settings.requestTimeout = max(30, min(int(settings.requestTimeout), 900))
    settings.downloadTimeout = max(30, min(int(settings.downloadTimeout), 900))
    settings.hasApiKey = bool(settings.apiKey.strip())
    settings.profiles = profiles
    return settings


def normalize_general_settings(data: dict | None) -> GeneralSettings:
    incoming = data or {}
    settings = GeneralSettings(**incoming)
    settings.imageConcurrency = max(1, min(int(settings.imageConcurrency), 8))
    settings.assetImageSelectionRule = settings.assetImageSelectionRule if settings.assetImageSelectionRule in {"first", "latest"} else "first"
    return settings


def normalize_agent_settings(data: dict | None) -> AgentProviderSettings:
    incoming = data or {}
    raw_profiles = incoming.get("profiles") if isinstance(incoming.get("profiles"), dict) else {}
    profiles: dict[str, AgentProviderProfile] = {}
    for provider_id, raw in raw_profiles.items():
        if isinstance(raw, dict):
            profile = AgentProviderProfile(**raw)
            profile.name = profile.name.strip() or provider_id
            profile.baseUrl = profile.baseUrl.strip().rstrip("/")
            profile.model = profile.model.strip()
            profile.apiKey = profile.apiKey.strip()
            if profile.builtin and str(provider_id) == "deepseek" and profile.baseUrl == "https://api.deepseek.com" and profile.model in {"", "deepseek-chat"}:
                profile.model = "deepseek-flash"
            if profile.reasoningEffort not in {"default", "minimal", "low", "medium", "high", "xhigh"}:
                profile.reasoningEffort = "default"
            profiles[str(provider_id)] = profile
    if "deepseek" not in profiles:
        profiles["deepseek"] = AgentProviderProfile(name="DeepSeek 官方", baseUrl="https://api.deepseek.com", model="deepseek-flash", builtin=True)
    provider_id = str(incoming.get("provider") or "").strip()
    legacy = {key: incoming[key] for key in ("name", "baseUrl", "model", "apiKey", "enabled", "reasoningEffort") if key in incoming}
    if not profiles:
        profiles = {"deepseek": profiles["deepseek"]}
        if legacy.get("baseUrl") or legacy.get("apiKey") or legacy.get("model"):
            provider_id = provider_id or "custom"
            profiles[provider_id] = AgentProviderProfile(**legacy, builtin=False)
    provider_id = provider_id if provider_id in profiles else ("custom" if "custom" in profiles else next(iter(profiles), "deepseek"))
    active = profiles[provider_id]
    for key in ("name", "baseUrl", "model", "apiKey", "enabled", "reasoningEffort"):
        if key in legacy and (not raw_profiles or key in incoming.get("_active_fields", [])):
            setattr(active, key, legacy[key])
    active.name = active.name.strip() or provider_id
    active.baseUrl = active.baseUrl.strip().rstrip("/")
    active.model = active.model.strip()
    active.apiKey = active.apiKey.strip()
    profiles[provider_id] = active
    return AgentProviderSettings(provider=provider_id, profiles=profiles, enabled=active.enabled, name=active.name, baseUrl=active.baseUrl, model=active.model, apiKey=active.apiKey, hasApiKey=bool(active.apiKey), reasoningEffort=active.reasoningEffort)


def get_settings() -> AppSettings:
    parsed = read_json(APP_SETTINGS_FILE, {})
    general = normalize_general_settings(parsed.get("general") if isinstance(parsed, dict) else {})
    llm = normalize_llm_settings(parsed.get("llm") if isinstance(parsed, dict) else {})
    image = normalize_image_settings(parsed.get("image") if isinstance(parsed, dict) else {})
    video = normalize_video_settings(parsed.get("video") if isinstance(parsed, dict) else {})
    agent = normalize_agent_settings(parsed.get("agent") if isinstance(parsed, dict) else {})
    return AppSettings(general=general, llm=llm, image=image, video=video, agent=agent)


def write_settings(settings: AppSettings) -> None:
    write_json(APP_SETTINGS_FILE, {
        "general": settings.general.model_dump(),
        "llm": settings.llm.model_dump(),
        "image": settings.image.model_dump(),
        "video": settings.video.model_dump(),
        "agent": settings.agent.model_dump(),
    })


def normalize_video_settings(data: dict | None) -> VideoSettings:
    incoming = data or {}
    raw_profiles = incoming.get("profiles") if isinstance(incoming.get("profiles"), dict) else {}
    profiles: dict[str, VideoProviderProfile] = {}
    for provider_id, raw in raw_profiles.items():
        if not isinstance(raw, dict):
            continue
        profile = VideoProviderProfile(**raw)
        profile.name = profile.name.strip() or str(provider_id)
        profile.baseUrl = profile.baseUrl.strip().rstrip("/")
        profile.apiKey = profile.apiKey.strip()
        profile.hasApiKey = bool(profile.apiKey)
        profile.model = profile.model.strip()
        profile.models = list(dict.fromkeys(str(item).strip() for item in profile.models if str(item).strip()))
        profiles[str(provider_id)] = profile
    geeknow = profiles.get("geeknow") or VideoProviderProfile(name="Geeknow 视频", baseUrl="https://api.geeknow.ai", protocol="openai-videos", builtin=True)
    geeknow.builtin = True
    geeknow.name = geeknow.name or "Geeknow 视频"
    geeknow.baseUrl = geeknow.baseUrl or "https://api.geeknow.ai"
    profiles["geeknow"] = geeknow
    provider = str(incoming.get("provider") or "geeknow")
    if provider not in profiles:
        provider = "geeknow"
    active = profiles[provider]
    model = str(incoming.get("model") or active.model or (active.models[0] if active.models else ""))
    if active.models and model not in active.models:
        model = active.models[0]
    return VideoSettings(provider=provider, baseUrl=str(incoming.get("baseUrl") or active.baseUrl), apiKey=str(incoming.get("apiKey") or active.apiKey), hasApiKey=bool(str(incoming.get("apiKey") or active.apiKey).strip()), model=model, aspectRatio=str(incoming.get("aspectRatio") or "16:9"), durationSeconds=max(1, min(int(incoming.get("durationSeconds") or 5), 60)), quality=str(incoming.get("quality") or "standard"), profiles=profiles)


def save_video_settings(data: dict) -> AppSettingsPublic:
    current = get_settings()
    selected = str(data.get("provider") or current.video.provider)
    profiles = {key: value.model_dump() for key, value in current.video.profiles.items()}
    if selected not in profiles:
        raise ValueError("视频供应商不存在")
    active = profiles[selected]
    for field in ("name", "baseUrl", "protocol", "model", "models"):
        if field in data and not active.get("builtin"):
            active[field] = data[field]
    for field in ("baseUrl", "model", "aspectRatio", "durationSeconds", "quality"):
        if field in data:
            data[field] = data[field]
    submitted_key = str(data.get("apiKey") or "")
    if submitted_key and submitted_key != "******":
        active["apiKey"] = submitted_key
    profiles[selected] = active
    video = normalize_video_settings({**current.video.model_dump(), **data, "provider": selected, "profiles": profiles, "apiKey": active.get("apiKey", "")})
    next_settings = AppSettings(general=current.general, llm=current.llm, image=current.image, video=video, agent=current.agent)
    write_settings(next_settings)
    return public_settings(next_settings)


def create_video_provider(data: dict | None = None) -> AppSettingsPublic:
    current = get_settings(); payload = data or {}; provider_id = f"video-custom-{uuid4().hex[:8]}"
    profile = VideoProviderProfile(name=str(payload.get("name") or "自定义视频站点"), protocol=str(payload.get("protocol") or "openai-videos"), builtin=False)
    profiles = {key: value.model_dump() for key, value in current.video.profiles.items()}; profiles[provider_id] = profile.model_dump()
    video = normalize_video_settings({**current.video.model_dump(), "provider": provider_id, "profiles": profiles})
    next_settings = AppSettings(general=current.general, llm=current.llm, image=current.image, video=video, agent=current.agent); write_settings(next_settings); return public_settings(next_settings)


def delete_video_provider(provider_id: str) -> AppSettingsPublic:
    current = get_settings(); profile = current.video.profiles.get(provider_id)
    if not profile: raise ValueError("视频供应商不存在")
    if profile.builtin: raise ValueError("内置视频供应商不能删除")
    profiles = {key: value.model_dump() for key, value in current.video.profiles.items() if key != provider_id}
    video = normalize_video_settings({**current.video.model_dump(), "provider": "geeknow" if current.video.provider == provider_id else current.video.provider, "profiles": profiles})
    next_settings = AppSettings(general=current.general, llm=current.llm, image=current.image, video=video, agent=current.agent); write_settings(next_settings); return public_settings(next_settings)


def save_llm_settings(data: dict) -> AppSettingsPublic:
    current = get_settings()
    provider_id = str(data.get("provider") or current.llm.provider)
    profiles = {provider: profile.model_dump() for provider, profile in current.llm.profiles.items()}
    if provider_id not in profiles:
        if get_llm_provider_catalog(provider_id):
            profiles[provider_id] = default_llm_profile(provider_id).model_dump()
        else:
            raise ValueError("文本供应商不存在")
    active = profiles[provider_id]
    editable_fields = ("model", "baseUrl", "temperature", "reasoningEffort", "jsonMode") if active.get("builtin") else ("name", "protocol", "model", "baseUrl", "temperature", "reasoningEffort", "jsonMode")
    for field in editable_fields:
        if field in data:
            active[field] = data[field]
    if not active.get("builtin") and "protocol" in data:
        active["templateId"] = "openai-responses" if data["protocol"] == "openai-responses" else "openai-compatible"
    submitted_key = str(data.get("apiKey") or "")
    if submitted_key and submitted_key != "******":
        active["apiKey"] = submitted_key
    profiles[provider_id] = active
    llm = normalize_llm_settings({"provider": provider_id, "profiles": profiles})
    next_settings = AppSettings(general=current.general, llm=llm, image=current.image, video=current.video, agent=current.agent)
    write_settings(next_settings)
    return public_settings(next_settings)


def create_llm_provider(data: dict | None = None) -> AppSettingsPublic:
    current = get_settings()
    incoming = data or {}
    protocol = str(incoming.get("protocol") or "openai-chat-completions")
    if protocol not in SUPPORTED_LLM_PROTOCOLS:
        raise ValueError("不支持的文本接口类型")
    template_id = "openai-responses" if protocol == "openai-responses" else "openai-compatible"
    provider_id = f"llm-{uuid4().hex[:12]}"
    profile = default_llm_profile(template_id).model_dump()
    profile.update({
        "name": str(incoming.get("name") or "新供应商"),
        "protocol": protocol,
        "builtin": False,
        "templateId": template_id,
        "model": str(incoming.get("model") or profile.get("model") or ""),
        "baseUrl": str(incoming.get("baseUrl") or profile.get("baseUrl") or ""),
    })
    profiles = {provider: stored.model_dump() for provider, stored in current.llm.profiles.items()}
    profiles[provider_id] = normalize_llm_profile(provider_id, profile).model_dump()
    llm = normalize_llm_settings({"provider": provider_id, "profiles": profiles})
    next_settings = AppSettings(general=current.general, llm=llm, image=current.image, video=current.video, agent=current.agent)
    write_settings(next_settings)
    return public_settings(next_settings)


def delete_llm_provider(provider_id: str) -> AppSettingsPublic:
    current = get_settings()
    profile = current.llm.profiles.get(provider_id)
    if not profile:
        raise ValueError("文本供应商不存在")
    if profile.builtin:
        raise ValueError("内置供应商不能删除")
    profiles = {provider: stored.model_dump() for provider, stored in current.llm.profiles.items() if provider != provider_id}
    next_provider = current.llm.provider if current.llm.provider in profiles else ("deepseek" if "deepseek" in profiles else next(iter(profiles), ""))
    if not next_provider:
        raise ValueError("至少需要保留一个文本供应商")
    llm = normalize_llm_settings({"provider": next_provider, "profiles": profiles})
    next_settings = AppSettings(general=current.general, llm=llm, image=current.image, video=current.video, agent=current.agent)
    write_settings(next_settings)
    return public_settings(next_settings)


def preview_llm_settings(data: dict) -> tuple[str, LlmProviderProfile]:
    current = get_settings().llm
    provider_id = str(data.get("provider") or current.provider)
    if provider_id not in current.profiles:
        raise ValueError("文本供应商不存在")
    base = current.profiles[provider_id].model_dump()
    for field in ("name", "protocol", "model", "baseUrl", "temperature", "reasoningEffort", "jsonMode"):
        if field in data:
            base[field] = data[field]
    if "protocol" in data and not base.get("builtin"):
        base["templateId"] = "openai-responses" if data["protocol"] == "openai-responses" else "openai-compatible"
    submitted_key = str(data.get("apiKey") or "")
    if submitted_key and submitted_key != "******":
        base["apiKey"] = submitted_key
    return provider_id, normalize_llm_profile(provider_id, base)


def public_llm_provider_catalogs() -> list[dict]:
    current = get_settings().llm
    providers = []
    for provider_id, profile in current.profiles.items():
        catalog = get_llm_provider_catalog(profile.templateId or provider_id) or {}
        providers.append({
            **catalog,
            "id": provider_id,
            "name": profile.name,
            "description": str(catalog.get("description") or "用户自定义文本供应商。"),
            "protocol": profile.protocol,
            "builtin": profile.builtin,
            "baseUrls": catalog.get("baseUrls") or [],
            "models": catalog.get("models") or [],
            "defaultModel": str(catalog.get("defaultModel") or ""),
            "allowCustomBaseUrl": bool(catalog.get("allowCustomBaseUrl", True)),
            "allowCustomModel": bool(catalog.get("allowCustomModel", True)),
            "hasApiKey": bool(profile.apiKey),
            "config": {
                "name": profile.name,
                "protocol": profile.protocol,
                "model": profile.model,
                "baseUrl": profile.baseUrl,
                "temperature": profile.temperature,
                "reasoningEffort": profile.reasoningEffort,
                "jsonMode": profile.jsonMode,
            },
        })
    return providers


def save_image_settings(data: dict) -> AppSettingsPublic:
    current = get_settings()
    incoming = {**current.image.model_dump(), **data}
    selected_provider = str(data.get("provider") or current.image.provider)
    # A provider switch selects that site's stored credential. Do not leak the
    # previous site's key into the new request when the UI omits apiKey.
    if "apiKey" not in data and selected_provider in current.image.profiles:
        incoming["apiKey"] = current.image.profiles[selected_provider].apiKey
    elif "apiKey" not in data and current.image.apiKey:
        incoming["apiKey"] = current.image.apiKey
    image = normalize_image_settings(incoming)
    next_settings = AppSettings(general=current.general, llm=current.llm, image=image, video=current.video, agent=current.agent)
    write_settings(next_settings)
    return public_settings(next_settings)


def save_general_settings(data: dict) -> AppSettingsPublic:
    current = get_settings()
    general = normalize_general_settings({**current.general.model_dump(), **data})
    next_settings = AppSettings(general=general, llm=current.llm, image=current.image, video=current.video, agent=current.agent)
    write_settings(next_settings)
    return public_settings(next_settings)


def preview_agent_settings(data: dict | None = None) -> AgentProviderSettings:
    current = get_settings().agent
    incoming = current.model_dump()
    payload = data or {}
    active_fields = [field for field in ("name", "baseUrl", "model", "apiKey", "enabled", "reasoningEffort") if field in payload and payload.get(field) not in ("", "******")]
    if "provider" in payload:
        incoming["provider"] = payload["provider"]
        selected = current.profiles.get(str(payload["provider"]))
        if selected and not any(field in payload for field in ("name", "baseUrl", "model", "apiKey", "enabled", "reasoningEffort")):
            incoming.update(selected.model_dump())
    if isinstance(payload.get("profiles"), dict):
        incoming["profiles"] = payload["profiles"]
    incoming["_active_fields"] = active_fields
    for field in ("enabled", "name", "baseUrl", "model", "reasoningEffort"):
        if field in payload:
            incoming[field] = payload[field]
    submitted_key = str(payload.get("apiKey") or "")
    if submitted_key and submitted_key != "******":
        incoming["apiKey"] = submitted_key
    return normalize_agent_settings(incoming)


def validate_agent_settings(settings: AgentProviderSettings, require_enabled: bool = False) -> None:
    if require_enabled and not settings.enabled:
        raise ValueError("请先启用 App Agent Provider。")
    if settings.enabled or require_enabled:
        if not settings.baseUrl:
            raise ValueError("Agent Provider 的 Base URL 不能为空。")
        if not settings.baseUrl.startswith(("https://", "http://")):
            raise ValueError("Agent Provider 的 Base URL 必须以 http:// 或 https:// 开头。")
        if not settings.model:
            raise ValueError("Agent Provider 的模型不能为空。")
        if not settings.apiKey:
            raise ValueError("Agent Provider 的 API Key 不能为空。")


def save_agent_settings(data: dict) -> AppSettingsPublic:
    current = get_settings()
    agent = preview_agent_settings(data)
    validate_agent_settings(agent)
    next_settings = AppSettings(general=current.general, llm=current.llm, image=current.image, video=current.video, agent=agent)
    write_settings(next_settings)
    return public_settings(next_settings)


def create_agent_provider(data: dict | None = None) -> AppSettingsPublic:
    current = get_settings()
    incoming = data or {}
    provider_id = f"agent-{uuid4().hex[:12]}"
    profile = AgentProviderProfile(
        name=str(incoming.get("name") or "新 Agent Provider"),
        baseUrl=str(incoming.get("baseUrl") or ""),
        model=str(incoming.get("model") or ""),
        apiKey=str(incoming.get("apiKey") or ""),
        enabled=False,
        builtin=False,
    )
    profiles = {key: value.model_dump() for key, value in current.agent.profiles.items()}
    profiles[provider_id] = profile.model_dump()
    next_agent = normalize_agent_settings({"provider": provider_id, "profiles": profiles})
    next_settings = AppSettings(general=current.general, llm=current.llm, image=current.image, video=current.video, agent=next_agent)
    write_settings(next_settings)
    return public_settings(next_settings)


def delete_agent_provider(provider_id: str) -> AppSettingsPublic:
    current = get_settings()
    profile = current.agent.profiles.get(provider_id)
    if not profile:
        raise ValueError("Agent Provider 不存在")
    if profile.builtin:
        raise ValueError("内置 Agent Provider 不能删除")
    profiles = {key: value.model_dump() for key, value in current.agent.profiles.items() if key != provider_id}
    next_provider = current.agent.provider if current.agent.provider in profiles else next(iter(profiles), "deepseek")
    next_agent = normalize_agent_settings({"provider": next_provider, "profiles": profiles})
    next_settings = AppSettings(general=current.general, llm=current.llm, image=current.image, video=current.video, agent=next_agent)
    write_settings(next_settings)
    return public_settings(next_settings)


def public_settings(settings: AppSettings | None = None) -> AppSettingsPublic:
    current = settings or get_settings()
    return AppSettingsPublic(
        general=current.general,
        llm=LlmSettingsPublic(
            provider=current.llm.provider,
            name=current.llm.name,
            protocol=current.llm.protocol,
            model=current.llm.model,
            baseUrl=current.llm.baseUrl,
            hasApiKey=current.llm.hasApiKey,
            temperature=current.llm.temperature,
            reasoningEffort=current.llm.reasoningEffort,
            jsonMode=current.llm.jsonMode,
        ),
        image=ImageSettingsPublic(
            provider=current.image.provider,
            model=current.image.model,
            baseUrl=current.image.baseUrl,
            runtimeBaseUrl=current.image.runtimeBaseUrl,
            hasApiKey=current.image.hasApiKey,
            aspectRatio=current.image.aspectRatio,
            imageSize=current.image.imageSize,
            quality=current.image.quality,
            size=current.image.size,
            requestTimeout=current.image.requestTimeout,
            downloadTimeout=current.image.downloadTimeout,
            presets=current.image.presets,
            profiles=current.image.profiles,
        ),
        video=VideoSettingsPublic(
            provider=current.video.provider,
            baseUrl=current.video.baseUrl,
            hasApiKey=current.video.hasApiKey,
            model=current.video.model,
            aspectRatio=current.video.aspectRatio,
            durationSeconds=current.video.durationSeconds,
            quality=current.video.quality,
            profiles=current.video.profiles,
        ),
        agent=AgentProviderSettingsPublic(
            enabled=current.agent.enabled,
            provider=current.agent.provider,
            name=current.agent.name,
            baseUrl=current.agent.baseUrl,
            model=current.agent.model,
            apiKey=current.agent.apiKey,
            hasApiKey=current.agent.hasApiKey,
            reasoningEffort=current.agent.reasoningEffort,
            profiles=current.agent.profiles,
        ),
    )


def get_llm_api_key(provider_id: str | None = None) -> str:
    settings = get_settings().llm
    target_provider = provider_id or settings.provider
    profile = settings.profiles.get(target_provider)
    return profile.apiKey if profile else ""


def get_image_api_key(provider_id: str | None = None) -> str:
    image = get_settings().image
    if provider_id:
        profile = image.profiles.get(provider_id)
        return profile.apiKey if profile else ""
    return image.apiKey


def public_image_provider_catalogs() -> list[dict]:
    current = get_settings().image
    catalogs = list_provider_catalogs()
    for provider_id, profile in current.profiles.items():
        existing = next((item for item in catalogs if item.get("id") == provider_id), None)
        if existing is not None:
            existing["selectedModelIds"] = profile.models or ([profile.model] if profile.model else [existing.get("defaultModel", "")])
            continue
        model_ids = profile.models or ([profile.model] if profile.model else [])
        protocol = profile.protocol
        template = get_provider_catalog(profile.templateId) or {}
        template_models = [item for item in template.get("models", []) if item.get("id") in model_ids]
        if not template_models:
            template_models = [{
                "id": model_id,
                "label": model_id,
                "protocol": protocol,
                "endpointTemplate": "{baseUrl}/v1/images/generations" if protocol == "openai-images" else "{baseUrl}/v1beta/models/{model}:generateContent",
                "aspectRatios": ["1:1", "16:9", "9:16", "4:3", "3:4"],
                "imageSizes": [] if protocol == "openai-images" else ["1K", "2K"],
                "sizeMap": {"1:1": "1024x1024", "16:9": "1920x1080", "9:16": "1080x1920"},
                "defaultAspectRatio": "16:9",
                "defaultImageSize": "" if protocol == "openai-images" else "1K",
                "defaultSize": "1920x1080",
                "supportsReferenceImages": True,
                "supportsMultipleImages": False,
            } for model_id in model_ids]
        catalogs.append({
            "id": provider_id,
            "name": profile.name or provider_id,
            "description": "用户配置的生图 Provider。",
            "baseUrls": ([{"label": "当前地址", "url": profile.baseUrl}] if profile.baseUrl else []),
            "defaultModel": profile.model or (model_ids[0] if model_ids else ""),
            "fields": [],
            "models": template_models,
            "selectedModelIds": model_ids,
        })
    return catalogs


def create_image_provider(data: dict | None = None) -> AppSettingsPublic:
    current = get_settings()
    payload = data or {}
    provider_id = f"image-custom-{uuid4().hex[:8]}"
    profile = ImageProviderProfile(
        name=str(payload.get("name") or "自定义生图站点").strip(),
        protocol=str(payload.get("protocol") or "openai-images"),
        builtin=False,
    )
    profiles = {key: value.model_dump() for key, value in current.image.profiles.items()}
    profiles[provider_id] = profile.model_dump()
    image = normalize_image_settings({
        **current.image.model_dump(),
        "provider": provider_id,
        "baseUrl": "",
        "apiKey": "",
        "model": "",
        "profiles": profiles,
    })
    image.profiles[provider_id] = profile
    next_settings = AppSettings(general=current.general, llm=current.llm, image=image, video=current.video, agent=current.agent)
    write_settings(next_settings)
    return public_settings(next_settings)


def delete_image_provider(provider_id: str) -> AppSettingsPublic:
    current = get_settings()
    profile = current.image.profiles.get(provider_id)
    if not profile:
        raise ValueError("生图 Provider 不存在")
    if profile.builtin:
        raise ValueError("内置生图 Provider 不能删除")
    profiles = {key: value.model_dump() for key, value in current.image.profiles.items() if key != provider_id}
    image = normalize_image_settings({**current.image.model_dump(), "profiles": profiles})
    if image.provider == provider_id:
        image.provider = "geeknow"
        image.apiKey = image.profiles.get("geeknow", ImageProviderProfile()).apiKey
    next_settings = AppSettings(general=current.general, llm=current.llm, image=image, video=current.video, agent=current.agent)
    write_settings(next_settings)
    return public_settings(next_settings)
