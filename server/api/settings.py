from __future__ import annotations

from fastapi import APIRouter, HTTPException

from server.image_providers.registry import list_provider_catalogs
from server.llm.models import ChatMessage, LlmChatRequest
from server.llm.service import call_openai_compatible
from server.settings.service import get_image_api_key, get_llm_api_key, preview_llm_settings, public_llm_provider_catalogs, public_settings, save_general_settings, save_image_settings, save_llm_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
async def get_app_settings():
    return public_settings().model_dump()


@router.put("/llm")
async def put_llm_settings(payload: dict):
    return save_llm_settings(payload).model_dump()


@router.get("/llm-providers")
async def get_llm_provider_catalogs():
    return {"providers": public_llm_provider_catalogs()}


@router.post("/llm/test")
async def test_llm_settings(payload: dict):
    provider_id, profile = preview_llm_settings(payload)
    if not profile.baseUrl:
        raise HTTPException(status_code=400, detail="Base URL 不能为空")
    if not profile.model:
        raise HTTPException(status_code=400, detail="模型不能为空")
    if not profile.apiKey:
        raise HTTPException(status_code=400, detail="当前供应商缺少 API Key")
    response = await call_openai_compatible(LlmChatRequest(
        provider=provider_id,
        model=profile.model,
        baseUrl=profile.baseUrl,
        apiKey=profile.apiKey,
        temperature=0,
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


@router.put("/general")
async def put_general_settings(payload: dict):
    return save_general_settings(payload).model_dump()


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
