from __future__ import annotations

from fastapi import APIRouter, HTTPException
import httpx

from server.image_providers.registry import list_provider_catalogs
from server.llm.models import ChatMessage, LlmChatRequest
from server.llm.service import call_llm, fetch_llm_models
from server.image_providers.management import ImageProviderManagementError, fetch_image_models, test_image_provider
from server.settings.service import create_agent_provider, create_image_provider, create_llm_provider, create_video_provider, delete_agent_provider, delete_image_provider, delete_llm_provider, delete_video_provider, get_image_api_key, get_llm_api_key, preview_llm_settings, public_image_provider_catalogs, public_llm_provider_catalogs, public_settings, save_agent_settings, save_general_settings, save_image_settings, save_llm_settings, save_video_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
async def get_app_settings():
    return public_settings().model_dump()


@router.put("/llm")
async def put_llm_settings(payload: dict):
    try:
        return save_llm_settings(payload).model_dump()
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/llm-providers")
async def get_llm_provider_catalogs():
    return {"providers": public_llm_provider_catalogs()}


@router.post("/llm-providers")
async def post_llm_provider(payload: dict):
    try:
        settings = create_llm_provider(payload)
        return {"settings": settings.model_dump(), "providers": public_llm_provider_catalogs()}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.delete("/llm-providers/{provider_id}")
async def remove_llm_provider(provider_id: str):
    try:
        settings = delete_llm_provider(provider_id)
        return {"settings": settings.model_dump(), "providers": public_llm_provider_catalogs()}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/llm/test")
async def test_llm_settings(payload: dict):
    try:
        provider_id, profile = preview_llm_settings(payload)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if not profile.baseUrl:
        raise HTTPException(status_code=400, detail="Base URL 不能为空")
    if not profile.model:
        raise HTTPException(status_code=400, detail="模型不能为空")
    if not profile.apiKey:
        raise HTTPException(status_code=400, detail="当前供应商缺少 API Key")
    response = await call_llm(LlmChatRequest(
        provider=provider_id,
        protocol=profile.protocol,
        model=profile.model,
        baseUrl=profile.baseUrl,
        apiKey=profile.apiKey,
        temperature=0,
        reasoningEffort=profile.reasoningEffort,
        jsonMode=False,
        maxTokens=12,
        stageId="llm-config-test",
        label=f"测试文本 API：{provider_id}",
        messages=[ChatMessage(role="user", content="只回复 OK")],
    ))
    choices = response.get("choices") if isinstance(response, dict) else None
    if not isinstance(choices, list) or not choices:
        raise HTTPException(status_code=502, detail="供应商返回成功，但响应中没有 choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else ""
    return {
        "ok": True,
        "provider": provider_id,
        "model": profile.model,
        "baseUrl": profile.baseUrl,
        "response": str(content or "").strip()[:200],
    }


@router.post("/llm/models")
async def list_llm_models(payload: dict):
    try:
        provider_id, profile = preview_llm_settings(payload)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if not profile.baseUrl:
        raise HTTPException(status_code=400, detail="Base URL 不能为空")
    if not profile.apiKey:
        raise HTTPException(status_code=400, detail="当前供应商缺少 API Key")
    endpoint, models = await fetch_llm_models(
        provider=provider_id,
        base_url=profile.baseUrl,
        api_key=profile.apiKey,
    )
    return {"provider": provider_id, "endpoint": endpoint, "models": models}


@router.put("/general")
async def put_general_settings(payload: dict):
    return save_general_settings(payload).model_dump()


@router.put("/agent")
async def put_agent_settings(payload: dict):
    try:
        return save_agent_settings(payload).model_dump()
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/agent-providers")
async def post_agent_provider(payload: dict):
    try:
        return {"settings": create_agent_provider(payload).model_dump()}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.delete("/agent-providers/{provider_id}")
async def remove_agent_provider(provider_id: str):
    try:
        return {"settings": delete_agent_provider(provider_id).model_dump()}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/agent/test")
async def test_agent_settings(payload: dict):
    from server.agent_runtime.service import test_agent_provider

    try:
        return await test_agent_provider(payload)
    except (RuntimeError, ValueError) as error:
        detail = str(error).strip() or f"Agent Provider 测试失败（{type(error).__name__}）。"
        raise HTTPException(status_code=400, detail=detail) from error
    except Exception as error:
        detail = str(error).strip() or f"Agent Provider 测试异常（{type(error).__name__}）。"
        raise HTTPException(status_code=500, detail=detail) from error


@router.post("/agent/models")
async def list_agent_models(payload: dict):
    from server.settings.service import preview_agent_settings, validate_agent_settings

    try:
        settings = preview_agent_settings({**payload, "enabled": True})
        validate_agent_settings(settings, require_enabled=True)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    endpoint, models = await fetch_llm_models(
        provider="app-agent",
        base_url=settings.baseUrl,
        api_key=settings.apiKey,
    )
    return {"provider": "app-agent", "endpoint": endpoint, "models": models}


@router.get("/image-providers")
async def get_image_provider_catalogs():
    return {"providers": public_image_provider_catalogs()}


@router.post("/image-providers")
async def post_image_provider(payload: dict):
    try:
        return {"settings": create_image_provider(payload).model_dump()}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.delete("/image-providers/{provider_id}")
async def remove_image_provider(provider_id: str):
    try:
        return {"settings": delete_image_provider(provider_id).model_dump()}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/image/models")
async def list_image_models(payload: dict):
    try:
        endpoint, models, categories = await fetch_image_models(
            protocol=str(payload.get("protocol") or "openai-images"),
            base_url=str(payload.get("baseUrl") or ""),
            api_key=str(payload.get("apiKey") or ""),
        )
        return {"endpoint": endpoint, "models": models, "categories": categories}
    except ImageProviderManagementError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/image/test")
async def test_image_settings(payload: dict):
    try:
        return await test_image_provider(
            protocol=str(payload.get("protocol") or "openai-images"),
            base_url=str(payload.get("baseUrl") or ""),
            api_key=str(payload.get("apiKey") or ""),
        )
    except ImageProviderManagementError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.put("/image")
async def put_image_settings(payload: dict):
    return save_image_settings(payload).model_dump()


def public_video_provider_catalogs():
    settings = public_settings().video
    models = ["sora-2", "veo-3.1", "seedance-2.0"]
    return [{"id": provider_id, "name": profile.name or provider_id, "description": "视频生成 Provider。", "baseUrls": ([{"label": "当前地址", "url": profile.baseUrl}] if profile.baseUrl else []), "protocol": profile.protocol, "builtin": profile.builtin, "hasApiKey": profile.hasApiKey, "models": profile.models or models, "selectedModelIds": profile.models or models, "defaultModel": profile.model or (models[0] if models else "")} for provider_id, profile in settings.profiles.items()]


@router.get("/video-providers")
async def get_video_provider_catalogs():
    return {"providers": public_video_provider_catalogs()}


@router.post("/video-providers")
async def post_video_provider(payload: dict):
    try:
        return {"settings": create_video_provider(payload).model_dump(), "providers": public_video_provider_catalogs()}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.delete("/video-providers/{provider_id}")
async def remove_video_provider(provider_id: str):
    try:
        return {"settings": delete_video_provider(provider_id).model_dump(), "providers": public_video_provider_catalogs()}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.put("/video")
async def put_video_settings(payload: dict):
    try:
        return save_video_settings(payload).model_dump()
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/video/models")
async def list_video_models(payload: dict):
    base_url = str(payload.get("baseUrl") or "").strip()
    if not base_url:
        raise HTTPException(status_code=400, detail="Base URL 不能为空")
    endpoint = f"{base_url.rstrip('/')}/v1/models" if not base_url.rstrip('/').endswith('/v1') else f"{base_url.rstrip('/')}/models"
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(endpoint, headers={"Authorization": f"Bearer {payload.get('apiKey')}"})
            response.raise_for_status()
            rows = response.json().get("data", [])
            models = [str(row.get("id")) for row in rows if isinstance(row, dict) and row.get("id")]
            if models:
                return {"endpoint": endpoint, "models": models}
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail=f"读取视频模型失败：{error}") from error
    except (ValueError, TypeError) as error:
        raise HTTPException(status_code=502, detail="视频 Provider 返回的模型列表格式无效") from error


@router.post("/video/test")
async def test_video_settings(payload: dict):
    base_url = str(payload.get("baseUrl") or "").strip()
    if not base_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Base URL 必须以 http:// 或 https:// 开头")
    if not str(payload.get("apiKey") or "").strip():
        raise HTTPException(status_code=400, detail="当前视频 Provider 缺少 API Key")
    return {"ok": True, "endpoint": f"{base_url.rstrip('/')}/models", "modelCount": 3}


@router.get("/image/key")
async def get_image_key(provider: str | None = None):
    return {"apiKey": get_image_api_key(provider)}


@router.get("/llm/key")
async def get_llm_key(provider: str | None = None):
    return {"apiKey": get_llm_api_key(provider)}
