# Translate TTS for AstrBot

[简体中文](README-zh-CN.md) | English

Translate TTS changes only text that an existing AstrBot TTS path has already decided to synthesize. It keeps the original-language reply visible and sends the translation to a real AstrBot TTS provider instance. Japanese is the default target language. Basic emotion is enabled by default, and an unambiguous Fish instance is preferred with `s2.1-pro-free`.

The plugin does **not** add speech triggers, replace the chat response, mutate shared provider voice/settings, or edit AstrBot/proactive-chat source files.

## Compatibility and verification

| Component | Supported baseline | Current evidence |
| --- | --- | --- |
| AstrBot | `>=4.27.5,<4.31` with v1.6.1; inspected 4.27.5, 4.28.1, 4.28.2, 4.29.1, 4.29.4, 4.30.3, and 4.30.5 | The 4.30.5 pinned-source probe exercises the real decoration stage, effective session settings, Context, and OpenAI-compatible adapter with mock HTTP and TTS |
| Platform | `qq_official` | The local configuration snapshot contains one enabled `qq_official` platform; live QQ delivery and playback have not been tested |
| Reply mode | Non-streaming | Unit tested; streaming results intentionally pass through |
| `astrbot_plugin_proactive_chat` | Exactly v1.2.5; reference commit `d1203524f29be248a4975bac1f7586e9557434ee` | The local on-disk source matches all pinned fingerprints; no loaded runtime instance was available to inspect |
| `astrbot_plugin_proactive_chat` | Exactly v1.2.6; inspected commit `635fc18eeb84e3c7b58661425359244552286835` | Upstream sender exercised offline with fake translation, TTS, and delivery; live delivery and playback remain unverified |
| `astrbot_plugin_private_companion` | Exactly v6.6.2; inspected commit `2313fd12e1bd9b72f6db9aca17cde4359102341e` | Offline contract tests only; loaded source, platform delivery, and playback remain unverified |
| LLM/TTS providers | Configured AstrBot instances; emotion adapters for Fish, ElevenLabs v3, MiniMax Speech 02/2.6, and allowlisted Gemini TTS models, including `gemini-3.8-flash-tts` | The 4.30.5 offline probe checks four real TTS provider classes with fake transports/SDK clients; real synthesis and listening remain untested |

See [Compatibility and diagnostics](docs/compatibility.md) for exact runtime states, source probes, and the live acceptance checklist.

Private Companion compatibility is included in v1.4.0.
Proactive Chat v1.2.6 compatibility is included in v1.4.1, retaining v1.2.5 support.
AstrBot 4.28.1/4.28.2 compatibility is included in v1.4.2; the minimum remains 4.27.5. The normal adapter reports the loaded AstrBot version in its diagnostics.

v1.5.1 supports AstrBot 4.29.4 and retains the 4.27.5 minimum and existing proactive adapters. It also fixes original-language fallback when the LLM wraps an otherwise valid emotion-enabled translation in a single JSON code fence. Live host and platform integration remain unverified.

v1.6.1 verifies AstrBot 4.30.5 within the existing version range. The normal adapter follows AstrBot's effective per-session plugin configuration on 4.30 and uses the legacy session check on older hosts. AstrBot 4.30.5 defaults Fish to `s3-pro`; Translate TTS still defaults its own Fish requests to `s2.1-pro-free` and leaves native Fish calls on the host's model.

The original local inspection is an offline snapshot from 2026-09-06. No AstrBot/Python/uvicorn backend process was observed, and Translate TTS was not installed in the live plugin directory. It therefore proves neither active wrapper status nor actual QQ/model/TTS behavior.

## Behavior

- If the upstream path does not call TTS, this plugin makes no translation call.
- When TTS is called, the original text is kept once and the translation is synthesized by the original TTS provider.
- With emotion enabled, the plugin requests translation and emotion together. If the response contains malformed JSON or Markdown outside the accepted JSON fence, it makes one plain-text translation request to the same model within the original deadline. Neither request invokes tools or adds to conversation history.
- Provider controls are request-local. Unsupported providers and models receive plain translated text without invented parameters.
- Translation failure, timeout, invalid output, or a length violation falls back to synthesizing the complete original text.
- If translated-text synthesis fails or returns no audio, the original text is attempted once. Cancellation propagates without fallback.
- Existing normal-reply TTS probability/settings remain authoritative.
- Existing proactive-chat TTS enablement, segmentation, hooks, timing, and history remain authoritative. A per-call configuration copy forces original text without mutating session data.
- Proactive Chat v1.2.6's `event` and `initial_chain` are passed through unchanged, including media components, and its boolean delivery result is returned to the caller.
- Private Companion retains its proactive TTS trigger, decoration, segmentation, safety checks, and platform delivery. Translation runs only when its existing synthesis path calls `get_audio`; its selected delivery `unified_msg_origin` is used for translation context.

The visible message remains the original-language text; the translation is not displayed. Text/audio ordering is controlled by the upstream path.

## Installation

1. Download the [v1.6.1 installation ZIP](https://github.com/Yyyyyylor/astrbot_plugin_translate_tts/releases/download/v1.6.1/astrbot_plugin_translate_tts-1.6.1.zip).
2. In AstrBot WebUI, open the plugin manager and install the downloaded ZIP, or extract its root-level files into `AstrBot/data/plugins/astrbot_plugin_translate_tts`.
3. Do not copy this checkout's local `data`, `temp`, cache, database, or configuration artifacts into production. Documentation and tests are optional for runtime use.
4. Start AstrBot, or reload the plugin in **WebUI > Plugins**.
5. Select the translation LLM and target language in the plugin configuration, save, and reload once.

The settings panel is available in English and Simplified Chinese. Use the AstrBot WebUI language selector to choose **English** or **中文**; the plugin name, descriptions, hints, and target-language labels follow that choice. Reload the plugin after installing or updating the `.astrbot-plugin/i18n` files.

No third-party Python package is required. AstrBot must already have working LLM and TTS providers. Proactive compatibility requires a supported proactive-chat or private-companion version installed separately.

## Configuration

### Advanced controls added in 1.2

The native settings panel now exposes custom translation/emotion prompt modes, every preprocessing rule, cleanup retention and schedule, preview defaults, and reply-scoped emotion continuity. Custom prompts accept only the documented placeholders (`{target_language}`, `{emotion_options}`, and `{fish_cues}`); unknown placeholders or empty replacement prompts disable the plugin with a configuration error. A non-replaceable output contract and the existing strict JSON/text, refusal, tool-call, enum, and length checks still apply.

The **Translate TTS Control** Plugin Page supplies the operations that schema fields cannot represent safely: separate prompt reset buttons, preprocessing preview (never calls LLM/TTS), current cleanup status, two-step confirmed manual cleanup, and administrator-authenticated TTS preview. Simplified Chinese is rendered from the first paint for headings, buttons, states, emotion choices, provider summaries, and diagnostics; the English resource remains available through AstrBot's WebUI language selection. Preview first shows provider type, instance ID, model, voice, target language, emotion protocol, and possible-cost status; only its second confirmation performs synthesis. The page supports cancellation and a short-lived authenticated download. Chat administrators can use `/tts_preview [text]`, then `/tts_preview_confirm <token>`, or `/tts_preview_cancel`.

The control page loads the configured preview text, emotion and translation switch on first open. Clearing the text selects the safe sample. `/tts_preview` without an argument uses the configured text when available. A disabled, misconfigured or unloading plugin rejects preview plans and confirmations.

Changing preview inputs requires a new confirmation. The confirmation fixes the shown provider instance ID, and the download is available only for the local file registered by that preview. Download tokens are single-use; start a new preview plan if the download fails. If an untranslated preview already sent the original text without dynamic controls, a failed synthesis is not repeated.

Normal and proactive replies check source length before preprocessing. Inputs exceeding `max_input_chars` skip preprocessing and translation and go to TTS in full. If preprocessing produces an empty string, no translation or new synthesis is attempted. Continuity lives only in the current `TranslationScope`; modes are `off`, `conservative`, `allow_transition`, and `fixed_first`, with a configurable neutral-inheritance rule and segment cap. Fallback and the second synthesis attempt always use neutral, non-dynamic original text.

Cleanup is off by default and retains files for 30 days when enabled. Only unchanged local audio files returned through this plugin and recorded in its private manifest are eligible. URLs, directories, symlinks, unregistered files, paths outside AstrBot's temporary directory, and newly registered files are excluded. If registration fails, already synthesized audio can still be delivered to chat. Cleanup unlinks individual files and never recursively empties a shared directory.

To omit stage directions from the translation LLM, enable both **Enable text preprocessing** and **Ignore parenthesized text when translating** (`ignore_parenthesized_text`, off by default). The rule removes balanced ASCII and fullwidth parentheses and their contents from the translation input. For example, `（撩头发）谁要你关心了` is sent for translation as `谁要你关心了`; the chat still displays the full source.

| Key | Default | Accepted values and effect |
| --- | --- | --- |
| `enabled` | `true` | Master switch; false makes all adapters pass through. |
| `emotion_enabled` | `true` | Enables structured emotion inference and supported-provider controls. False keeps translation and provider selection. |
| `tts_provider_id` | empty | Native TTS selector. A valid ID overrides selection mode; an invalid explicit ID preserves the untouched upstream path. |
| `tts_selection_mode` | `prefer_fish` | Empty-ID behavior: prefer upstream Fish or one configured Fish; `follow_upstream` keeps the upstream provider. |
| `fish_model` | `s2.1-pro-free` | Strict Fish allowlist. Sent in the actual HTTP `model` header; failures never retry a paid model. |
| `translation_provider_id` | empty | WebUI LLM selector. Empty resolves the current session provider; an explicitly selected unavailable provider falls back to original-text TTS. |
| `target_language` | `ja` | `ja`, `en`, `ko`, `zh-CN`, `zh-TW`, `fr`, `de`, `es`, or `custom`. |
| `custom_target_language` | empty | Required non-empty language name when the target is `custom`. |
| `translation_timeout_seconds` | `60` | LLM-call deadline after a concurrency slot is acquired; range 1–300 seconds. It does not override the selected provider's HTTP/SDK timeout. |
| `translation_queue_timeout_seconds` | `10` | Maximum wait for a plugin translation slot; range 1–60 seconds. |
| `max_input_chars` | `4000` | Range 1–100000. Longer input bypasses translation without truncation. |
| `max_output_chars` | `12000` | Range 1–200000. Longer model output is rejected. |
| `max_concurrent_translations` | `2` | Range 1–100, scoped to this plugin instance. |
| `enable_proactive_compat` | `true` | Enables proactive-chat v1.2.5/v1.2.6 and private-companion v6.6.2 runtime adapters. |
| `diagnostic_log_level` | `normal` | `minimal`, `normal`, or `verbose`; never includes message text, translations, endpoint/proxy addresses, or credentials. |
| `diagnostic_event_buffer_size` | `100` | Keeps 20–500 safe events in memory for administrators; cleared on reload. |
| `slow_phase_warning_seconds` | `15` | Emits a warning when translation or TTS exceeds this duration. |

Example generated AstrBot configuration (edit through WebUI when possible):

```json
{
  "enabled": true,
  "emotion_enabled": true,
  "tts_provider_id": "",
  "tts_selection_mode": "prefer_fish",
  "fish_model": "s2.1-pro-free",
  "translation_provider_id": "",
  "target_language": "ja",
  "custom_target_language": "",
  "translation_timeout_seconds": 60,
  "translation_queue_timeout_seconds": 10,
  "max_input_chars": 4000,
  "max_output_chars": 12000,
  "max_concurrent_translations": 2,
  "enable_proactive_compat": true
}
```

An empty translation provider requires AstrBot to resolve a current chat provider for the session. The TTS model and voice must support the target language; translation cannot add language support to a monolingual voice.

For Fish free development use, configure the official `https://api.fish.audio/v1` endpoint when appropriate for the account. The plugin preserves the configured endpoint and never moves credentials between domains.

### Emotion adapter matrix

| AstrBot provider type | Adapted models | Request control |
| --- | --- | --- |
| `fishaudio_tts_api` | `s2.1-pro-free`, `s2.1-pro`, `s2-pro`, `s1` | Guarded fine-grained natural-language performance directions by default for S2/S2.1; fixed documented tags for S1; up to 3 directions per controlled span; S2 brackets or S1 parentheses |
| `elevenlabs_tts_api` | `eleven_v3` only | Whitelisted v3 audio tag |
| `minimax_tts_api` | `speech-02-hd/turbo`, `speech-2.6-hd/turbo` | Request-local `voice_setting.emotion` |
| `gemini_tts` | Gemini 2.5 Flash/Pro Preview TTS, 3.1 Flash TTS Preview, and `gemini-3.8-flash-tts` | Request-local direction and labeled transcript |
| Other types/models | Translation only | No emotion control is claimed or sent |

For Fish, the same translation call returns `fish_cues` and optional `fish_segments`. S2/S2.1 derives fine-grained performance directions from wording, punctuation, intensity, character attitude, and conversational subtext. For example, a sharp, forceful challenge can become `[very angry, high voice]` instead of the generic `[angry]`. Segments enable within-sentence transitions and phrase-local emphasis, but their text must concatenate to the plain translation exactly. S2 directions are bounded by English-character, length, deduplication, and three-direction validation. S1 remains restricted to exact cues from the official [Fish Emotion Control reference](https://docs.fish.audio/developer-guide/core-features/emotions) and rejects the S2-only `emphasis` and `clear throat` cues. Audible actions are requested only when supported by the source text and retain an emotion-bearing direction.

## Reloading, disabling, and upgrading

- **Reload:** save configuration and reload in WebUI. Runtime wrappers are generation-tagged; a newer generation deactivates the older one instead of stacking calls.
- **Disable:** set `enabled=false` and reload, or disable/unload in WebUI. Unload restores an attribute only if it still points to this plugin's wrapper, preserving later third-party wrappers.
- **Disable proactive compatibility only:** set `enable_proactive_compat=false` and reload; normal non-streaming replies can remain active.
- **Upgrade:** replace files while stopped, then start/reload and inspect compatibility logs. Check older custom-language configuration in WebUI.

Outside supported versions, the affected adapter fails closed and logs `incompatible`; it does not guess at changed internal APIs.

## Diagnostics and troubleshooting

Search logs for `Translate TTS normal compatibility`, `Translate TTS proactive compatibility`, and `Translate TTS private_companion compatibility`. The healthy runtime state is `signature_compatible_unverified`: required signatures matched, but this does not prove a source commit or successful delivery.

- **No translated audio or translation request:** confirm upstream TTS actually triggered, the result is non-streaming, this plugin is enabled for the session, and a TTS provider is selected.
- **`reason=queue_timeout`:** the plugin could not acquire one of its translation slots. Increase `translation_queue_timeout_seconds` or `max_concurrent_translations` cautiously.
- **`reason=plugin_deadline`:** the plugin's LLM-call deadline expired. Increase `translation_timeout_seconds` or select a faster dedicated translation provider.
- **`reason=provider_timeout`:** the selected LLM provider's HTTP/SDK timeout expired. Change that provider's own timeout/proxy settings; increasing only the plugin timeout cannot fix it.
- **Docker proxy:** the selected translation provider must be able to reach its proxy from inside the container. A host proxy at `127.0.0.1` is not the container host; use a container-reachable hostname/address and verify the provider from AstrBot WebUI.
- **QQ Official `APIReturnNoneError`:** this is raised by AstrBot's QQ adapter after the botpy request returns `None`; it is separate from translation. Repeated failures followed by `Websocket session starting` indicate QQ connection instability. Check container egress/global proxy and QQ credentials, then test a plain non-TTS reply with this plugin disabled.
- **Translated synthesis retries original:** the voice may not support the target language or returned no audio.
- **No visible original text:** confirm the adapter is not `incompatible`. For proactive chat, metadata must report `1.2.5` or `1.2.6` with the matching send signature.
- **Proactive is `not_installed`:** load/enable proactive-chat and reload this plugin if needed.
- **Repeated speech after reload:** unload both plugins once, load proactive-chat first, then this plugin; retain `superseded`/signature logs for diagnosis.

Use the administrator-only `/tts_diagnostics` command or the Control Page diagnostics card to view the active immutable timeout values, hashed provider reference, provider class, provider-internal timeout, proxy source presence, phase timings, and recent outcomes. `diagnostic_log_level=verbose` emits all safe phase events to AstrBot logs. The event buffer is bounded, in-memory only, and cleared on reload.

The plugin never logs source text, translated text, prompts, response content, endpoints, proxy addresses, tokens, or credentials. Exception messages are excluded; only exception class chains are recorded. AstrBot and providers may log separately.

## Privacy and security

TTS-selected text is sent to the configured translation LLM; its translation (or fallback source) is sent to the TTS provider. Review both providers' retention and network policies. The translation request contains no conversation history, images, audio, tools, or persona, but source text can still be sensitive.

The plugin does not persist translations. Its runtime wrappers do not edit AstrBot, proactive-chat, or private-companion files or shared session configuration dictionaries.

## Development and tests

From the directory containing the `translate_tts` package:

```powershell
python -m pytest translate_tts\tests
ruff check translate_tts
ruff format --check translate_tts
```

The opt-in read-only source probes and their limits are documented in [Compatibility and diagnostics](docs/compatibility.md). Neither unit tests nor probes contact a real LLM, TTS service, or QQ.

## License

MIT. See [LICENSE](LICENSE).
