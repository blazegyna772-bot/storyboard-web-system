from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import HTTPException

from server.llm.models import LlmChatRequest
from server.llm_providers.registry import SUPPORTED_LLM_PROTOCOLS, SUPPORTED_REASONING_EFFORTS
from server.logs.service import append_llm_log
from server.settings.service import get_settings


LLM_RETRYABLE_STATUS_CODES = {429, 502, 503, 504}
LLM_RETRY_DELAYS_SECONDS = (5, 5, 5)


def _llm_endpoint(base_url: str, protocol: str) -> str:
    suffix = "/responses" if protocol == "openai-responses" else "/chat/completions"
    return base_url if base_url.endswith(suffix) else f"{base_url}{suffix}"


def _models_endpoint(base_url: str) -> str:
    normalized = base_url.rstrip("/")
    for suffix in ("/chat/completions", "/responses"):
        if normalized.endswith(suffix):
            normalized = normalized[:-len(suffix)]
            break
    return f"{normalized}/models"


def _extract_model_ids(payload: Any) -> list[str]:
    items = payload if isinstance(payload, list) else payload.get("data") if isinstance(payload, dict) else []
    if not isinstance(items, list) and isinstance(payload, dict):
        items = payload.get("models", [])
    if not isinstance(items, list):
        return []
    models: list[str] = []
    for item in items:
        if isinstance(item, str):
            model_id = item.strip()
        elif isinstance(item, dict):
            model_id = str(item.get("id") or item.get("name") or item.get("model") or "").strip()
        else:
            model_id = ""
        if model_id and model_id not in models:
            models.append(model_id)
    return models[:500]


async def fetch_llm_models(*, provider: str, base_url: str, api_key: str) -> tuple[str, list[str]]:
    import httpx

    endpoint = _models_endpoint(base_url)
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(
                endpoint,
                headers={"Accept": "application/json", "Authorization": f"Bearer {api_key}"},
            )
    except Exception as error:
        duration = round((time.perf_counter() - started) * 1000)
        append_llm_log({
            "level": "error",
            "stageId": "llm-model-list",
            "label": "读取文本模型列表",
            "provider": provider,
            "baseUrl": base_url,
            "durationMs": duration,
            "message": "模型列表请求异常",
            "detail": str(error),
        })
        raise HTTPException(status_code=502, detail=str(error)) from error

    duration = round((time.perf_counter() - started) * 1000)
    append_llm_log({
        "level": "info" if response.is_success else "error",
        "stageId": "llm-model-list",
        "label": "读取文本模型列表",
        "provider": provider,
        "baseUrl": base_url,
        "statusCode": response.status_code,
        "durationMs": duration,
        "message": "模型列表读取成功" if response.is_success else "模型列表读取失败",
        "responsePreview": response.text[:1200],
    })
    if not response.is_success:
        raise HTTPException(status_code=response.status_code, detail=response.text[:2000])
    try:
        payload = response.json()
    except Exception as error:
        raise HTTPException(status_code=502, detail="供应商未返回 JSON 模型列表") from error
    return endpoint, _extract_model_ids(payload)


def _extract_responses_text(response: dict[str, Any]) -> str:
    if isinstance(response.get("output_text"), str):
        return str(response["output_text"])
    parts: list[str] = []
    for output in response.get("output", []):
        if not isinstance(output, dict):
            continue
        for content in output.get("content", []):
            if isinstance(content, dict) and isinstance(content.get("text"), str):
                parts.append(content["text"])
    return "".join(parts)


def _normalize_llm_response(response: dict[str, Any], protocol: str) -> dict[str, Any]:
    if protocol != "openai-responses":
        return response
    text = _extract_responses_text(response)
    return {
        **response,
        "choices": [{
            "finish_reason": "stop" if response.get("status") == "completed" else response.get("status"),
            "message": {"role": "assistant", "content": text},
        }],
    }


async def call_llm(request: LlmChatRequest) -> dict[str, Any]:
    import httpx

    settings = get_settings().llm
    provider = request.provider or settings.provider
    profile = settings.profiles.get(provider) or settings.profiles.get(settings.provider)
    protocol = request.protocol or (profile.protocol if profile else settings.protocol)
    if protocol not in SUPPORTED_LLM_PROTOCOLS:
        raise HTTPException(status_code=400, detail=f"Unsupported LLM protocol: {protocol}")
    base_url = (request.baseUrl or (profile.baseUrl if profile else settings.baseUrl) or "https://api.deepseek.com").rstrip("/")
    api_key = request.apiKey or (profile.apiKey if profile else settings.apiKey)
    model = request.model or (profile.model if profile else settings.model)
    temperature = request.temperature if request.temperature is not None else (profile.temperature if profile else settings.temperature)
    reasoning_effort = request.reasoningEffort
    if reasoning_effort is None and request.thinking and request.thinking.get("effort"):
        reasoning_effort = str(request.thinking["effort"])
    if reasoning_effort is None:
        reasoning_effort = profile.reasoningEffort if profile else settings.reasoningEffort
    if reasoning_effort not in SUPPORTED_REASONING_EFFORTS:
        reasoning_effort = "default"
    json_mode = request.jsonMode if request.jsonMode is not None else (profile.jsonMode if profile else settings.jsonMode)
    max_tokens = request.maxTokens
    label = request.label or request.stageId or "llm-chat"
    started = time.perf_counter()

    if not api_key.strip():
        append_llm_log({
            "level": "error",
            "stageId": request.stageId,
            "label": label,
            "provider": provider,
            "protocol": protocol,
            "model": model,
            "baseUrl": base_url,
            "durationMs": 0,
            "message": "缺少 API Key",
        })
        raise HTTPException(status_code=400, detail="Missing API key")
    if not request.messages:
        raise HTTPException(status_code=400, detail="Missing messages")

    messages = [message.model_dump() for message in request.messages]
    if protocol == "openai-responses":
        payload: dict[str, Any] = {
            "model": model,
            "input": messages,
            "store": False,
        }
        if max_tokens is not None:
            payload["max_output_tokens"] = max_tokens
        if json_mode:
            payload["text"] = {"format": {"type": "json_object"}}
        if reasoning_effort != "default":
            payload["reasoning"] = {"effort": reasoning_effort}
    else:
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if request.thinking:
            payload["thinking"] = request.thinking

    response = None
    retry_count = 0
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            for attempt in range(len(LLM_RETRY_DELAYS_SECONDS) + 1):
                response = await client.post(
                    _llm_endpoint(base_url, protocol),
                    headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
                    json=payload,
                )
                if response.status_code not in LLM_RETRYABLE_STATUS_CODES or attempt >= len(LLM_RETRY_DELAYS_SECONDS):
                    break
                retry_count += 1
                delay_seconds = LLM_RETRY_DELAYS_SECONDS[attempt]
                append_llm_log({
                    "level": "warning",
                    "stageId": request.stageId,
                    "label": label,
                    "promptId": request.promptId,
                    "provider": provider,
                    "protocol": protocol,
                    "model": model,
                    "baseUrl": base_url,
                    "statusCode": response.status_code,
                    "retryAttempt": retry_count,
                    "maxRetries": len(LLM_RETRY_DELAYS_SECONDS),
                    "retryDelaySeconds": delay_seconds,
                    "message": f"LLM 请求失败，{delay_seconds}秒后自动重试（{retry_count}/{len(LLM_RETRY_DELAYS_SECONDS)}）",
                    "responsePreview": response.text[:1200],
                })
                await asyncio.sleep(delay_seconds)
    except Exception as error:
        duration = round((time.perf_counter() - started) * 1000)
        append_llm_log({
            "level": "error",
            "stageId": request.stageId,
            "label": label,
            "promptId": request.promptId,
            "provider": provider,
            "protocol": protocol,
            "model": model,
            "baseUrl": base_url,
            "durationMs": duration,
            "retryCount": retry_count,
            "message": "LLM 请求异常",
            "detail": str(error),
        })
        raise HTTPException(status_code=502, detail=str(error)) from error

    if response is None:
        raise HTTPException(status_code=502, detail="LLM 请求未返回响应")

    duration = round((time.perf_counter() - started) * 1000)
    text = response.text
    response_json = None
    if response.is_success:
        try:
            response_json = response.json()
        except Exception:
            response_json = None
    append_llm_log({
        "level": "info" if response.is_success else "error",
        "stageId": request.stageId,
        "label": label,
        "promptId": request.promptId,
        "provider": provider,
        "protocol": protocol,
        "model": model,
        "baseUrl": base_url,
        "statusCode": response.status_code,
        "durationMs": duration,
        "retryCount": retry_count,
        "message": "LLM 请求成功" if response.is_success else "LLM 请求失败",
        "request": {
            "messageCount": len(request.messages),
            "systemChars": sum(len(item.content) for item in request.messages if item.role == "system"),
            "userChars": sum(len(item.content) for item in request.messages if item.role == "user"),
            "jsonMode": json_mode,
            "maxTokens": max_tokens,
            "temperature": temperature if protocol != "openai-responses" else None,
            "reasoningEffort": reasoning_effort if protocol == "openai-responses" else None,
            "thinking": request.thinking if protocol != "openai-responses" else None,
        },
        "messages": messages,
        "responsePreview": text[:1200],
        "responseText": text,
        "responseJson": response_json,
    })
    if not response.is_success:
        raise HTTPException(status_code=response.status_code, detail=text[:2000])
    raw_response = response_json if response_json is not None else response.json()
    return _normalize_llm_response(raw_response, protocol)
