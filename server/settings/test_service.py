from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server.settings.service import (
    create_llm_provider,
    delete_llm_provider,
    get_settings,
    preview_llm_settings,
    public_llm_provider_catalogs,
    public_settings,
    save_agent_settings,
    save_llm_settings,
)


class LlmSettingsServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.settings_file = Path(self.temp_dir.name) / "settings.json"
        self.settings_patch = patch("server.settings.service.APP_SETTINGS_FILE", self.settings_file)
        self.settings_patch.start()

    def tearDown(self):
        self.settings_patch.stop()
        self.temp_dir.cleanup()

    def write_settings(self, llm: dict) -> None:
        self.settings_file.write_text(
            json.dumps({"general": {}, "llm": llm, "image": {}}, ensure_ascii=False),
            encoding="utf-8",
        )

    def test_legacy_deepseek_config_migrates_into_provider_profile(self):
        self.write_settings({
            "provider": "deepseek",
            "model": "deepseek-v4-flash",
            "baseUrl": "https://api.deepseek.com",
            "apiKey": "deepseek-secret",
            "temperature": 0.4,
            "jsonMode": False,
        })

        llm = get_settings().llm

        self.assertEqual(llm.provider, "deepseek")
        self.assertEqual(llm.model, "deepseek-v4-flash")
        self.assertEqual(llm.profiles["deepseek"].apiKey, "deepseek-secret")
        self.assertEqual(llm.profiles["deepseek"].temperature, 0.4)
        self.assertFalse(llm.profiles["deepseek"].jsonMode)

    def test_switching_provider_keeps_each_provider_key_and_config(self):
        self.write_settings({
            "provider": "deepseek",
            "model": "deepseek-chat",
            "baseUrl": "https://api.deepseek.com",
            "apiKey": "deepseek-secret",
        })

        save_llm_settings({
            "provider": "openai-compatible",
            "model": "third-party-model",
            "baseUrl": "https://third-party.example/v1",
            "apiKey": "third-party-secret",
            "temperature": 0.7,
            "reasoningEffort": "high",
            "jsonMode": True,
        })
        custom = get_settings().llm

        self.assertEqual(custom.provider, "openai-compatible")
        self.assertEqual(custom.apiKey, "third-party-secret")
        self.assertEqual(custom.profiles["deepseek"].apiKey, "deepseek-secret")
        self.assertEqual(custom.profiles["openai-compatible"].model, "third-party-model")
        self.assertEqual(custom.profiles["openai-compatible"].reasoningEffort, "default")

        save_llm_settings({"provider": "deepseek"})
        restored = get_settings().llm

        self.assertEqual(restored.provider, "deepseek")
        self.assertEqual(restored.apiKey, "deepseek-secret")
        self.assertEqual(restored.model, "deepseek-chat")
        self.assertEqual(restored.profiles["openai-compatible"].apiKey, "third-party-secret")

    def test_preview_uses_selected_provider_key_without_changing_active_provider(self):
        self.write_settings({
            "provider": "deepseek",
            "profiles": {
                "deepseek": {
                    "model": "deepseek-chat",
                    "baseUrl": "https://api.deepseek.com",
                    "apiKey": "deepseek-secret",
                },
                "openai-compatible": {
                    "model": "third-party-model",
                    "baseUrl": "https://third-party.example/v1",
                    "apiKey": "third-party-secret",
                },
            },
        })

        provider_id, profile = preview_llm_settings({"provider": "openai-compatible"})

        self.assertEqual(provider_id, "openai-compatible")
        self.assertEqual(profile.apiKey, "third-party-secret")
        self.assertEqual(profile.model, "third-party-model")
        self.assertEqual(get_settings().llm.provider, "deepseek")

    def test_public_provider_catalog_never_exposes_keys(self):
        self.write_settings({
            "provider": "deepseek",
            "apiKey": "deepseek-secret",
        })

        catalogs = public_llm_provider_catalogs()
        deepseek = next(item for item in catalogs if item["id"] == "deepseek")

        self.assertTrue(deepseek["hasApiKey"])
        self.assertEqual(deepseek["reasoningControl"]["type"], "model")
        self.assertNotIn("apiKey", deepseek)
        self.assertNotIn("apiKey", deepseek["config"])

    def test_can_create_and_manage_multiple_custom_providers(self):
        first_settings = create_llm_provider({"name": "线路一", "protocol": "openai-chat-completions"})
        first_id = first_settings.llm.provider
        save_llm_settings({
            "provider": first_id,
            "name": "线路一",
            "protocol": "openai-chat-completions",
            "baseUrl": "https://one.example/v1",
            "model": "model-one",
            "apiKey": "key-one",
        })

        second_settings = create_llm_provider({"name": "线路二", "protocol": "openai-responses"})
        second_id = second_settings.llm.provider
        save_llm_settings({
            "provider": second_id,
            "name": "线路二",
            "protocol": "openai-responses",
            "baseUrl": "https://two.example/coding",
            "model": "model-two",
            "apiKey": "key-two",
            "reasoningEffort": "xhigh",
        })

        profiles = get_settings().llm.profiles
        self.assertNotEqual(first_id, second_id)
        self.assertEqual(profiles[first_id].apiKey, "key-one")
        self.assertEqual(profiles[second_id].apiKey, "key-two")
        self.assertEqual(profiles[second_id].protocol, "openai-responses")
        self.assertEqual(profiles[second_id].reasoningEffort, "xhigh")

        delete_llm_provider(first_id)
        remaining = get_settings().llm.profiles
        self.assertNotIn(first_id, remaining)
        self.assertIn(second_id, remaining)
        self.assertIn("deepseek", remaining)

    def test_builtin_provider_cannot_be_deleted(self):
        with self.assertRaisesRegex(ValueError, "内置供应商不能删除"):
            delete_llm_provider("deepseek")

    def test_agent_provider_is_persisted_and_key_is_available_for_local_settings_ui(self):
        result = save_agent_settings({
            "enabled": True,
            "name": "制作 Agent 线路",
            "baseUrl": "https://agent.example/v1/",
            "model": "agent-model",
            "apiKey": "agent-secret",
            "reasoningEffort": "high",
        })

        stored = get_settings().agent
        self.assertEqual(stored.apiKey, "agent-secret")
        self.assertEqual(stored.baseUrl, "https://agent.example/v1")
        self.assertTrue(result.agent.hasApiKey)
        self.assertEqual(result.agent.apiKey, "agent-secret")
        self.assertIn("agent-secret", public_settings().model_dump_json())

    def test_disabling_agent_provider_keeps_saved_credentials_for_reenable(self):
        save_agent_settings({
            "enabled": True,
            "baseUrl": "https://agent.example/v1",
            "model": "agent-model",
            "apiKey": "agent-secret",
        })

        save_agent_settings({"enabled": False})

        stored = get_settings().agent
        self.assertFalse(stored.enabled)
        self.assertEqual(stored.apiKey, "agent-secret")


if __name__ == "__main__":
    unittest.main()
