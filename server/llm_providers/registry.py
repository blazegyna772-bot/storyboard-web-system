from __future__ import annotations

from typing import Any

from server.core.config import bundled_providerpacks_dir
from server.storage.json_io import read_json


SUPPORTED_LLM_PROTOCOLS = {"openai-chat-completions", "openai-responses"}
SUPPORTED_REASONING_EFFORTS = {"default", "none", "low", "medium", "high", "xhigh", "max"}


def list_llm_provider_catalogs() -> list[dict[str, Any]]:
    provider_dir = bundled_providerpacks_dir() / "llm"
    providers: list[dict[str, Any]] = []
    for path in sorted(provider_dir.glob("*.json")):
        data = read_json(path, None)
        if not isinstance(data, dict) or not data.get("id"):
            continue
        if data.get("protocol") not in SUPPORTED_LLM_PROTOCOLS:
            continue
        if not isinstance(data.get("baseUrls"), list) or not isinstance(data.get("models"), list):
            continue
        providers.append(data)
    return providers


def get_llm_provider_catalog(provider_id: str) -> dict[str, Any] | None:
    return next((provider for provider in list_llm_provider_catalogs() if provider["id"] == provider_id), None)
