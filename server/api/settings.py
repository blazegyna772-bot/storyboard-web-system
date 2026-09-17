from __future__ import annotations

from fastapi import APIRouter, HTTPException

from server.image_providers.registry import list_provider_catalogs
from server.llm.models import ChatMessage, LlmChatRequest
from server.llm.service import call_llm, fetch_llm_models
from server.settings.service import create_agent_provider, create_llm_provider, delete_agent_provider, delete_llm_provider, get_image_api_key, get_llm_api_key, preview_llm_settings, public_llm_provider_catalogs, public_settings, save_agent_settings, save_general_settings, save_image_settings, save_llm_settings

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
    return {"providers": list_provider_catalogs()}


@router.put("/image")
async def put_image_settings(payload: dict):
    return save_image_settings(payload).model_dump()


@router.get("/image/key")
async def get_image_key():
    return {"apiKey": get_image_api_key()}


@router.get("/llm/key")
async def get_llm_key(provider: str | None = None):
    return {"apiKey": get_llm_api_key(provider)}
