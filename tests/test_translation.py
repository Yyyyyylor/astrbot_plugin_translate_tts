from __future__ import annotations

import asyncio
import importlib
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from translate_tts.config import ConfigurationError, TranslationSettings
from translate_tts.diagnostics import DiagnosticRecorder
from translate_tts.file_cleanup import AudioFileRegistry
from translate_tts.scope import TranslationScope
from translate_tts.translation import TranslationService


class FakeContext:
    def __init__(self, response=None):
        self.response = response or SimpleNamespace(
            role="assistant", completion_text="こんにちは"
        )
        self.current_provider_id = "session-provider"
        self.resolve_calls = []
        self.generate_calls = []
        self.generate_hook = None

    async def get_current_chat_provider_id(self, umo: str) -> str:
        self.resolve_calls.append(umo)
        return self.current_provider_id

    async def llm_generate(self, **kwargs):
        self.generate_calls.append(kwargs)
        if self.generate_hook:
            return await self.generate_hook()
        if isinstance(self.response, BaseException):
            raise self.response
        return self.response


class NullLogger:
    def info(self, *args):
        pass

    def warning(self, *args):
        pass

    def error(self, *args):
        pass


def make_scope(**overrides) -> TranslationScope:
    overrides.setdefault("emotion_enabled", False)
    settings = TranslationSettings.from_mapping(overrides)
    return TranslationScope("normal", "qq_official:FriendMessage:42", settings)


class SettingsTests(unittest.TestCase):
    def test_japanese_is_default(self):
        settings = TranslationSettings.from_mapping({})
        self.assertEqual(settings.target_language_name(), "Japanese")

    def test_translation_timeout_defaults_to_remote_safe_value(self):
        settings = TranslationSettings.from_mapping({})
        self.assertEqual(settings.translation_timeout_seconds, 60)

    def test_translation_timeout_is_bounded(self):
        with self.assertRaisesRegex(
            ConfigurationError,
            "translation_timeout_seconds must be between 1 and 300",
        ):
            TranslationSettings.from_mapping({"translation_timeout_seconds": 999})

    def test_custom_language_is_supported(self):
        settings = TranslationSettings.from_mapping(
            {"target_language": "custom", "custom_target_language": "Esperanto"}
        )
        self.assertEqual(settings.target_language_name(), "Esperanto")

    def test_empty_custom_language_is_rejected(self):
        with self.assertRaises(ConfigurationError):
            TranslationSettings.from_mapping({"target_language": "custom"})

    def test_unknown_language_is_rejected_during_mapping(self):
        with self.assertRaises(ConfigurationError):
            TranslationSettings.from_mapping({"target_language": "klingon"})


class TranslationTests(unittest.IsolatedAsyncioTestCase):
    async def test_empty_provider_resolves_current_session_and_exact_llm_shape(self):
        context = FakeContext()
        result = await TranslationService(context).translate_for_tts(
            "你好", make_scope()
        )
        self.assertEqual(result.text, "こんにちは")
        self.assertTrue(result.success)
        self.assertEqual(context.resolve_calls, ["qq_official:FriendMessage:42"])
        self.assertEqual(
            context.generate_calls[0],
            {
                "chat_provider_id": "session-provider",
                "prompt": "你好",
                "image_urls": None,
                "audio_urls": None,
                "tools": None,
                "system_prompt": context.generate_calls[0]["system_prompt"],
                "contexts": None,
            },
        )
        self.assertIn("Japanese", context.generate_calls[0]["system_prompt"])

    async def test_explicit_provider_does_not_silently_resolve_another(self):
        context = FakeContext(RuntimeError("provider not found"))
        result = await TranslationService(context).translate_for_tts(
            "原文", make_scope(translation_provider_id="removed-provider")
        )
        self.assertEqual(result.text, "原文")
        self.assertFalse(result.success)
        self.assertEqual(context.resolve_calls, [])
        self.assertEqual(
            context.generate_calls[0]["chat_provider_id"], "removed-provider"
        )

    async def test_empty_tool_and_excessive_outputs_fall_back(self):
        invalid_responses = (
            SimpleNamespace(role="assistant", completion_text="  "),
            SimpleNamespace(
                role="tool",
                completion_text="ignored",
                tools_call_name=["some_tool"],
            ),
            SimpleNamespace(role="assistant", completion_text="123456"),
        )
        for response in invalid_responses:
            with self.subTest(response=response):
                context = FakeContext(response)
                result = await TranslationService(context).translate_for_tts(
                    "source", make_scope(max_output_chars=5)
                )
                self.assertEqual(result.text, "source")
                self.assertFalse(result.success)

    async def test_refusal_metadata_falls_back(self):
        message = SimpleNamespace(refusal="cannot translate")
        raw = SimpleNamespace(choices=[SimpleNamespace(message=message)])
        context = FakeContext(
            SimpleNamespace(
                role="assistant", completion_text="cannot translate", raw_completion=raw
            )
        )
        result = await TranslationService(context).translate_for_tts(
            "原文", make_scope()
        )
        self.assertEqual(result.text, "原文")

    async def test_whole_response_plain_text_refusals_fall_back(self):
        refusals = (
            "I'm sorry, but I can't assist with that request.",
            "抱歉，我无法帮助完成这项请求。",
            "申し訳ありませんが、そのリクエストには対応できません。",
        )
        for refusal in refusals:
            with self.subTest(refusal=refusal):
                context = FakeContext(
                    SimpleNamespace(role="assistant", completion_text=refusal)
                )
                result = await TranslationService(context).translate_for_tts(
                    "原文", make_scope()
                )
                self.assertEqual(result.text, "原文")

    async def test_normal_text_containing_refusal_words_is_not_rejected(self):
        translations = (
            "I can't believe how beautiful the night sky is.",
            "抱歉让你久等了，我们现在就出发。",
            "申し訳ありませんが、明日は休みます。",
        )
        for translation in translations:
            with self.subTest(translation=translation):
                context = FakeContext(
                    SimpleNamespace(role="assistant", completion_text=translation)
                )
                result = await TranslationService(context).translate_for_tts(
                    "source", make_scope()
                )
                self.assertEqual(result.text, translation)

    async def test_oversized_input_is_not_truncated_or_sent(self):
        context = FakeContext()
        result = await TranslationService(context).translate_for_tts(
            "abcdef", make_scope(max_input_chars=5)
        )
        self.assertEqual(result.text, "abcdef")
        self.assertEqual(context.generate_calls, [])

    async def test_queue_timeout_is_separate_from_llm_timeout(self):
        context = FakeContext()
        entered = asyncio.Event()
        release = asyncio.Event()

        async def blocked_response():
            entered.set()
            await release.wait()
            return SimpleNamespace(role="assistant", completion_text="translated")

        context.generate_hook = blocked_response
        diagnostics = DiagnosticRecorder(NullLogger(), level="normal")
        service = TranslationService(
            context, max_concurrency=1, diagnostics=diagnostics
        )
        long_scope = make_scope(translation_timeout_seconds=2)
        waiting_scope = make_scope(
            translation_timeout_seconds=2,
            translation_queue_timeout_seconds=1,
        )
        first = asyncio.create_task(service.translate_for_tts("first", long_scope))
        await entered.wait()
        result = await service.translate_for_tts("second", waiting_scope)
        self.assertEqual(result.text, "second")
        self.assertEqual(len(context.generate_calls), 1)
        self.assertEqual(
            diagnostics.snapshot()["recent_events"][-1]["reason"],
            "queue_timeout",
        )
        release.set()
        self.assertEqual((await first).text, "translated")

    async def test_nested_provider_timeout_is_not_reported_as_plugin_deadline(self):
        context = FakeContext(TimeoutError("provider internal timeout"))
        diagnostics = DiagnosticRecorder(NullLogger(), level="normal")
        result = await TranslationService(
            context, diagnostics=diagnostics
        ).translate_for_tts("source", make_scope())
        self.assertEqual(result.text, "source")
        fallback = diagnostics.snapshot()["recent_events"][-1]
        self.assertEqual(fallback["reason"], "provider_timeout")
        self.assertEqual(fallback["phase"], "llm_request")
        self.assertNotIn("provider internal timeout", str(fallback))

    async def test_plugin_deadline_is_distinct_from_provider_timeout(self):
        context = FakeContext()

        async def too_slow():
            await asyncio.sleep(2)

        context.generate_hook = too_slow
        diagnostics = DiagnosticRecorder(NullLogger(), level="normal")
        result = await TranslationService(
            context, diagnostics=diagnostics
        ).translate_for_tts(
            "source",
            make_scope(translation_timeout_seconds=1),
        )
        self.assertEqual(result.text, "source")
        fallback = diagnostics.snapshot()["recent_events"][-1]
        self.assertEqual(fallback["reason"], "plugin_deadline")
        self.assertEqual(fallback["phase"], "llm_request")

    async def test_provider_diagnostics_expose_timeout_and_proxy_mode_not_values(self):
        class ProviderInfoContext(FakeContext):
            def get_provider_by_id(self, provider_id):
                self.inspected_provider_id = provider_id
                return SimpleNamespace(
                    provider_config={
                        "timeout": 17,
                        "proxy": "http://user:secret@proxy.invalid:7890",
                        "api_key": "do-not-log",
                    }
                )

        context = ProviderInfoContext()
        diagnostics = DiagnosticRecorder(NullLogger(), level="normal")
        result = await TranslationService(
            context, diagnostics=diagnostics
        ).translate_for_tts(
            "source",
            make_scope(translation_provider_id="private-provider-id"),
        )
        self.assertTrue(result.success)
        provider_event = next(
            item
            for item in diagnostics.snapshot()["recent_events"]
            if item["event"] == "translation_provider_resolved"
        )
        self.assertEqual(provider_event["provider_timeout_seconds"], 17)
        self.assertEqual(provider_event["proxy_mode"], "provider_config")
        self.assertNotIn("private-provider-id", str(provider_event))
        self.assertNotIn("proxy.invalid", str(provider_event))
        self.assertNotIn("do-not-log", str(provider_event))

    async def test_concurrency_never_exceeds_limit(self):
        context = FakeContext()
        active = 0
        peak = 0

        async def measured_response():
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.02)
            active -= 1
            return SimpleNamespace(role="assistant", completion_text="ok")

        context.generate_hook = measured_response
        service = TranslationService(context, max_concurrency=2)
        results = await asyncio.gather(
            *(service.translate_for_tts(str(index), make_scope()) for index in range(6))
        )
        self.assertEqual([result.text for result in results], ["ok"] * 6)
        self.assertEqual(peak, 2)

    async def test_cancelled_error_propagates(self):
        context = FakeContext()

        async def cancelled_response():
            raise asyncio.CancelledError

        context.generate_hook = cancelled_response
        with self.assertRaises(asyncio.CancelledError):
            await TranslationService(context).translate_for_tts("原文", make_scope())

    async def test_structured_translation_uses_one_call_and_validates_emotion(self):
        payload = '{"text":"やっと会えたね！","emotion":"happy"}'
        for completion in (
            payload,
            f"```json\n{payload}\n```",
            f"```\r\n{payload}\r\n```",
        ):
            context = FakeContext(
                SimpleNamespace(role="assistant", completion_text=completion)
            )
            with self.subTest(completion=completion):
                result = await TranslationService(context).translate_for_tts(
                    "终于见到你了！", make_scope(emotion_enabled=True)
                )
                self.assertEqual(result.text, "やっと会えたね！")
                self.assertEqual(result.emotion, "happy")
                self.assertTrue(result.success)
                self.assertEqual(len(context.generate_calls), 1)

    async def test_unknown_emotion_fails_closed_to_original(self):
        context = FakeContext(
            SimpleNamespace(
                role="assistant",
                completion_text='{"text":"こんにちは","emotion":"melancholy"}',
            )
        )
        result = await TranslationService(context).translate_for_tts(
            "你好", make_scope(emotion_enabled=True)
        )
        self.assertEqual(
            (result.text, result.emotion, result.success),
            ("你好", "neutral", False),
        )

    async def test_invalid_fish_json_retries_plain_translation_with_same_provider(self):
        context = FakeContext()
        responses = iter((' {"text":', "こんにちは"))

        async def respond():
            return SimpleNamespace(role="assistant", completion_text=next(responses))

        context.generate_hook = respond
        diagnostics = DiagnosticRecorder(NullLogger())
        service = TranslationService(context, diagnostics=diagnostics)
        scope = make_scope(emotion_enabled=True)
        scope.selected_provider_type = "fishaudio_tts_api"
        scope.selected_fish_model = "s2.1-pro-free"

        result = await service.translate_for_tts("你好", scope)

        self.assertEqual(
            (result.text, result.emotion, result.success),
            ("こんにちは", "neutral", True),
        )
        self.assertEqual((result.fish_cues, result.fish_segments), ((), ()))
        self.assertEqual(len(context.resolve_calls), 1)
        structured, plain = context.generate_calls
        self.assertIn("fish_segments", structured["system_prompt"])
        self.assertIn("only one non-empty", plain["system_prompt"])
        self.assertNotIn("fish_segments", plain["system_prompt"])
        self.assertEqual({**structured, "system_prompt": plain["system_prompt"]}, plain)
        self.assertTrue(
            any(
                event["event"] == "translation_plain_retry"
                and event["reason"] == "invalid_json"
                for event in diagnostics.snapshot()["recent_events"]
            )
        )

    async def test_plain_retry_rejects_malformed_json_and_stops(self):
        context = FakeContext(
            SimpleNamespace(role="assistant", completion_text='{"text":')
        )
        result = await TranslationService(context).translate_for_tts(
            "原文", make_scope(emotion_enabled=True)
        )
        self.assertEqual((result.text, result.success), ("原文", False))
        self.assertEqual(len(context.generate_calls), 2)

    async def test_bad_structured_output_never_reads_json_aloud(self):
        fenced = '```json\n{"text":"こんにちは","emotion":"neutral"}\n```'
        for completion, emotion_enabled in (
            ("```json\n{}\n```", True),
            (f"Translation:\n{fenced}", True),
            (f"{fenced}\n{fenced}", True),
            (fenced, False),
        ):
            with self.subTest(completion=completion, emotion_enabled=emotion_enabled):
                context = FakeContext(
                    SimpleNamespace(role="assistant", completion_text=completion)
                )
                result = await TranslationService(context).translate_for_tts(
                    "原文", make_scope(emotion_enabled=emotion_enabled)
                )
                self.assertEqual(result.text, "原文")
                self.assertFalse(result.success)

    async def test_fish_s2_accepts_fine_grained_voice_direction(self):
        context = FakeContext(
            SimpleNamespace(
                role="assistant",
                completion_text=(
                    '{"text":"あんたバカァ？","emotion":"angry",'
                    '"fish_cues":["very angry, high voice,"],'
                    '"fish_segments":[]}'
                ),
            )
        )
        scope = make_scope(emotion_enabled=True)
        scope.selected_provider_type = "fishaudio_tts_api"
        scope.selected_fish_model = "s2.1-pro-free"
        result = await TranslationService(context).translate_for_tts(
            "你是笨蛋吗？", scope
        )
        self.assertEqual(result.fish_cues, ("very angry, high voice",))
        prompt = context.generate_calls[0]["system_prompt"]
        self.assertIn('"very angry, high voice"', prompt)
        self.assertIn("character attitude", prompt)
        self.assertIn("zero to three", prompt)

    async def test_fish_s1_prompt_keeps_fixed_documented_vocabulary(self):
        context = FakeContext(
            SimpleNamespace(
                role="assistant",
                completion_text=(
                    '{"text":"静かに聞いて。","emotion":"calm",'
                    '"fish_cues":["whispering"],"fish_segments":[]}'
                ),
            )
        )
        scope = make_scope(emotion_enabled=True)
        scope.selected_provider_type = "fishaudio_tts_api"
        scope.selected_fish_model = "s1"
        await TranslationService(context).translate_for_tts("静静听。", scope)
        prompt = context.generate_calls[0]["system_prompt"]
        self.assertIn("background laughter", prompt)
        self.assertIn("Every cue must come only from", prompt)


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        astrbot = types.ModuleType("astrbot")
        api = types.ModuleType("astrbot.api")
        event = types.ModuleType("astrbot.api.event")
        star = types.ModuleType("astrbot.api.star")

        class AstrBotConfig(dict):
            pass

        class Star:
            def __init__(self, context):
                self.context = context

        api.AstrBotConfig = AstrBotConfig
        self.config_errors = []
        api.logger = SimpleNamespace(
            error=lambda *args: self.config_errors.append(args)
        )
        event.filter = SimpleNamespace(
            on_plugin_loaded=lambda: lambda function: function,
            on_plugin_unloaded=lambda: lambda function: function,
        )
        star.Context = object
        star.Star = Star
        self.enterContext(
            patch.dict(
                sys.modules,
                {
                    "astrbot": astrbot,
                    "astrbot.api": api,
                    "astrbot.api.event": event,
                    "astrbot.api.star": star,
                },
            )
        )
        self.api = api
        self.plugin_class = importlib.import_module(
            "translate_tts.main"
        ).TranslateTTSPlugin

    def preview_clients(self):
        self.api.web = SimpleNamespace(
            request=SimpleNamespace(username="admin", json=AsyncMock(return_value={})),
            json_response=lambda data: data,
            error_response=lambda message, status_code: (status_code, message),
        )
        return SimpleNamespace(get_sender_id=lambda: "admin", plain_result=str)

    async def test_preview_is_blocked_when_disabled_invalid_or_closed(self):
        chat = self.preview_clients()
        for config in ({"enabled": False}, {"target_language": "custom"}, {}):
            with self.subTest(config=config):
                plugin = self.plugin_class(
                    FakeContext(), self.api.AstrBotConfig(**config)
                )
                self.addAsyncCleanup(plugin.terminate)
                if not config:
                    await plugin.terminate()
                plugin._preview_provider = Mock(
                    side_effect=AssertionError("unexpected lookup")
                )
                self.api.web.request.json.return_value = {}
                self.assertEqual((await plugin._web_preview_plan())[0], 503)
                self.assertIn("disabled", await anext(plugin.tts_preview(chat)))
                self.assertFalse(plugin._confirmations)
                token = plugin._issue_confirmation(
                    "admin", {"operation": "preview", "text": "test"}
                )
                self.api.web.request.json.return_value = {"confirmation": token}
                self.assertEqual((await plugin._web_preview_generate())[0], 503)
                self.assertIn(
                    "disabled",
                    await anext(plugin.tts_preview_confirm(chat, token)),
                )
                with self.assertRaisesRegex(RuntimeError, "disabled"):
                    await plugin._generate_preview({"text": "test"})
                plugin._preview_provider.assert_not_called()

    async def test_preview_defaults_and_explicit_overrides(self):
        chat = self.preview_clients()
        context = FakeContext()
        context.get_all_tts_providers = list
        plugin = self.plugin_class(
            context,
            self.api.AstrBotConfig(
                preview_text="configured",
                preview_emotion="happy",
                preview_translate=False,
                preview_tts_provider_id="custom-tts",
            ),
        )
        self.addAsyncCleanup(plugin.terminate)
        defaults = {"text": "configured", "emotion": "happy", "translate": False}
        self.assertEqual((await plugin._web_status())["preview_defaults"], defaults)
        for text in ("", "typed"):
            message = await anext(plugin.tts_preview(chat, text))
            plan = plugin._consume_confirmation(message.split()[-1], "admin", "preview")
            self.assertEqual(plan["text"], text or "configured")
            self.assertFalse(plan["translate"])
            self.assertEqual(plan["emotion"], "happy")
            self.assertEqual(plan["provider_id"], "custom-tts")
        explicit = plugin._validate_preview_payload(
            {"text": "", "emotion": "sad", "translate": True}
        )
        self.assertIn("safe text-to-speech preview", explicit["text"])
        self.assertEqual(explicit["emotion"], "sad")
        self.assertTrue(explicit["translate"])

    async def test_provider_response_details_do_not_reach_preview_clients(self):
        chat = self.preview_clients()
        plugin = self.plugin_class(FakeContext(), self.api.AstrBotConfig())
        self.addAsyncCleanup(plugin.terminate)
        for error in (Exception, RuntimeError, ValueError, PermissionError):
            with self.subTest(error=error):
                plugin._generate_preview = AsyncMock(side_effect=error("PRIVATE BODY"))
                plan = plugin._validate_preview_payload({"text": "sample"})
                token = plugin._issue_confirmation("admin", plan)
                messages = [m async for m in plugin.tts_preview_confirm(chat, token)]
                self.assertIn("failed", messages[0])
                self.assertNotIn("PRIVATE BODY", messages[0])
                self.api.web.request.json.return_value = {
                    "confirmation": plugin._issue_confirmation("admin", plan)
                }
                self.assertEqual(
                    await plugin._web_preview_generate(), (502, "TTS preview failed")
                )
                self.assertIsNone(plugin._preview_task)
                self.assertFalse(plugin._operation_lock.locked())
                self.assertNotIn("PRIVATE BODY", str(plugin.diagnostics.snapshot()))

    async def test_plugin_imports_and_terminates_with_astrbot_api_contract(self):
        plugin = self.plugin_class(FakeContext(), self.api.AstrBotConfig())
        self.assertTrue(plugin.translation_service._active)
        confirmation = plugin._issue_confirmation("admin", {"operation": "preview"})
        with self.assertRaises(PermissionError):
            plugin._consume_confirmation(confirmation, "another", "preview")
        with self.assertRaises(PermissionError):
            plugin._consume_confirmation(confirmation, "admin", "cleanup")
        self.assertEqual(
            plugin._consume_confirmation(confirmation, "admin", "preview")["operation"],
            "preview",
        )
        with self.assertRaises(PermissionError):
            plugin._consume_confirmation(confirmation, "admin", "preview")
        await plugin.terminate()
        self.assertFalse(plugin.translation_service._active)

        invalid_plugin = self.plugin_class(
            FakeContext(), self.api.AstrBotConfig(target_language="custom")
        )
        self.assertFalse(invalid_plugin.settings.enabled)
        self.assertFalse(invalid_plugin.translation_service._active)
        configuration_errors = [
            args for args in self.config_errors if "configuration is invalid" in args[0]
        ]
        self.assertEqual(len(configuration_errors), 1)

    async def test_busy_confirmations_can_retry_after_cross_entry_preview_cancel(self):
        plugin = self.plugin_class(FakeContext(), self.api.AstrBotConfig())
        self.addAsyncCleanup(plugin.terminate)
        request = SimpleNamespace(username="dashboard", json=AsyncMock())
        self.api.web = SimpleNamespace(
            request=request,
            json_response=lambda data: data,
            error_response=lambda message, status_code: (status_code, message),
        )
        chat = SimpleNamespace(get_sender_id=lambda: "chat", plain_result=str)
        started = asyncio.Event()

        async def generate(preview):
            if preview["text"] == "first":
                started.set()
                await asyncio.Future()
            return "ready.wav", Path("ready.wav")

        plugin._generate_preview = AsyncMock(side_effect=generate)
        plugin.audio_registry = Mock()
        plugin.audio_registry.resolve_registered.return_value = Path("ready.wav")

        def confirmation(user, text):
            return plugin._issue_confirmation(
                user, {"operation": "preview", "text": text}
            )

        first = confirmation("dashboard", "first")
        web_token = confirmation("dashboard", "second")
        chat_token = confirmation("chat", "third")
        request.json.return_value = {"confirmation": first}
        running = asyncio.create_task(plugin._web_preview_generate())
        await asyncio.wait_for(started.wait(), timeout=1)

        request.json.return_value = {"confirmation": web_token}
        self.assertEqual(
            await plugin._web_preview_generate(), (409, "operation already running")
        )
        busy = [
            message async for message in plugin.tts_preview_confirm(chat, chat_token)
        ]
        self.assertEqual(busy, ["Another Translate TTS operation is running."])
        cancelled = [message async for message in plugin.tts_preview_cancel(chat)]
        self.assertEqual(cancelled, ["TTS preview cancellation requested."])
        self.assertEqual(await running, (409, "preview cancelled"))
        self.assertFalse(plugin._operation_lock.locked())
        self.assertIsNone(plugin._preview_task)

        self.assertIn("download", await plugin._web_preview_generate())
        self.assertEqual((await plugin._web_preview_generate())[0], 403)
        success = [
            message async for message in plugin.tts_preview_confirm(chat, chat_token)
        ]
        self.assertEqual(success, ["TTS preview generated: ready.wav"])
        self.assertEqual(plugin._generate_preview.await_count, 3)

        # A previous registration for the same path cannot authorize this preview.
        request.json.return_value = {
            "confirmation": confirmation("dashboard", "cached")
        }
        plugin._generate_preview = AsyncMock(return_value=("ready.wav", None))
        self.assertEqual((await plugin._web_preview_generate())[0], 502)
        plugin.audio_registry.resolve_registered.assert_called_once_with(
            Path("ready.wav")
        )

    async def test_preview_binds_provider_and_download_to_original_file(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "preview.wav"
        context = FakeContext()
        plugin = self.plugin_class(context, self.api.AstrBotConfig())
        self.addAsyncCleanup(plugin.terminate)
        registry = AudioFileRegistry(root / "manifest.json", [root])
        plugin.audio_registry = plugin.translation_service.audio_registry = registry
        request = SimpleNamespace(username="admin", json=AsyncMock(), query={})
        self.api.web = SimpleNamespace(
            request=request,
            json_response=lambda data: data,
            error_response=lambda message, status_code: (status_code, message),
            stream_response=lambda chunks, **kwargs: b"".join(chunks),
        )

        async def get_audio(text):
            path.write_bytes(text.encode())
            return str(path)

        provider = SimpleNamespace(
            get_audio=get_audio, meta=lambda: SimpleNamespace(id="tts", type="plain")
        )
        providers = [provider]
        context.get_provider_by_id = lambda key: provider if key == "tts" else None
        context.get_all_tts_providers = lambda: providers
        for replace_audio in (False, True):
            request.json.return_value = {"text": "original", "translate": False}
            plan = await plugin._web_preview_plan()
            providers.insert(0, object())
            request.json.return_value = {"confirmation": plan["confirmation"]}
            result = await plugin._web_preview_generate()
            providers.pop(0)
            request.query = {"token": result["download"]}
            if replace_audio:
                path.write_bytes(b"different audio")
                await registry.register(path)
                self.assertEqual((await plugin._web_preview_download())[0], 404)
            else:
                self.assertEqual(await plugin._web_preview_download(), b"original")
            self.assertEqual((await plugin._web_preview_download())[0], 403)

        request.json.return_value = await plugin._web_cleanup_plan()
        async with plugin._operation_lock:
            self.assertEqual((await plugin._web_cleanup_run())[0], 409)
        self.assertEqual(
            (await plugin._web_cleanup_run())["result"]["deleted_files"], 0
        )
        self.assertEqual((await plugin._web_cleanup_run())[0], 403)

    async def test_untranslated_preview_never_retries_an_unchanged_original(self):
        context = FakeContext()
        plugin = self.plugin_class(context, self.api.AstrBotConfig())
        self.addAsyncCleanup(plugin.terminate)
        synthesize = AsyncMock()

        async def get_audio(text):
            return await synthesize(text)

        provider = SimpleNamespace(
            get_audio=get_audio, meta=lambda: SimpleNamespace(id="tts", type="plain")
        )
        context.get_provider_by_id = lambda _: provider
        context.get_all_tts_providers = lambda: [provider]
        preview = {"provider_id": "tts", "translate": False, "text": "original"}
        for outcome in (None, RuntimeError("failure")):
            with self.subTest(outcome=outcome):
                synthesize.reset_mock()
                synthesize.side_effect = [outcome]
                if isinstance(outcome, Exception):
                    with self.assertRaises(RuntimeError):
                        await plugin._generate_preview(preview)
                else:
                    self.assertEqual(
                        await plugin._generate_preview(preview), (None, None)
                    )
                synthesize.assert_awaited_once_with("original")
        events = plugin.diagnostics.snapshot()["recent_events"]
        self.assertFalse(
            any(event["event"] == "tts_retry_original" for event in events)
        )
        self.assertEqual(context.generate_calls, [])


if __name__ == "__main__":
    unittest.main()
