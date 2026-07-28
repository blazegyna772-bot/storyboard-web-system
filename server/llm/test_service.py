from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from server.llm.models import ChatMessage, LlmChatRequest
from server.llm.service import call_llm
from server.settings.models import LlmProviderProfile, LlmSettings


class FakeResponse:
    is_success = True
    status_code = 200

    def __init__(self, payload: dict):
        self.payload = payload
        self.text = "ok"

    def json(self):
        return self.payload


class FakeAsyncClient:
    def __init__(self, response: FakeResponse):
        self.response = response
        self.url = ""
        self.payload = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    async def post(self, url: str, *, headers: dict, json: dict):
        self.url = url
        self.payload = json
        return self.response


class LlmServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_responses_protocol_uses_responses_endpoint_and_normalizes_output(self):
        response = FakeResponse({
            "id": "resp-1",
            "status": "completed",
            "output": [{"type": "message", "content": [{"type": "output_text", "text": "OK"}]}],
        })
        client = FakeAsyncClient(response)
        profile = LlmProviderProfile(
            name="Responses 线路",
            protocol="openai-responses",
            baseUrl="https://example.com/coding",
            model="test-model",
            apiKey="test-key",
        )
        settings = LlmSettings(provider="custom", **profile.model_dump(), profiles={"custom": profile})

        with patch("server.llm.service.get_settings", return_value=SimpleNamespace(llm=settings)), \
             patch("httpx.AsyncClient", return_value=client), \
             patch("server.llm.service.append_llm_log"):
            result = await call_llm(LlmChatRequest(
                provider="custom",
                messages=[ChatMessage(role="user", content="ping")],
                maxTokens=12,
                jsonMode=False,
            ))

        self.assertEqual(client.url, "https://example.com/coding/responses")
        self.assertEqual(client.payload["input"], [{"role": "user", "content": "ping"}])
        self.assertEqual(client.payload["max_output_tokens"], 12)
        self.assertFalse(client.payload["store"])
        self.assertNotIn("messages", client.payload)
        self.assertNotIn("temperature", client.payload)
        self.assertEqual(result["choices"][0]["message"]["content"], "OK")


if __name__ == "__main__":
    unittest.main()
