# Compatibility and diagnostics

## Version 1.2 operational boundaries

- AstrBot 4.27.5 Plugin Pages and `register_web_api` are used for authenticated operations. Chat commands additionally carry AstrBot's `ADMIN` permission filter.
- All ordinary and proactive synthesis still enters through `TranslatedTTSProviderProxy`; preview deliberately uses that same resolver/translation/adapter/fallback path rather than a second implementation.
- Settings are parsed into a frozen `TranslationSettings` per plugin generation and captured by each scope. Save/reset operations report that reload is required; in-flight calls are unchanged.
- The cleanup manifest is under `data/plugin_data/astrbot_plugin_translate_tts`, while eligible audio must resolve inside AstrBot's temporary directory and still match its registration. Legacy records remain eligible when the file has not changed since registration. No shared directory enumeration or recursive delete is performed.
- Preview downloads stream a verified open file handle and recheck its identity before yielding each chunk. Cleanup rechecks the directory entry immediately before removal and uses a directory descriptor where supported. The final identity check and unlink are separate filesystem operations; concurrent external writers can still race them.
- Offline tests cover parameters, state isolation, permissions/confirmation contracts, path rejection, cancellation cleanup, preprocessing, and prompt validation. They do not prove audible quality, account quota behavior, QQ delivery, or paid-service integration.

This document separates runtime signature compatibility, pinned-source verification, simulated integration, and live end-to-end acceptance. Passing one level is not evidence for the levels after it.

## Supported matrix

| Path | Supported baseline | Required runtime surface | Unsupported/degraded behavior |
| --- | --- | --- | --- |
| Normal reply | AstrBot `>=4.27.5,<4.31`; inspected 4.27.5/4.28.1/4.28.2/4.29.1/4.29.4/4.30.3/4.30.5, non-streaming | Async-generator `ResultDecorateStage.process(self, event)`, async `Context.get_using_tts_provider_async(self, umo)`, and legacy `SessionPluginManager` or `Context.get_config(umo=...)` | Streaming replies pass through. Signature mismatch disables the normal adapter. |
| Proactive reply v1.2.5 | `astrbot_plugin_proactive_chat` v1.2.5, reference commit `d1203524f29be248a4975bac1f7586e9557434ee` | Async bound `_send_proactive_message(session_id, text)`, synchronous bound `_get_session_config(session_id)`, and synchronous `Context.get_using_tts_provider(self, umo)` | Missing/inactive reports `not_installed`; unsupported versions or signature mismatches report `incompatible`. |
| Proactive reply v1.2.6 | `astrbot_plugin_proactive_chat` v1.2.6, inspected commit `635fc18eeb84e3c7b58661425359244552286835` | Async bound `_send_proactive_message(session_id, text, event=None, initial_chain=None)` returning `bool`; the same synchronous config and TTS getter as v1.2.5 | Arguments and delivery result pass through; only the inspected versions are accepted. |
| Private Companion proactive delivery | `astrbot_plugin_private_companion` v6.6.2, inspected commit `2313fd12e1bd9b72f6db9aca17cde4359102341e` | Async bound `_send_chain_components(umo, chain, *, apply_decorating_hooks=True)`, `_create_voice_record_component(target, spoken_text, *, defer_local_playback=False)`, and `_tts_generate_audio_path(tts_provider, text)` | Other versions or signature mismatches fail closed. Only existing TTS calls are translated; no new voice trigger is added. |
| Delivery | AstrBot 4.27.5 `qq_official` | Existing AstrBot/proactive-chat sending and media-upload paths | No platform-specific upload or retry code is added. Other platforms are not declared supported. |

## Emotion provider compatibility snapshot

Checked read-only against local AstrBot 4.27.5 sources on 2026-09-07. All four `get_audio` methods accept only `text`; no emotion/model keyword argument is invented.

| Provider class/type | Model recognition | Isolated request field | Evidence level |
| --- | --- | --- | --- |
| `ProviderFishAudioTTSAPI` / `fishaudio_tts_api` | Strict plugin `fish_model` allowlist | Copied `headers` and explicit model; S2/S2.1 uses up to three guarded natural-language performance directions per controlled span, while S1 uses its fixed documented cue set | Real class with fake HTTP stream; no real listening |
| `ProviderElevenLabsTTSAPI` / `elevenlabs_tts_api` | Exact `eleven_v3` | Controlled text; shared client/voice/settings untouched | Real class with fake client |
| `ProviderMiniMaxTTSAPI` / `minimax_tts_api` | Speech 02 and 2.6 hd/turbo | Shallow call copy plus copied `voice_setting.emotion` | Real serialized body inspected |
| `ProviderGeminiTTSAPI` / `gemini_tts` | Explicit TTS model allowlist | Shallow call copy with combined `prefix` | Real SDK arguments captured by fake client |

OpenAI, Azure, Edge, DashScope, VolcEngine, MiMo, GSVI, Genie, unknown types, and unsupported models remain translation-only. No emotion adaptation is claimed for them.

Fish S2/S2.1 accepts square-bracket natural-language directions and S1 accepts a fixed parenthesized vocabulary. The plugin permits S2's fine-grained control only after structural validation: directions must be concise English text without wrappers, are limited to 96 characters, are deduplicated, and are capped at the documented recommendation of three per controlled span. S1 continues to reject cues outside its fixed documented set.

`metadata.yaml` declares `astrbot_version: ">=4.27.5,<4.31"`, only `qq_official`, and the project repository `https://github.com/Yyyyyylor/astrbot_plugin_translate_tts`.

## AstrBot 4.30.5 compatibility (v1.6.1)

Checked the official [v4.30.5 tag](https://github.com/AstrBotDevs/AstrBot/releases/tag/v4.30.5) at commit `153d3f119fbb090e3967e372856e661e30c23bc0` on 2026-12-30. The normal-stage hook, Context getters, effective session settings, and the Web API and Pages interfaces used by this plugin remain compatible. The metadata range already includes the release.

- The pinned-source probe passed 18 scenarios using the real decoration stage and Context, including session-specific TTS and plugin filtering, reasoning handling for QQ Official, WebChat, and Lark, and fenced JSON through the real OpenAI-compatible adapter with mock HTTP and TTS.
- The offline parameter probe passed for the real FishAudio, ElevenLabs v3, MiniMax, and Gemini TTS classes. AstrBot's [Fish provider](https://github.com/AstrBotDevs/AstrBot/blob/v4.30.5/astrbot/core/provider/sources/fishaudio_tts_api_source.py) defaults to `s3-pro`. The mock transport observed `s2.1-pro-free` on Translate TTS's WAV and MP3 requests and `s3-pro` on a subsequent native request from the same provider. The plugin's Fish model allowlist and emotion protocols are unchanged.
- Both probes also passed on the six previously pinned releases in an isolated Python 3.12 environment with disposable runtime data. Offline unit tests and a six-scenario Node control-page simulation cover preview confirmations, cancellation/timeout/failure invalidation, exact-message busy retries, stale plans, duplicate downloads, cleanup retries, cleanup registration and I/O failures, and synthesis fallback. Run the optional simulation separately with `node tests/control_page_probe.cjs`; Node is not required by the Python unit suite. These checks did not use a deployed host or live WebUI, call a real model, synthesize audio, or verify platform delivery or playback.

## AstrBot 4.30.3 compatibility (v1.6.0)

v1.6.0 supports official v4.30.3 commit `4942cf36c7f00f369486e58caff35780250d9b9f`. AstrBot 4.30 removed `SessionPluginManager`. The normal adapter uses `Context.get_config(umo=...)` when that exact module is missing, and retains the manager on older hosts. It applies `disabled_plugins` and `plugin_set` (defaults `[]` and `["*"]`) even when `event.plugins_name` is `None`. A read failure or malformed plugin list skips translation for that reply. The real decoration stage reads the same session's effective TTS switch. [Plugin filtering](https://github.com/AstrBotDevs/AstrBot/blob/v4.30.3/astrbot/core/pipeline/waking_check/stage.py) · [Decoration stage](https://github.com/AstrBotDevs/AstrBot/blob/v4.30.3/astrbot/core/pipeline/result_decorate/stage.py) · [Context](https://github.com/AstrBotDevs/AstrBot/blob/v4.30.3/astrbot/core/star/context.py)

- The pinned-source probe passed 18 scenarios, including session plugin filtering, session-specific TTS enablement, and reasoning handling for QQ Official, WebChat, and Lark. The real loader accepts the new metadata range, and the real OpenAI-compatible chat path processes a mock fenced-JSON translation and sends the translated text to fake TTS while preserving the original reply.
- The four-provider probe passed offline: FishAudio's real WAV/MP3 request generation, MP3 bitrate, and copied headers; omission and preservation of MiniMax `speed`/`vol`/`pitch`; ElevenLabs v3 request serialization; and Gemini `gemini-3.8-flash-tts` emotion-prefix isolation by capturing SDK arguments with a fake client.
- Validation used a separate Python 3.12 environment and disposable AstrBot runtime data. Both probes also passed against the official 4.27.5 and 4.29.4 source baselines. There was no deployed-host, live WebUI/platform, real LLM/TTS, QQ delivery, or audio playback/listening test.

## AstrBot 4.28 compatibility (v1.4.2)

Issue #1 requests AstrBot 4.28.1 support without a traceback or reproduction steps. The prior `>=4.27.5,<4.28` metadata range rejects both 4.28.1 and 4.28.2 in AstrBot's plugin loader. The new range retains 4.27.5 and permits the 4.28 series; signature guards still disable incompatible runtime surfaces.

Checked official v4.28.2 commit `3c7adafa1397e182d60b1016bf88759265113c8a`. `Context` and the normal TTS call/trigger/output contract remain compatible. The decoration stage now honors the per-message `enable_reasoning` flag; provider classes add request headers including User-Agent. Existing wrappers preserve those upstream behaviors and copied Fish headers. The v4.28.1-to-v4.28.2 diff does not change these integration surfaces. [Official stage](https://github.com/AstrBotDevs/AstrBot/blob/v4.28.2/astrbot/core/pipeline/result_decorate/stage.py), [official provider headers](https://github.com/AstrBotDevs/AstrBot/blob/v4.28.2/astrbot/core/provider/headers.py).

On 2026-10-05, the real 4.28.2 stage and Context getter passed nine offline scenarios, and the four real provider classes passed the fake-transport serialization probe. Runtime data was isolated in a disposable directory. The normal adapter now reports the actual loaded AstrBot version; its state remains `signature_compatible_unverified`, which does not claim source identity or live delivery. Proactive Chat v1.2.5/v1.2.6 and Private Companion v6.6.2 retain their existing adapters and offline contract coverage. Live QQ delivery, real LLM/TTS requests, and playback remain unverified.

## AstrBot 4.29.4 compatibility (v1.5.1)

The official v4.29.4 tag at `61335414433db721b3f7ecc93f90deafe0a59d78` preserves the normal TTS decoration stage, Context TTS getters and `llm_generate` contract. The session enablement API and Plugin Pages bridge are unchanged from v4.29.1. [Release notes](https://github.com/AstrBotDevs/AstrBot/releases/tag/v4.29.4) · [Decoration stage](https://github.com/AstrBotDevs/AstrBot/blob/v4.29.4/astrbot/core/pipeline/result_decorate/stage.py) · [Context](https://github.com/AstrBotDevs/AstrBot/blob/v4.29.4/astrbot/core/star/context.py)

The pinned-source probe exercises the real Context and OpenAI-compatible chat adapter with a mock HTTP response. With emotion enabled, v1.5.0 rejects valid JSON inside a Markdown code fence as `prompt_or_markdown` and sends the original text to TTS. v1.5.1 removes a single outer fence, validates the JSON, and sends the translation to the TTS provider while keeping the original reply visible.

## AstrBot 4.29.1 compatibility (v1.5.0)

Checked the official **v4.29.1** tag at commit `dffe922773725e9c178392c423676ad65044748c` on 2026-10-19, comparing the plugin's integration surfaces with v4.28.2. The former `<4.29` metadata ceiling blocked loading; v1.5.0 extends it to `<4.30` while keeping the 4.27.5 minimum.

- The normal decoration/TTS trigger contract, synchronous and asynchronous Context TTS getters, `llm_generate`, plugin load/unload hooks, and session enablement interfaces remain compatible. The stage's added text-to-image endpoint parameter is handled by the untouched upstream implementation. [Official stage](https://github.com/AstrBotDevs/AstrBot/blob/v4.29.1/astrbot/core/pipeline/result_decorate/stage.py), [Context](https://github.com/AstrBotDevs/AstrBot/blob/v4.29.1/astrbot/core/star/context.py).
- Fish now enters its HTTP client as an async context manager. The plugin still invokes the real provider method on a request-local copy; the fake HTTP client used by the serialization probe now supports that lifecycle. Fish headers/model, ElevenLabs, MiniMax, and Gemini serialization pass offline. Edge's native User-Agent fix remains owned by AstrBot; Edge stays translation-only. [Official Fish provider](https://github.com/AstrBotDevs/AstrBot/blob/v4.29.1/astrbot/core/provider/sources/fishaudio_tts_api_source.py).
- WebUI renames Plugin Pages to Views but retains `pages/`, `pages.*` localization, and `window.AstrBotPluginPage` aliases. Existing control-page resources and registered Web API routes therefore need no migration. Optional localized `subtitles` metadata does not change the existing schema. [Page discovery](https://github.com/AstrBotDevs/AstrBot/blob/v4.29.1/astrbot/dashboard/services/plugin_page_service.py), [bridge alias](https://github.com/AstrBotDevs/AstrBot/blob/v4.29.1/astrbot/dashboard/plugin_page_bridge.js).

Validation: 105 offline tests, nine scenarios executing the pinned 4.29.1 stage/getter and real metadata version validator, and four real provider classes with fake transports. Probe state is isolated in temporary directories; no deployed 4.29.1 host, real LLM/TTS calls, QQ delivery, audio playback, or live WebUI was tested. Proactive Chat v1.2.5/v1.2.6 and Private Companion v6.6.2 retain their adapters and existing offline contract coverage. Runtime status remains `signature_compatible_unverified`.

## Local offline inspection snapshot

The following facts were checked read-only on 2026-09-06. They describe files and process state on this machine, not a deployed or live-validated plugin:

- `C:\.D\code\AstrBot\backend\app\astrbot` reports AstrBot `4.27.5`.
- A non-secret projection of `C:\Users\25861\.astrbot\data\cmd_config.json` contains exactly one platform entry: type `qq_official`, enabled. Platform IDs, credentials, and other secret-bearing values were not copied into this document.
- `C:\Users\25861\.astrbot\data\plugins\astrbot_plugin_proactive_chat` reports v1.2.5. SHA-256 values for `main.py`, `metadata.yaml`, `core/message_sender.py`, and `core/session_config.py` all match the d120 probe constants.
- No AstrBot/Python/uvicorn backend process was observed, and `astrbot_plugin_translate_tts` was not present in the live plugin directory.

Consequently, the proactive-chat disk checkout is source-verified, but there is no loaded proactive instance to which that result can be attributed. Runtime adapter state, provider access, real model output, QQ delivery, and audio playback remain unverified.

## Runtime adaptation boundary

The plugin applies reversible runtime wrappers and never edits AstrBot or third-party plugin files. The normal adapter patches two AstrBot class attributes. The proactive-chat adapter patches two attributes on its registered instance and the synchronous getter on its Context class. The private-companion adapter patches three methods on its registered instance only; its existing decorating hooks, TTS safety checks, platform `send_by_session`, `Context.send_message`, and OneBot fallback still own delivery.

Private Companion selects a `unified_msg_origin` from bound, observed, or successful private routes, with its own generated fallback, then passes it to `_send_proactive_message_chain` and `_send_chain_components`. The adapter captures that exact UMO per asyncio task and never invents a session identifier. Its synthetic decorating event may use a derived event origin, but translation uses the selected delivery UMO and intercepts the final `_tts_generate_audio_path` call after the upstream provider choice. Voice actions enter through `_create_voice_record_component`. These call sites were inspected at the reference commit; runtime metadata only proves a version and method signatures, not source identity. For dependable delivery, configure and verify a persistent route in Private Companion; its own platform path ultimately sends through `send_by_session` or `Context.send_message` with the selected UMO.

Scopes are bound to the current asyncio task, owner, source path, session identifier, configuration snapshot, and active patch generation. A provider proxy retained outside its matching scope transparently calls the original provider. Proactive `always_send_text` is changed only in a per-call copy whose nested `tts_settings` is copied separately.

Proactive Chat v1.2.6 retains the supplied event and full initial message chain, including media. Its sender owns decoration, segmentation, after-send hooks, delivery fallbacks, and history updates. Translate TTS forwards positional/keyword arguments and returns the upstream `True`/`False` result so failed delivery is not counted as successful. On 2026-09-30, the inspected upstream sender was executed offline with fake translation/TTS/delivery boundaries to check original text and media preservation, segmentation, disabled TTS, hook interception, and failed delivery. This is simulated integration, not a loaded-instance or live-platform check. [Inspected sender source](https://github.com/Pancakes-Labs/astrbot_plugin_proactive_chat/blob/635fc18eeb84e3c7b58661425359244552286835/core/message_sender.py).

Unload/reload restores an attribute only while it still points to this plugin's wrapper. Later third-party wrappers are preserved. A newer Translate TTS generation deactivates and unwraps an older generation to avoid stacked translation calls.

## Observable adapter states

`TranslateTTSPlugin.compatibility_statuses` exposes `normal`, `proactive`, and `private_companion` `CompatibilityStatus` values. Transitions are logged under their respective `Translate TTS ... compatibility` prefixes.

| State | Meaning | Operator action |
| --- | --- | --- |
| `signature_compatible_unverified` | Required signatures matched and wrappers are active. It does not authenticate source content or prove delivery. | Continue with a source probe and live acceptance if those assurances are required. |
| `not_installed` | Adapter/dependency was not found or is inactive. | For proactive chat, install/enable v1.2.5 or v1.2.6 and reload it; reload Translate TTS if no load event was observed. |
| `disabled` | Configuration disabled the adapter, or configuration was invalid. | Check `enabled`, `enable_proactive_compat`, custom language, and numeric ranges; save and reload. |
| `incompatible` | Registry access, signatures, version, or patch installation did not meet the guarded baseline. | Do not force the patch. Restore supported versions and collect the complete detail. |
| `closed` | Adapter was unloaded or explicitly closed. | Expected during disable/unload; reload for a new generation. |
| `superseded` | A newer Translate TTS generation replaced old wrappers. | Expected during overlapping reload; confirm the new generation is signature-compatible. |

The proactive status always has `baseline_commit_verified=false` at runtime. AstrBot plugin metadata exposes a version and instance, not a trustworthy Git commit or content fingerprint. A source probe result must not be automatically attributed to the loaded instance.

## Configuration compatibility checks

The authoritative defaults are in `_conf_schema.json`; the complete operator-facing table is in the [README configuration section](../README.md#configuration). Invalid values fail closed instead of partially installing adapters.

| Keys | Accepted runtime contract | Diagnostic effect |
| --- | --- | --- |
| `enabled`, `enable_proactive_compat` | Booleans; both default to `true` | The master switch disables all paths; the proactive switch disables both proactive-chat and private-companion adapters. Save and reload after changing either value. |
| `emotion_enabled` | Boolean, default `true` | False keeps translation and TTS selection but emits no plugin-generated dynamic emotion control. |
| `tts_provider_id`, `tts_selection_mode` | Real TTS ID or empty; `prefer_fish`/`follow_upstream` | Explicit ID wins. Missing/non-TTS explicit IDs preserve upstream source speech. Ambiguous Fish selection uses upstream. |
| `fish_model` | `s2.1-pro-free`, `s2.1-pro`, `s2-pro`, or `s1` | Applied only to Fish call copies and sent in the real header. No automatic paid fallback. |
| `translation_provider_id` | Provider ID string or empty | Empty asks AstrBot to resolve the current session provider. A non-empty unavailable ID falls back to original-text TTS without silently selecting another model. |
| `target_language`, `custom_target_language` | One predefined language code, or `custom` with a non-empty name | Unknown codes and an empty custom name mark configuration invalid. Only one target language is active per plugin configuration. |
| `translation_timeout_seconds` | Integer 1–300 | LLM-call deadline after acquiring a plugin slot; it does not override provider HTTP/SDK timeouts. |
| `translation_queue_timeout_seconds` | Integer 1–60 | Bounds only the wait for a plugin translation slot. |
| `max_input_chars` | Integer 1–100000 | Longer source text bypasses translation intact. |
| `max_output_chars` | Integer 1–200000 | Longer model output is rejected and the complete source is used. |
| `max_concurrent_translations` | Integer 1–100 | Bounds translation calls for this plugin instance; a change takes effect after reload. |
| `diagnostic_log_level` | `minimal`, `normal`, or `verbose` | Controls safe AstrBot log detail without enabling content or credential logging. |

## Read-only source and integration probes

### AstrBot 4.27.5 / 4.28.1 / 4.28.2 / 4.29.1 / 4.29.4 / 4.30.3 / 4.30.5

Run with AstrBot's embedded Python and a disposable writable runtime location:

```powershell
$env:ASTRBOT_ROOT = 'C:\path\to\AstrBot'
$env:ASTRBOT_PROBE_RUNTIME_ROOT = "$env:TEMP\translate-tts-probe"
C:\path\to\AstrBot\backend\python\python.exe -B tests\real_4_27_integration.py
```

The legacy-named probe verifies import paths and fixed SHA-256 fingerprints for `ResultDecorateStage` and `Context`, validates the metadata range with the real plugin loader, and exercises voice-only/dual output, original-language fallback, disabled TTS, trigger probability, session plugin exclusion, streaming pass-through, and (since 4.28) per-message reasoning handling. The 4.29.4, 4.30.3, and 4.30.5 probes also cover translation through the real chat adapter using mock HTTP. They do not call a live model, synthesize audio, upload media, or send QQ messages. Use a disposable directory for `ASTRBOT_PROBE_RUNTIME_ROOT`.

### proactive-chat v1.2.5 reference source

```powershell
$env:PROACTIVE_CHAT_ROOT = 'C:\path\to\astrbot_plugin_proactive_chat'
python tests\real_proactive_d120_probe.py
```

This probe checks SHA-256 fingerprints for `core/message_sender.py`, `core/session_config.py`, `main.py`, and `metadata.yaml`, then checks the two required AST method signatures. It is read-only. A pass means only that the specified checkout matches the reference; it does not prove AstrBot loaded that directory or QQ received a message.

Remove the variables after probing if the same shell will start a live instance:

```powershell
Remove-Item Env:ASTRBOT_ROOT -ErrorAction SilentlyContinue
Remove-Item Env:ASTRBOT_PROBE_RUNTIME_ROOT -ErrorAction SilentlyContinue
Remove-Item Env:PROACTIVE_CHAT_ROOT -ErrorAction SilentlyContinue
```

## Automated test scope

`tests/real_provider_parameter_probe.py` uses Python with AstrBot's dependencies. Set `PYTHONPATH` to include the AstrBot source directory (the checkout root or `backend/app`) and this package's parent, and set `ASTRBOT_ROOT` to a disposable runtime directory. The probe loads the four real provider classes and checks Fish, ElevenLabs, MiniMax, and Gemini request parameters offline through serialization and fake transports/SDK clients. Check the reported AstrBot version and source package path against the intended checkout.

From the package parent directory:

```powershell
python -m pytest translate_tts\tests
ruff check translate_tts
ruff format --check translate_tts
```

The suite covers configuration, exact history-free LLM request shape, provider selection, output rejection, separate queue/plugin/provider timeouts, privacy-safe diagnostics, concurrency, cancellation, normal trigger/text restoration, duplicate source text, file-service URLs, synthesis fallback, cross-session isolation, proactive segmentation/text retention, load/reload/unload, incompatible APIs, and patch ownership.

Automated tests do not establish translation quality, spoken-language accuracy, provider permissions, QQ media upload, delivery, or playback.

## Required live acceptance (not yet run)

These checks require a disposable test conversation, explicit user authorization, credentials, network access, configured real LLM/TTS providers, and the user's actual proactive-chat or private-companion installation. Do not send a live message without explicit authorization.

1. Record the supported AstrBot version, QQ Official adapter type (including Webhook use), plugin versions/source, provider IDs, TTS model/voice, and target language without secrets.
2. In private chat, exercise a normal reply with upstream voice-only output and verify exactly one original-language text plus one playable Japanese audio message.
3. Repeat in an enabled test group and verify actual delivery/playback, not only internal return values.
4. Repeat normal, proactive-chat, and private-companion paths with upstream text/dual output enabled; confirm original text appears exactly once. For private-companion also check its explicit voice action and a saved delivery UMO.
5. Disable proactive TTS and confirm zero translation requests and unchanged original text behavior.
6. Select another language supported by the TTS model/voice and verify pronunciation.
7. Make the translation provider unavailable; confirm original-language audio plus text and no silent switch from an explicitly selected model.
8. Use a TTS voice that rejects translated text; confirm at most one original-text synthesis retry.
9. Disable/unload and reload Translate TTS; confirm pass-through while disabled and no duplicate translation/audio afterward.
10. Preserve redacted logs and record whether each message was delivered and playable. Internal “sent” flags are insufficient evidence.

Until both normal and proactive paths pass this checklist, the plugin is an implemented, simulated-tested candidate rather than a fully live-validated deployment.

## Privacy and failure diagnosis

TTS-selected text is disclosed to the translation LLM provider; the translation or fallback source is disclosed to the TTS provider. The translation request omits conversation history, images, audio, tools, and persona. The plugin does not persist translation content and does not intentionally log source/translated text. AstrBot, proactive-chat, LLM, and TTS logs may behave differently.

Structured events begin with `Translate TTS diagnostic`. Every call has an ephemeral trace ID. Timeout ownership is explicit: `queue_timeout` is the plugin semaphore wait, `plugin_deadline` is the plugin LLM deadline, and `provider_timeout` is a nested timeout raised by the selected provider. Provider IDs are hashed; exception messages and all text/content/address/credential fields are excluded. Administrators can read the bounded in-memory snapshot through `/tts_diagnostics` or the Control Page.

AstrBot 4.27.5 calls the selected provider directly from `Context.llm_generate`; providers retain their own HTTP/SDK timeout and proxy configuration. In Docker, a provider proxy must be reachable inside the container. The QQ Official `APIReturnNoneError` originates in AstrBot's `post_c2c_message` retry wrapper when botpy returns `None`, not in this plugin. AstrBot 4.27.5 retries three times; a following WebSocket restart indicates platform connection recovery. See the [v4.27.5 source](https://github.com/AstrBotDevs/AstrBot/blob/v4.27.5/astrbot/core/platform/sources/qqofficial/qqofficial_message_event.py#L742-L793) and the upstream [retry fix discussion](https://github.com/AstrBotDevs/AstrBot/issues/8977).
