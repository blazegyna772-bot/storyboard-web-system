from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from server.llm.models import ChatMessage, LlmChatRequest
from server.llm.service import _extract_model_ids, _models_endpoint, call_llm, fetch_llm_models
from server.settings.models import LlmProviderProfile, LlmSettings


class FakeResponse:
    def __init__(self, payload: dict, *, status_code: int = 200, text: str = "ok"):
        self.payload = payload
        self.status_code = status_code
        self.is_success = 200 <= status_code < 300
        self.text = text

    def json(self):
        return self.payload


class FakeAsyncClient:
    def __init__(self, response: FakeResponse | list[FakeResponse]):
        self.responses = response if isinstance(response, list) else [response]
        self.url = ""
        self.payload = None
        self.post_count = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    async def post(self, url: str, *, headers: dict, json: dict):
        self.url = url
        self.payload = json
        response = self.responses[min(self.post_count, len(self.responses) - 1)]
        self.post_count += 1
        return response

    async def get(self, url: str, *, headers: dict):
        self.url = url
        self.payload = headers
        return self.responses[0]


class LlmServiceTests(unittest.IsolatedAsyncioTestCase):
    def test_models_endpoint_and_payload_variants(self):
        self.assertEqual(_models_endpoint("https://example.com/v1"), "https://example.com/v1/models")
        self.assertEqual(_models_endpoint("https://example.com/coding/responses"), "https://example.com/coding/models")
        self.assertEqual(_extract_model_ids({"data": [{"id": "model-a"}, {"id": "model-a"}, {"id": "model-b"}]}), ["model-a", "model-b"])
        self.assertEqual(_extract_model_ids({"models": ["model-c", {"name": "model-d"}]}), ["model-c", "model-d"])

    async def test_fetch_models_uses_current_base_url_and_key(self):
        client = FakeAsyncClient(FakeResponse({"data": [{"id": "gpt-a"}, {"id": "gpt-b"}]}))

        with patch("httpx.AsyncClient", return_value=client), patch("server.llm.service.append_llm_log"):
            endpoint, models = await fetch_llm_models(
                provider="custom",
                base_url="https://example.com/coding",
                api_key="test-key",
            )

        self.assertEqual(endpoint, "https://example.com/coding/models")
        self.assertEqual(models, ["gpt-a", "gpt-b"])
        self.assertEqual(client.payload["Authorization"], "Bearer test-key")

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
        self.assertNotIn("reasoning", client.payload)
        self.assertEqual(result["choices"][0]["message"]["content"], "OK")

    async def test_responses_protocol_sends_configured_reasoning_effort(self):
        response = FakeResponse({
            "id": "resp-2",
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
            reasoningEffort="high",
        )
        settings = LlmSettings(provider="custom", **profile.model_dump(), profiles={"custom": profile})

        with patch("server.llm.service.get_settings", return_value=SimpleNamespace(llm=settings)), \
             patch("httpx.AsyncClient", return_value=client), \
             patch("server.llm.service.append_llm_log"):
            await call_llm(LlmChatRequest(
                provider="custom",
                messages=[ChatMessage(role="user", content="ping")],
            ))

        self.assertEqual(client.payload["reasoning"], {"effort": "high"})

    async def test_responses_protocol_omits_output_limit_when_not_configured(self):
        response = FakeResponse({
            "id": "resp-3",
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
            await call_llm(LlmChatRequest(
                provider="custom",
                messages=[ChatMessage(role="user", content="ping")],
            ))

        self.assertNotIn("max_output_tokens", client.payload)

    async def test_chat_completions_omits_output_limit_when_not_configured(self):
        response = FakeResponse({
            "choices": [{"message": {"content": "OK"}}],
        })
        client = FakeAsyncClient(response)
        profile = LlmProviderProfile(
            name="Chat Completions 线路",
            protocol="openai-chat-completions",
            baseUrl="https://example.com/v1",
            model="test-model",
            apiKey="test-key",
        )
        settings = LlmSettings(provider="custom", **profile.model_dump(), profiles={"custom": profile})

        with patch("server.llm.service.get_settings", return_value=SimpleNamespace(llm=settings)), \
             patch("httpx.AsyncClient", return_value=client), \
             patch("server.llm.service.append_llm_log"):
            await call_llm(LlmChatRequest(
                provider="custom",
                messages=[ChatMessage(role="user", content="ping")],
            ))

        self.assertNotIn("max_tokens", client.payload)

    async def test_retries_transient_upstream_errors_three_times_with_five_second_delay(self):
        failed = FakeResponse({}, status_code=503, text='{"error":{"message":"资源不足"}}')
        succeeded = FakeResponse({"choices": [{"message": {"content": "OK"}}]})
        client = FakeAsyncClient([failed, failed, failed, succeeded])
        profile = LlmProviderProfile(
            name="重试线路",
            protocol="openai-chat-completions",
            baseUrl="https://example.com/v1",
            model="test-model",
            apiKey="test-key",
        )
        settings = LlmSettings(provider="custom", **profile.model_dump(), profiles={"custom": profile})

        with patch("server.llm.service.get_settings", return_value=SimpleNamespace(llm=settings)), \
             patch("httpx.AsyncClient", return_value=client), \
             patch("server.llm.service.asyncio.sleep") as sleep_mock, \
             patch("server.llm.service.append_llm_log") as log_mock:
            result = await call_llm(LlmChatRequest(
                provider="custom",
                messages=[ChatMessage(role="user", content="ping")],
            ))

        self.assertEqual(result["choices"][0]["message"]["content"], "OK")
        self.assertEqual(client.post_count, 4)
        self.assertEqual([call.args[0] for call in sleep_mock.await_args_list], [5, 5, 5])
        self.assertEqual(log_mock.call_args.args[0]["retryCount"], 3)

    async def test_does_not_retry_non_transient_http_errors(self):
        failed = FakeResponse({}, status_code=400, text='{"error":{"message":"bad request"}}')
        client = FakeAsyncClient(failed)
        profile = LlmProviderProfile(
            name="测试线路",
            protocol="openai-chat-completions",
            baseUrl="https://example.com/v1",
            model="test-model",
            apiKey="test-key",
        )
        settings = LlmSettings(provider="custom", **profile.model_dump(), profiles={"custom": profile})

        with patch("server.llm.service.get_settings", return_value=SimpleNamespace(llm=settings)), \
             patch("httpx.AsyncClient", return_value=client), \
             patch("server.llm.service.asyncio.sleep") as sleep_mock, \
             patch("server.llm.service.append_llm_log"):
            with self.assertRaises(HTTPException) as context:
                await call_llm(LlmChatRequest(
                    provider="custom",
                    messages=[ChatMessage(role="user", content="ping")],
                ))

        self.assertEqual(context.exception.status_code, 400)
        self.assertEqual(client.post_count, 1)
        sleep_mock.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
