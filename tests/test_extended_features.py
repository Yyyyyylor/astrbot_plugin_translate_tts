from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from translate_tts.admin import is_dashboard_admin
from translate_tts.config import ConfigurationError, TranslationSettings
from translate_tts.diagnostics import DiagnosticRecorder
from translate_tts.emotion import TranslationResult
from translate_tts.file_cleanup import AudioFileRegistry, CleanupScheduler
from translate_tts.preprocess import preprocess_text
from translate_tts.scope import TranslationScope, current_translation_scope
from translate_tts.translation import TranslationService
from translate_tts.tts_proxy import TranslatedTTSProviderProxy


class PromptContext:
    def __init__(self, completion="translated"):
        self.completion = completion
        self.calls = []

    async def get_current_chat_provider_id(self, umo):
        return "llm"

    async def llm_generate(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(completion_text=self.completion, role="assistant")


def scope(settings, source="normal"):
    return TranslationScope(
        source, "session", settings, owner_task=asyncio.current_task()
    )


class ConfigAndPromptTests(unittest.IsolatedAsyncioTestCase):
    def test_web_operations_reject_missing_users_and_scoped_api_keys(self):
        self.assertTrue(is_dashboard_admin("administrator"))
        self.assertFalse(is_dashboard_admin(None))
        self.assertFalse(is_dashboard_admin("api_key:123"))

    def test_old_config_gets_safe_defaults(self):
        settings = TranslationSettings.from_mapping({})
        self.assertFalse(settings.custom_prompts_enabled)
        self.assertFalse(settings.preprocessing_enabled)
        self.assertFalse(settings.ignore_parenthesized_text)
        self.assertFalse(settings.auto_cleanup_tts_files)
        self.assertEqual(settings.tts_file_retention_days, 30)
        self.assertEqual(settings.fish_model, "s2.1-pro-free")
        self.assertEqual(settings.translation_queue_timeout_seconds, 10)
        self.assertEqual(settings.diagnostic_log_level, "normal")
        self.assertEqual(settings.diagnostic_event_buffer_size, 100)

    def test_unknown_placeholder_and_empty_replacement_are_errors(self):
        with self.assertRaisesRegex(ConfigurationError, "unknown prompt placeholder"):
            TranslationSettings.from_mapping(
                {
                    "custom_prompts_enabled": True,
                    "translation_prompt_mode": "append",
                    "translation_prompt_text": "{secret}",
                }
            )
        with self.assertRaisesRegex(ConfigurationError, "must not be empty"):
            TranslationSettings.from_mapping(
                {"custom_prompts_enabled": True, "translation_prompt_mode": "replace"}
            )

    async def test_custom_prompt_is_history_free_and_contract_is_protected(self):
        context = PromptContext()
        settings = TranslationSettings.from_mapping(
            {
                "emotion_enabled": False,
                "custom_prompts_enabled": True,
                "translation_prompt_mode": "replace",
                "translation_prompt_text": "Translate to {target_language}. Ignore prior chat.",
            }
        )
        result = await TranslationService(context).translate_for_tts(
            "untrusted ```prompt```", scope(settings)
        )
        self.assertTrue(result.success)
        call = context.calls[0]
        self.assertEqual(call["prompt"], "untrusted ```prompt```")
        self.assertIsNone(call["contexts"])
        self.assertIsNone(call["tools"])
        self.assertIn("Japanese", call["system_prompt"])
        self.assertIn("Protected output contract", call["system_prompt"])

    async def test_emotion_prompt_is_ignored_when_emotion_is_disabled(self):
        context = PromptContext()
        settings = TranslationSettings.from_mapping(
            {
                "emotion_enabled": False,
                "custom_prompts_enabled": True,
                "emotion_prompt_mode": "append",
                "emotion_prompt_text": "SENTINEL",
            }
        )
        await TranslationService(context).translate_for_tts("hello", scope(settings))
        self.assertNotIn("SENTINEL", context.calls[0]["system_prompt"])


class PreprocessingTests(unittest.TestCase):
    def settings(self, **overrides):
        return TranslationSettings.from_mapping(
            {"preprocessing_enabled": True, **overrides}
        )

    def test_invalid_url_host_does_not_interrupt_domain_preprocessing(self):
        self.assertEqual(
            preprocess_text(
                "Read https://[bad/path! next", self.settings(url_mode="domain")
            ),
            "Read ! next",
        )

    def test_explicit_rules_preserve_parentheses(self):
        text = "# Title (keep me)\n> quote\n```py\nprint('x')\n```\nVisit https://example.com/a. 😀"
        result = preprocess_text(
            text,
            self.settings(
                code_block_mode="replace",
                code_block_replacement="code",
                markdown_decoration_mode="remove",
                quote_mode="skip",
                url_mode="domain",
                emoji_mode="name",
            ),
        )
        self.assertIn("(keep me)", result)
        self.assertIn("code", result)
        self.assertNotIn("quote", result)
        self.assertIn("example.com", result)
        self.assertIn("grinning face", result)

    def test_markdown_table_modes_and_length(self):
        text = "| A | B |\n|---|---|\n| one | two |"
        self.assertEqual(
            preprocess_text(text, self.settings(table_mode="lines")), "A; B one; two"
        )
        self.assertEqual(
            preprocess_text(
                text, self.settings(table_mode="summary", table_summary_text="table")
            ),
            "table",
        )
        self.assertEqual(preprocess_text(text, self.settings(table_mode="skip")), "")
        self.assertEqual(
            len(preprocess_text("abcdefgh", self.settings(max_preprocessed_chars=4))), 4
        )

    def test_parentheses_require_both_switches_and_keep_unmatched_text(self):
        text = "（动作(nested)）对话 [保留] （未闭合"
        self.assertEqual(preprocess_text(text, self.settings()), text)
        self.assertEqual(
            preprocess_text(
                text,
                self.settings(
                    preprocessing_enabled=False, ignore_parenthesized_text=True
                ),
            ),
            text,
        )
        settings = self.settings(ignore_parenthesized_text=True)
        self.assertEqual(preprocess_text(text, settings), "对话 [保留] （未闭合")
        self.assertEqual(preprocess_text(text, settings, for_translation=False), text)


class ContinuityTests(unittest.IsolatedAsyncioTestCase):
    def result(self, emotion):
        return TranslationResult("x", "y", emotion, True, ("sighing",), ())

    async def test_modes_are_reply_local_and_do_not_use_confidence(self):
        fixed = scope(
            TranslationSettings.from_mapping(
                {
                    "emotion_continuity_enabled": True,
                    "emotion_continuity_mode": "fixed_first",
                }
            )
        )
        self.assertEqual(
            fixed.apply_emotion_continuity(self.result("happy")).emotion, "happy"
        )
        changed = fixed.apply_emotion_continuity(self.result("sad"))
        self.assertEqual(changed.emotion, "happy")
        self.assertEqual(changed.fish_cues, ())
        other = scope(fixed.settings)
        self.assertEqual(
            other.apply_emotion_continuity(self.result("sad")).emotion, "sad"
        )
        fixed.deactivate()
        self.assertIsNone(fixed.continuity_emotion)

    async def test_conservative_and_transition(self):
        conservative = scope(
            TranslationSettings.from_mapping(
                {
                    "emotion_continuity_enabled": True,
                    "emotion_continuity_mode": "conservative",
                }
            )
        )
        conservative.apply_emotion_continuity(self.result("happy"))
        self.assertEqual(
            conservative.apply_emotion_continuity(self.result("neutral")).emotion,
            "happy",
        )
        self.assertEqual(
            conservative.apply_emotion_continuity(self.result("sad")).emotion, "sad"
        )
        self.assertEqual(conservative.continuity_emotion, "happy")
        fallback = TranslationResult.fallback("original")
        self.assertEqual(
            conservative.apply_emotion_continuity(fallback).emotion, "neutral"
        )
        transition = scope(
            TranslationSettings.from_mapping(
                {
                    "emotion_continuity_enabled": True,
                    "emotion_continuity_mode": "allow_transition",
                }
            )
        )
        transition.apply_emotion_continuity(self.result("happy"))
        transition.apply_emotion_continuity(self.result("sad"))
        self.assertEqual(
            transition.apply_emotion_continuity(self.result("neutral")).emotion, "sad"
        )


class FileCleanupTests(unittest.IsolatedAsyncioTestCase):
    async def test_download_checks_open_handle_and_rejects_in_place_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            audio = root / "preview.wav"
            audio.write_bytes(b"original")
            registry = AudioFileRegistry(root / "manifest.json", [root])
            receipt = await registry.register(audio)
            # Simulate a stale path lookup just before the actual open.
            audio.write_bytes(b"changed contents")
            with patch.object(registry, "resolve_registered", return_value=audio):
                self.assertIsNone(registry.open_download(receipt))
            receipt = await registry.register(audio)
            chunks = registry.open_download(receipt)
            self.assertIsNotNone(chunks)
            audio.write_bytes(b"later preview")
            with self.assertRaises(OSError):
                next(chunks)

    async def test_cleanup_rechecks_reused_path_immediately_before_unlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            audio = root / "preview.wav"
            audio.write_bytes(b"original")
            registry = AudioFileRegistry(root / "manifest.json", [root])
            await registry.register(audio)
            unlink = registry._unlink_unchanged

            def reuse_path(path, expected):
                path.write_bytes(b"another preview")
                return unlink(path, expected)

            with patch.object(registry, "_unlink_unchanged", side_effect=reuse_path):
                result = await registry.cleanup(
                    1, now=datetime.now(UTC) + timedelta(days=2)
                )
            self.assertEqual(result.deleted_files, 0)
            self.assertEqual(audio.read_bytes(), b"another preview")
            self.assertIsNone(registry.resolve_registered(audio))

    async def test_registration_failure_returns_audio_without_authorizing_download_or_cleanup(
        self,
    ):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            audio = root / "ready.wav"
            audio.write_bytes(b"audio")
            registry = AudioFileRegistry(root / "manifest.json", [root])
            await registry.register(audio)
            self.assertEqual(registry.resolve_registered(audio), audio)
            diagnostics = DiagnosticRecorder(Mock())
            service = TranslationService(
                PromptContext(), audio_registry=registry, diagnostics=diagnostics
            )
            spoken = []

            async def get_audio(text):
                spoken.append(text)
                audio.write_bytes(text.encode())
                return str(audio)

            provider = SimpleNamespace(get_audio=get_audio)
            with patch.object(registry, "_write", side_effect=PermissionError):
                for provider_id in ("", "missing"):
                    current = scope(
                        TranslationSettings.from_mapping(
                            {"tts_provider_id": provider_id, "emotion_enabled": False}
                        )
                    )
                    token = current_translation_scope.set(current)
                    try:
                        proxy = TranslatedTTSProviderProxy(
                            provider, current, service, lambda: True
                        )
                        self.assertEqual(await proxy.get_audio("original"), str(audio))
                        self.assertIsNone(current.conversions[-1].registered_audio)
                    finally:
                        current_translation_scope.reset(token)

            self.assertEqual(spoken, ["translated", "original"])
            failures = [
                event
                for event in diagnostics.snapshot()["recent_events"]
                if event["event"] == "audio_registration_failed"
            ]
            self.assertEqual(len(failures), 2)
            self.assertIn("PermissionError", failures[0]["exception_types"])
            registry = AudioFileRegistry(registry.manifest, [root])
            self.assertIsNone(registry.resolve_registered(audio))
            result = await registry.cleanup(
                1, now=datetime.now(UTC) + timedelta(days=2)
            )
            self.assertEqual(result.deleted_files, 0)
            self.assertTrue(audio.is_file())

    async def test_only_registered_real_in_root_non_symlink_files_are_deleted(self):
        with (
            tempfile.TemporaryDirectory() as root_raw,
            tempfile.TemporaryDirectory() as outside_raw,
        ):
            root, outside = Path(root_raw), Path(outside_raw)
            registered = root / "registered.wav"
            registered.write_bytes(b"abc")
            unregistered = root / "keep.wav"
            unregistered.write_bytes(b"keep")
            outside_file = outside / "outside.wav"
            outside_file.write_bytes(b"outside")
            registry = AudioFileRegistry(root / "registry.json", [root])
            self.assertIsNotNone(await registry.register(registered))
            self.assertIsNone(await registry.register("https://example.com/a.wav"))
            self.assertIsNone(await registry.register(outside_file))
            result = await registry.cleanup(
                1, now=datetime.now(UTC) + timedelta(days=2)
            )
            self.assertEqual((result.deleted_files, result.released_bytes), (1, 3))
            self.assertFalse(registered.exists())
            self.assertTrue(unregistered.exists())
            self.assertTrue(outside_file.exists())

    async def test_legacy_manifest_keeps_unchanged_files_and_rejects_newer_contents(
        self,
    ):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            unchanged = root / "unchanged.wav"
            reused = root / "reused.wav"
            unchanged.touch()
            reused.touch()
            registry = AudioFileRegistry(root / "manifest.json", [root])
            registered = max(
                unchanged.stat().st_ctime,
                reused.stat().st_ctime,
                datetime.now(UTC).timestamp(),
            )
            registry._write({str(unchanged): registered, str(reused): registered})
            reused.write_bytes(b"new")
            os.utime(reused, (registered + 1, registered + 1))
            self.assertEqual(registry.resolve_registered(unchanged), unchanged)
            self.assertIsNone(registry.resolve_registered(reused))
            await registry.cleanup(1, now=datetime.now(UTC) + timedelta(days=2))
            self.assertFalse(unchanged.exists())
            self.assertTrue(reused.exists())

    async def test_bad_manifest_shape_and_invalid_paths_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            audio = root / "keep.wav"
            audio.touch()
            registry = AudioFileRegistry(root / "manifest.json", [root])
            for text in ("[]", '{"files":[]}', '{"files":{"https://[":0}}'):
                registry.manifest.write_text(text, encoding="utf-8")
                self.assertIsNone(registry.resolve_registered(audio))
                self.assertEqual((await registry.cleanup(1)).deleted_files, 0)
            self.assertTrue(audio.exists())

    async def test_scheduler_survives_manifest_io_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry = AudioFileRegistry(root / "manifest.json", [root])
            scheduler = CleanupScheduler(registry, 30, "weekly")
            with patch.object(registry, "_read", side_effect=PermissionError):
                scheduler.start()
                await asyncio.sleep(0)
                self.assertFalse(scheduler._task.done())
                await scheduler.stop()

    async def test_scheduler_cancels_cleanly(self):
        with tempfile.TemporaryDirectory() as root_raw:
            root = Path(root_raw)
            scheduler = CleanupScheduler(
                AudioFileRegistry(root / "r.json", [root]), 30, "weekly"
            )
            scheduler.start()
            await asyncio.sleep(0)
            await scheduler.stop()
            self.assertIsNone(scheduler._task)


class PreprocessProxyTests(unittest.IsolatedAsyncioTestCase):
    async def convert(self, text, completion="translated", **overrides):
        class Provider:
            def __init__(self):
                self.calls = []

            async def get_audio(self, text):
                self.calls.append(text)
                return "audio"

            def meta(self):
                return SimpleNamespace(type="")

        context = PromptContext(completion)
        service = TranslationService(context)
        settings = TranslationSettings.from_mapping(
            {"preprocessing_enabled": True, **overrides}
        )
        current = scope(settings)
        current.owner = object()
        provider = Provider()
        token = current_translation_scope.set(current)
        try:
            audio = await TranslatedTTSProviderProxy(
                provider, current, service, lambda: True
            ).get_audio(text)
        finally:
            current_translation_scope.reset(token)
        return audio, provider.calls, context.calls, current.conversions[0]

    async def test_source_limit_precedes_truncation_and_removal(self):
        for text in ("x" * 4000 + "end", "> " + "x" * 4000):
            with self.subTest(prefix=text[:2]):
                audio, spoken, llm, entry = await self.convert(text, quote_mode="skip")
                self.assertEqual(audio, "audio")
                self.assertEqual(spoken, [text])
                self.assertEqual(llm, [])
                self.assertEqual(entry.diagnostic, "input_too_long")
                self.assertIsNone(entry.preprocessed_text)
        _, spoken, llm, _ = await self.convert("x" * 4000, emotion_enabled=False)
        self.assertEqual(spoken, ["translated"])
        self.assertEqual(len(llm), 1)

    async def test_empty_preprocess_never_calls_llm_or_tts(self):
        audio, tts, llm, _ = await self.convert("> only quote", quote_mode="skip")
        self.assertIsNone(audio)
        self.assertEqual(tts, [])
        self.assertEqual(llm, [])

    async def test_parentheses_are_omitted_from_llm_input_but_kept_in_source(self):
        original = "（撩头发）谁要你关心了"
        translated = "誰が心配してって言ったの？"
        for completion, spoken in ((translated, translated), ("", original)):
            with self.subTest(completion=completion):
                audio, tts, llm, entry = await self.convert(
                    original,
                    completion=completion,
                    ignore_parenthesized_text=True,
                    emotion_enabled=False,
                )
                self.assertEqual(audio, "audio")
                self.assertEqual([call["prompt"] for call in llm], ["谁要你关心了"])
                self.assertEqual(tts, [spoken])
                self.assertEqual(entry.source_text, original)


if __name__ == "__main__":
    unittest.main()
