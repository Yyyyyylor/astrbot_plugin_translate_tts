# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.6.0] - 2026-12-09

### Added

- Add an opt-in preprocessing rule to omit parenthesized text from translation input while preserving the visible source and original-language fallback.
- Add emotion-prefix support for Gemini `gemini-3.8-flash-tts`.

### Fixed

- Recover from malformed emotion JSON by requesting a plain translation once from the same model within the original deadline. If recovery also fails, synthesize the original text.
- Support AstrBot 4.30.3 by extending the host range to `>=4.27.5,<4.31` and using effective per-session plugin settings after the removal of `SessionPluginManager`. Older hosts retain the existing session check.

### Changed

- Update the bilingual installation links to v1.6.0.

### Validation

- Passed 116 offline unit tests, Ruff, 18 scenarios against the official 4.30.3 decoration stage and Context (including fenced translation through the real OpenAI-compatible adapter with mock HTTP), and offline parameter checks for FishAudio, MiniMax, Gemini, and ElevenLabs v3.
- The probes use fake transports/SDK clients or serialized request bodies. No real model requests, synthesis, platform delivery, or listening tests were run.

## [1.5.1] - 2026-11-05

### Fixed

- Accept a single outer JSON code fence around an emotion-enabled translation. The enclosed object still has to pass the existing translation and emotion checks before TTS uses it.

### Changed

- Verify AstrBot 4.29.4 against the official tag and add it to the pinned-source probe. The supported range stays `>=4.27.5,<4.30`.
- Update the bilingual installation links to v1.5.1.

## [1.5.0] - 2026-10-19

### Fixed

- Allow AstrBot 4.29.1 to load the plugin by extending the host range to `>=4.27.5,<4.30`; retain the existing minimum, runtime signature guards, proactive-chat/private-companion adapters, user configuration, and synthesis fallbacks.

### Changed

- Add the official v4.29.1 stage/Context fingerprints to the isolated integration probe and support Fish's new async HTTP client lifecycle in the fake-transport probe.
- Document the verified TTS/LLM/event interfaces and WebUI Views compatibility aliases; update bilingual installation links to v1.5.0.

### Validation

- 105 offline tests, Ruff checks, nine scenarios executing the official v4.29.1 stage/getter and metadata validator, and four real provider classes using fake transports passed.
- No deployed 4.29.1 host or live WebUI/platform integration, real LLM/TTS calls, QQ delivery, or audio playback was tested.

## [1.4.2] - 2026-10-05

### Fixed

- Allow AstrBot 4.28.1/4.28.2 to load the plugin by extending the host range to `>=4.27.5,<4.29`; retain the existing 4.27.5 minimum, guarded runtime signatures, proactive adapters, and synthesis fallbacks.
- Report the loaded AstrBot version in normal-pipeline diagnostics instead of always showing 4.27.x.

### Validation

- 105 offline tests and the pinned official 4.28.2 stage/getter probe passed, covering nine scenarios including original text retention, synthesis fallback, upstream TTS controls, streaming, session exclusion, and per-message reasoning display.
- Four real 4.28.2 provider classes passed fake-transport request serialization checks, including copied Fish request headers. Live QQ delivery, real LLM/TTS calls, and audio playback remain unverified.

## [1.4.1] - 2026-09-30

### Fixed

- Support Proactive Chat v1.2.6's extended send signature, forwarding its event and complete initial message chain and preserving the boolean delivery result used by upstream history and scheduling logic.
- Recheck compatibility when the same active instance reports a different version instead of reusing the previous version's adapter status.

### Changed

- Retain Proactive Chat v1.2.5 and Private Companion v6.6.2 compatibility; update bilingual compatibility hints and installation links.

### Validation

- 105 offline tests, Ruff checks, and six simulated scenarios executing the inspected upstream v1.2.6 sender passed. ZIP contents were checked for runtime modules and bilingual resources. Live platform delivery, real LLM/TTS calls, and audio playback remain unverified.

## [1.4.0] - 2026-09-30

### Added

- Adapt Private Companion v6.6.2 proactive delivery and explicit voice actions through the existing translation and TTS proxy, preserving its own triggers, message chain, and delivery fallbacks.

### Changed

- The existing `enable_proactive_compat` switch now also controls Private Companion compatibility; runtime status and bilingual configuration descriptions cover both proactive plugins.
- Remove obsolete or redundant test assertions and update the Fish provider probe to verify the current request serialization contract.

### Validation

- 102 offline tests, Ruff checks, and the real AstrBot provider parameter probe using fake transports passed. Live QQ delivery and real LLM/TTS synthesis remain unverified.

## [1.3.0] - 2026-09-17

### Added

- Complete Simplified Chinese first-paint fallbacks for the AstrBot Control Page, including prompts, preprocessing, TTS preview, diagnostics, cleanup, emotion choices, provider summaries, and action outcomes; the English locale remains available through AstrBot's language selection.
- Localized diagnostic summary labels and localized feedback for prompt reset, preview cancellation, preview generation, and client-side operation failures.

### Changed

- Fish S2/S2.1 now uses guarded, fine-grained natural-language voice directions by default instead of treating the S1 reference table as an exhaustive S2 allowlist.
- The built-in Fish prompt now directs intensity, pitch, pace, energy, restraint, character attitude, and conversational subtext, with sentence/phrase-local transitions only when supported by the text.

### Fixed

- Physical Fish cues and segment-level controls no longer silently displace the primary emotion; the request renderer keeps an emotion-bearing direction within the three-cue limit.
- S2 direction normalization removes trailing punctuation and rejects wrappers, control syntax, non-English instruction text, and overlong directions before inserting tags.
- The Control Page no longer flashes English before localization initializes or displays raw English JSON for prompt-reset and preview-cancel outcomes.

### Validation

- Full offline pytest suite, Python compilation, JSON resource parsing, Ruff checks, package-content inspection, and rendered-page visual review.

## [1.2.2] - 2026-09-08

### Added

- Privacy-safe structured diagnostics with ephemeral trace IDs, phase timings, hashed provider references, provider timeout/proxy-source metadata, a bounded in-memory event buffer, an administrator command, and a bilingual Control Page status card.
- Separate WebUI-configurable translation queue timeout so concurrency waiting no longer consumes the LLM call deadline.

### Fixed

- Distinguish plugin deadline expiry from nested LLM provider HTTP/SDK timeouts; increasing the plugin timeout no longer hides the actual timeout owner in logs.

### Documentation

- Documented Docker proxy reachability and separated AstrBot QQ Official `APIReturnNoneError`/WebSocket recovery from plugin translation failures.

## [1.2.1] - 2026-09-07

### Fixed

- Raised the default translation timeout from 15 to 60 seconds, expanded the supported ceiling to 300 seconds, and included the active limit in timeout logs so ordinary remote LLM latency is less likely to cause original-language TTS fallback.

## [1.2.0] - 2026-09-07

### Added

- Safe built-in/append/replace translation and emotion prompts with controlled placeholders and protected output validation.
- Deterministic pre-translation handling for fenced code, Markdown decoration, URLs, emoji, Markdown tables, quotes, whitespace, and bounded output.
- Reply-scoped emotion continuity modes without confidence fields or cross-message persistence.
- Manifest-only local audio registration, scheduled retention cleanup, status reporting, and confirmed manual cleanup.
- Administrator-only, two-step TTS preview commands and a small AstrBot Plugin Page for prompt reset, preprocessing preview, provider/cost inspection, cancellation, confirmed synthesis, downloads, and cleanup.
- Complete English/Simplified Chinese localization for the Control Page, plus prominent placeholder guidance beneath both custom-prompt fields.

### Safety

- Preview uses the formal provider resolver, translator, emotion adapters, isolated provider copies, timeout, cancellation, original fallback, and two-attempt ceiling.
- Cleanup ignores URLs, directories, symlinks, out-of-root paths, and files absent from the plugin manifest; it never recursively clears shared directories.
- Old configuration remains valid through defaults; active calls retain immutable settings snapshots across WebUI saves and reloads.

## [1.1.0] - 2026-09-07

### Added

- One-call structured translation plus basic emotion classification with a strict eight-value vocabulary.
- Real TTS provider selection and request-local adapters for Fish S2/S1, ElevenLabs v3, supported MiniMax Speech 02/2.6 models, and Gemini TTS.
- Complete documented Fish cue control: 49 emotions, six tone cues, 11 audio effects, five special effects, and safe combinations of up to three cues; S1 automatically uses its smaller fixed set.
- An offline parameter probe using the real AstrBot 4.27.5 provider classes and fake HTTP/SDK transports.

### Changed

- Fish defaults to `s2.1-pro-free` and sends that model in the actual request header on every Fish attempt.
- Emotion is enabled by default but can be disabled independently of translation and provider selection.

### Safety

- Shared provider headers, voice settings, prefixes, clients, voices, endpoints, and credentials are not mutated.
- Unsupported providers/models receive plain translated text; invalid explicit TTS IDs preserve the untouched upstream path.
- Fish free failures never retry a paid Fish model.

## [1.0.0] - 2026-09-07

### Added

- English and Simplified Chinese settings-panel localization through AstrBot's native WebUI language selector.
- History-free, tool-free translation immediately before existing TTS calls.
- Japanese default plus seven predefined target languages and one custom single-language option.
- Configurable translation provider, timeout, input/output limits, and concurrency bound.
- Original-text TTS fallback for translation errors and one original-text retry when translated synthesis fails or returns no audio.
- Original response preservation for normal non-streaming AstrBot 4.27.5 replies.
- Scoped compatibility adapter for `astrbot_plugin_proactive_chat` v1.2.5, based on commit `d1203524f29be248a4975bac1f7586e9557434ee`.
- Reversible, generation-aware runtime patch management.
- Compatibility status reporting, isolated unit tests, read-only probes, and bilingual documentation.

### Fixed

- Corrected Simplified Chinese README list labels that rendered literal Markdown emphasis markers.
- Kept `_conf_schema.json` as strict JSON and excluded it from Ruff formatting.

### Documentation

- Documented configuration, installation allowlist, reload/disable behavior, diagnostics, privacy boundaries, test commands, and the required live QQ acceptance checklist.
- Recorded the 2026-09-06 offline environment snapshot without treating source fingerprints as runtime or delivery evidence.

### Validation pending

- Live QQ Official private/group delivery and audio playback.
- Real translation LLM output quality and failure behavior.
- Real target-language synthesis for each selected TTS model and voice.
- Confirmation that the future loaded proactive-chat instance uses the source files already verified on disk.

### Security

- No source text, translated text, or credentials are intentionally written to plugin logs or persistent storage.
- Runtime adapters are limited by owner, task, session, source path, and active patch generation.

[1.6.0]: https://github.com/Yyyyyylor/astrbot_plugin_translate_tts/compare/v1.5.1...v1.6.0
[1.4.2]: https://github.com/Yyyyyylor/astrbot_plugin_translate_tts/compare/v1.4.1...v1.4.2
[1.4.1]: https://github.com/Yyyyyylor/astrbot_plugin_translate_tts/compare/v1.4.0...v1.4.1
[1.4.0]: https://github.com/Yyyyyylor/astrbot_plugin_translate_tts/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/Yyyyyylor/astrbot_plugin_translate_tts/compare/v1.2.2...v1.3.0
[1.2.2]: https://github.com/Yyyyyylor/astrbot_plugin_translate_tts/compare/v1.2.1...v1.2.2
[1.2.1]: https://github.com/Yyyyyylor/astrbot_plugin_translate_tts/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/Yyyyyylor/astrbot_plugin_translate_tts/compare/v1.0.0...v1.2.0
[1.0.0]: https://github.com/Yyyyyylor/astrbot_plugin_translate_tts/releases/tag/v1.0.0
