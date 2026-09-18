from __future__ import annotations

from typing import Any
import re

import httpx


class ImageProviderManagementError(ValueError):
    pass


def _base(value: str) -> str:
    return value.strip().rstrip("/")


async def fetch_image_models(*, protocol: str, base_url: str, api_key: str) -> tuple[str, list[str], dict[str, str]]:
    base = _base(base_url)
    if not base or not api_key:
        raise ImageProviderManagementError("Base URL 和 API Key 不能为空")
    if protocol == "openai-images":
        endpoint = f"{base}/v1/models"
        headers = {"Authorization": f"Bearer {api_key}"}
    elif protocol == "gemini-generate-content":
        endpoint = f"{base}/v1beta/models?key={api_key}"
        headers = {}
    else:
        raise ImageProviderManagementError(f"暂不支持的生图协议：{protocol}")
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(endpoint, headers=headers)
    if response.status_code >= 400:
        raise ImageProviderManagementError(f"读取模型失败 HTTP {response.status_code}: {response.text[:300]}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise ImageProviderManagementError("Provider 返回的模型列表不是 JSON") from exc
    items = payload.get("data") if protocol == "openai-images" else payload.get("models")
    models: list[str] = []
    categories: dict[str, str] = {}
    for item in items or []:
        if not isinstance(item, dict):
            continue
        model_id = str(item.get("id") or item.get("name") or "")
        if model_id.startswith("models/"):
            model_id = model_id.split("/", 1)[1]
        if model_id and model_id not in models:
            models.append(model_id)
            owner = str(item.get("owned_by") or "").lower()
            methods = " ".join(str(value).lower() for value in (item.get("supported_endpoint_types") or []))
            value = model_id.lower()
            if owner in {"sd", "image", "seedream", "flux"} or re.search(r"image|imagine|nano.?banana|seedream|flux|dall", value):
                categories[model_id] = "image"
            elif re.search(r"video|seedance|veo|sora|wan-|kling|hailuo|minimax-h3", value) or "video" in methods:
                categories[model_id] = "video"
            elif owner or re.search(r"gpt|claude|deepseek|gemini|qwen|llama|mistral|doubao|ernie", value):
                categories[model_id] = "llm"
            else:
                categories[model_id] = "other"
    return endpoint, models[:500], categories


async def test_image_provider(*, protocol: str, base_url: str, api_key: str) -> dict[str, Any]:
    endpoint, models, categories = await fetch_image_models(protocol=protocol, base_url=base_url, api_key=api_key)
    return {"ok": True, "protocol": protocol, "endpoint": endpoint, "modelCount": len(models), "models": models[:20], "categories": categories}
