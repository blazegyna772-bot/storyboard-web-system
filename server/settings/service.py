from __future__ import annotations

from server.core.config import APP_SETTINGS_FILE
from server.image_providers.registry import get_model_catalog, get_provider_catalog
from server.llm_providers.registry import get_llm_provider_catalog, list_llm_provider_catalogs
from server.settings.models import AppSettings, AppSettingsPublic, GeneralSettings, ImageSettings, ImageSettingsPublic, LlmProviderProfile, LlmSettings, LlmSettingsPublic
from server.storage.json_io import read_json, write_json


def default_llm_profile(provider_id: str) -> LlmProviderProfile:
    provider = get_llm_provider_catalog(provider_id)
    if not provider:
        return LlmProviderProfile()
    return LlmProviderProfile(
        model=str(provider.get("defaultModel") or ""),
        baseUrl=str((provider.get("baseUrls") or [{}])[0].get("url") or "") if provider.get("baseUrls") else "",
    )


def normalize_llm_profile(provider_id: str, data: dict | None) -> LlmProviderProfile:
    provider = get_llm_provider_catalog(provider_id)
    profile = LlmProviderProfile(**(data or {}))
    if provider:
        base_urls = [str(item.get("url") or "") for item in provider.get("baseUrls", []) if item.get("url")]
        if not provider.get("allowCustomBaseUrl") and base_urls:
            profile.baseUrl = profile.baseUrl if profile.baseUrl in base_urls else base_urls[0]
        profile.baseUrl = profile.baseUrl.strip()
        models = [str(item.get("id") or "") for item in provider.get("models", []) if item.get("id")]
        default_model = str(provider.get("defaultModel") or (models[0] if models else ""))
        if not profile.model or (not provider.get("allowCustomModel") and models and profile.model not in models):
            profile.model = default_model
    profile.temperature = max(0.0, min(float(profile.temperature), 2.0))
    profile.apiKey = profile.apiKey.strip()
    return profile


def normalize_llm_settings(data: dict | None) -> LlmSettings:
    incoming = data or {}
    provider_ids = {provider["id"] for provider in list_llm_provider_catalogs()}
    provider_id = str(incoming.get("provider") or "deepseek")
    if provider_ids and provider_id not in provider_ids:
        provider_id = "deepseek" if "deepseek" in provider_ids else sorted(provider_ids)[0]
    raw_profiles = incoming.get("profiles") if isinstance(incoming.get("profiles"), dict) else {}
    profiles: dict[str, LlmProviderProfile] = {}
    for stored_provider, stored_profile in raw_profiles.items():
        if stored_provider in provider_ids and isinstance(stored_profile, dict):
            profiles[stored_provider] = normalize_llm_profile(stored_provider, stored_profile)

    active_base = profiles.get(provider_id, default_llm_profile(provider_id)).model_dump()
    for field in ("model", "baseUrl", "apiKey", "temperature", "jsonMode"):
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
    settings = ImageSettings(**incoming)
    provider = get_provider_catalog(settings.provider) or get_provider_catalog("geeknow")
    if provider:
        settings.provider = provider["id"]
        if not any(model["id"] == settings.model for model in provider["models"]):
            settings.model = provider["defaultModel"]
        model = get_model_catalog(settings.provider, settings.model)
        if model:
            settings.aspectRatio = settings.aspectRatio if settings.aspectRatio in model.get("aspectRatios", []) else model.get("defaultAspectRatio", settings.aspectRatio)
            image_sizes = model.get("imageSizes", [])
            if image_sizes:
                settings.imageSize = settings.imageSize if settings.imageSize in image_sizes else model.get("defaultImageSize", image_sizes[0])
            else:
                settings.imageSize = ""
            size_map = model.get("sizeMap") or {}
            if size_map:
                settings.size = size_map.get(settings.aspectRatio, model.get("defaultSize", settings.size))
            else:
                settings.size = model.get("defaultSize", settings.size)
            if not settings.baseUrl:
                settings.baseUrl = provider["baseUrls"][0]["url"]
            if settings.runtimeBaseUrl and not any(item.get("url") == settings.runtimeBaseUrl for item in provider.get("baseUrls", [])):
                settings.runtimeBaseUrl = ""
    settings.requestTimeout = max(30, min(int(settings.requestTimeout), 900))
    settings.downloadTimeout = max(30, min(int(settings.downloadTimeout), 900))
    settings.hasApiKey = bool(settings.apiKey.strip())
    return settings


def normalize_general_settings(data: dict | None) -> GeneralSettings:
    incoming = data or {}
    settings = GeneralSettings(**incoming)
    settings.imageConcurrency = max(1, min(int(settings.imageConcurrency), 8))
    return settings


def get_settings() -> AppSettings:
    parsed = read_json(APP_SETTINGS_FILE, {})
    general = normalize_general_settings(parsed.get("general") if isinstance(parsed, dict) else {})
    llm = normalize_llm_settings(parsed.get("llm") if isinstance(parsed, dict) else {})
    image = normalize_image_settings(parsed.get("image") if isinstance(parsed, dict) else {})
    return AppSettings(general=general, llm=llm, image=image)


def write_settings(settings: AppSettings) -> None:
    write_json(APP_SETTINGS_FILE, {
        "general": settings.general.model_dump(),
        "llm": settings.llm.model_dump(),
        "image": settings.image.model_dump(),
    })


def save_llm_settings(data: dict) -> AppSettingsPublic:
    current = get_settings()
    provider_id = str(data.get("provider") or current.llm.provider)
    profiles = {provider: profile.model_dump() for provider, profile in current.llm.profiles.items()}
    active = profiles.get(provider_id, default_llm_profile(provider_id).model_dump())
    for field in ("model", "baseUrl", "temperature", "jsonMode"):
        if field in data:
            active[field] = data[field]
    submitted_key = str(data.get("apiKey") or "")
    if submitted_key and submitted_key != "******":
        active["apiKey"] = submitted_key
    profiles[provider_id] = active
    llm = normalize_llm_settings({"provider": provider_id, "profiles": profiles})
    next_settings = AppSettings(general=current.general, llm=llm, image=current.image)
    write_settings(next_settings)
    return public_settings(next_settings)


def preview_llm_settings(data: dict) -> tuple[str, LlmProviderProfile]:
    current = get_settings().llm
    provider_id = str(data.get("provider") or current.provider)
    base = current.profiles.get(provider_id, default_llm_profile(provider_id)).model_dump()
    for field in ("model", "baseUrl", "temperature", "jsonMode"):
        if field in data:
            base[field] = data[field]
    submitted_key = str(data.get("apiKey") or "")
    if submitted_key and submitted_key != "******":
        base["apiKey"] = submitted_key
    return provider_id, normalize_llm_profile(provider_id, base)


def public_llm_provider_catalogs() -> list[dict]:
    current = get_settings().llm
    providers = []
    for catalog in list_llm_provider_catalogs():
        provider_id = str(catalog["id"])
        profile = current.profiles.get(provider_id, default_llm_profile(provider_id))
        providers.append({
            **catalog,
            "hasApiKey": bool(profile.apiKey),
            "config": {
                "model": profile.model,
                "baseUrl": profile.baseUrl,
                "temperature": profile.temperature,
                "jsonMode": profile.jsonMode,
            },
        })
    return providers


def save_image_settings(data: dict) -> AppSettingsPublic:
    current = get_settings()
    incoming = {**current.image.model_dump(), **data}
    if "apiKey" not in data and current.image.apiKey:
        incoming["apiKey"] = current.image.apiKey
    image = normalize_image_settings(incoming)
    next_settings = AppSettings(general=current.general, llm=current.llm, image=image)
    write_settings(next_settings)
    return public_settings(next_settings)


def save_general_settings(data: dict) -> AppSettingsPublic:
    current = get_settings()
    general = normalize_general_settings({**current.general.model_dump(), **data})
    next_settings = AppSettings(general=general, llm=current.llm, image=current.image)
    write_settings(next_settings)
    return public_settings(next_settings)


def public_settings(settings: AppSettings | None = None) -> AppSettingsPublic:
    current = settings or get_settings()
    return AppSettingsPublic(
        general=current.general,
        llm=LlmSettingsPublic(
            provider=current.llm.provider,
            model=current.llm.model,
            baseUrl=current.llm.baseUrl,
            hasApiKey=current.llm.hasApiKey,
            temperature=current.llm.temperature,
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
            size=current.image.size,
            requestTimeout=current.image.requestTimeout,
            downloadTimeout=current.image.downloadTimeout,
        ),
    )


def get_llm_api_key(provider_id: str | None = None) -> str:
    settings = get_settings().llm
    target_provider = provider_id or settings.provider
    profile = settings.profiles.get(target_provider)
    return profile.apiKey if profile else ""


def get_image_api_key() -> str:
    return get_settings().image.apiKey
