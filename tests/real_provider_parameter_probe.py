"""Offline probe of AstrBot 4.27–4.30 provider request serialization.

Run with AstrBot dependencies, a disposable ``ASTRBOT_ROOT`` for runtime data,
and ``PYTHONPATH`` containing both the AstrBot source and this package's parent.
No network, credentials, paid synthesis, or QQ delivery is used.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from contextlib import ExitStack
from dataclasses import replace
from inspect import getfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import astrbot
import ormsgpack
from astrbot.core.provider.sources import elevenlabs_tts_source as eleven_module
from astrbot.core.provider.sources import fishaudio_tts_api_source as fish_module
from astrbot.core.provider.sources import gemini_tts_source as gemini_module
from astrbot.core.provider.sources.elevenlabs_tts_source import ProviderElevenLabsTTSAPI
from astrbot.core.provider.sources.fishaudio_tts_api_source import (
    ProviderFishAudioTTSAPI,
)
from astrbot.core.provider.sources.gemini_tts_source import ProviderGeminiTTSAPI
from astrbot.core.provider.sources.minimax_tts_api_source import ProviderMiniMaxTTSAPI
from packaging.version import Version

from translate_tts.config import TranslationSettings
from translate_tts.emotion import TranslationResult
from translate_tts.tts_adapters import ProviderResolution, prepare_call


class FishResponse:
    status_code = 200

    def __init__(self, audio_format):
        self.headers = {"content-type": f"audio/{audio_format}"}
        self.audio = {"wav": b"RIFF", "mp3": b"ID3"}[audio_format]

    async def aiter_bytes(self):
        yield self.audio


class FishStream:
    def __init__(self, audio_format):
        self.response = FishResponse(audio_format)

    async def __aenter__(self):
        return self.response

    async def __aexit__(self, *args):
        return False


class FishClient:
    captured = None

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def stream(self, method, path, **kwargs):
        FishClient.captured = (method, path, kwargs)
        return FishStream(ormsgpack.unpackb(kwargs["content"])["format"])


class ElevenClient:
    captured = None

    async def post(self, url, **kwargs):
        ElevenClient.captured = (url, kwargs)
        return SimpleNamespace(status_code=200, content=b"audio", text="")


class GeminiModels:
    captured = None

    async def generate_content(self, **kwargs):
        GeminiModels.captured = kwargs
        data = SimpleNamespace(data=b"\x00\x00")
        part = SimpleNamespace(inline_data=data)
        content = SimpleNamespace(parts=[part])
        return SimpleNamespace(candidates=[SimpleNamespace(content=content)])


async def main() -> None:
    with (
        tempfile.TemporaryDirectory(prefix="translate-tts-provider-probe-") as temp_dir,
        ExitStack() as patches,
    ):
        for module in (fish_module, eleven_module, gemini_module):
            patches.enter_context(
                patch.object(module, "get_astrbot_temp_path", return_value=temp_dir)
            )
        patches.enter_context(patch.object(fish_module, "AsyncClient", FishClient))
        await run_probe()


async def run_probe() -> None:
    package_dir = Path(astrbot.__file__).resolve().parent
    for provider_class in (
        ProviderFishAudioTTSAPI,
        ProviderElevenLabsTTSAPI,
        ProviderMiniMaxTTSAPI,
        ProviderGeminiTTSAPI,
    ):
        assert Path(getfile(provider_class)).resolve().parent == (
            package_dir / "core/provider/sources"
        )
    host_release = Version(astrbot.__version__).release
    uses_4_30_providers = host_release >= (4, 30)
    settings = TranslationSettings()
    result = TranslationResult(
        "原文",
        "訳文",
        "happy",
        True,
        ("nostalgic", "whispering", "sighing"),
    )

    # Omit the model to exercise AstrBot's real default.
    fish = ProviderFishAudioTTSAPI(
        {
            "id": "fish",
            "type": "fishaudio_tts_api",
            "api_key": "fake",
            "fishaudio-tts-reference-id": "a" * 32,
        },
        {},
    )
    host_fish_model = "s3-pro" if host_release >= (4, 30, 4) else "s2-pro"
    # Exercise header preservation even on older hosts that do not set a User-Agent.
    fish.headers.setdefault("User-Agent", "probe-agent")
    original_headers = fish.headers.copy()
    assert original_headers["model"] == fish.get_model() == host_fish_model

    fish_formats = [("wav", 128, b"RIFF")]
    if uses_4_30_providers:
        fish_formats.append(("mp3", 192, b"ID3"))
    for audio_format, bitrate, audio in fish_formats:
        fish.audio_format = audio_format
        fish.mp3_bitrate = bitrate
        prepared = prepare_call(
            ProviderResolution(fish, "fishaudio_tts_api"), result, settings
        )
        assert prepared.provider.get_model() == "s2.1-pro-free"
        assert "content-type" not in prepared.provider.headers
        path = Path(await prepared.provider.get_audio(prepared.text))
        assert path.suffix == f".{audio_format}"
        assert path.read_bytes() == audio
        method, endpoint, request = FishClient.captured
        assert (method, endpoint) == ("POST", "/tts")
        assert request["headers"] == {
            **original_headers,
            "model": "s2.1-pro-free",
            "content-type": "application/msgpack",
        }
        body = ormsgpack.unpackb(request["content"])
        assert body["text"] == prepared.text
        assert body["format"] == audio_format
        assert body["mp3_bitrate"] == bitrate
        assert body["reference_id"] == fish.reference_id
        assert fish.headers == original_headers
        assert fish.get_model() == host_fish_model

    # A subsequent native call must still send the host's model and plain text.
    await fish.get_audio("原文")
    _, _, request = FishClient.captured
    assert request["headers"]["model"] == host_fish_model
    assert ormsgpack.unpackb(request["content"])["text"] == "原文"

    eleven = ProviderElevenLabsTTSAPI.__new__(ProviderElevenLabsTTSAPI)
    eleven.provider_config = {"id": "eleven", "type": "elevenlabs_tts_api"}
    eleven.api_base = "https://api.elevenlabs.io/v1"
    eleven.voice_id = "voice"
    eleven.api_key = "fake"
    eleven.model_name = "eleven_v3"
    eleven.output_format = "mp3_44100_128"
    eleven.voice_settings = {}
    eleven.client = ElevenClient()
    prepared = prepare_call(
        ProviderResolution(eleven, "elevenlabs_tts_api"), result, settings
    )
    await prepared.provider.get_audio(prepared.text)
    url, request = ElevenClient.captured
    assert url == f"{eleven.api_base}/text-to-speech/{eleven.voice_id}"
    assert request["params"] == {"output_format": eleven.output_format}
    assert request["json"] == {
        "text": "[excited] 訳文",
        "model_id": "eleven_v3",
    }
    assert eleven.voice_settings == {}

    voice_fields = {"speed": 1.2, "vol": 0.8, "pitch": 0}
    omits_empty_voice_fields = host_release >= (4, 30, 3)
    default_voice_fields = (
        {} if omits_empty_voice_fields else {"speed": 1.0, "vol": 1.0, "pitch": 0}
    )
    minimax_cases = [({}, default_voice_fields), (voice_fields, voice_fields)]
    if omits_empty_voice_fields:
        minimax_cases.append(({"speed": "", "vol": None, "pitch": ""}, {}))
    for configured, expected in minimax_cases:
        minimax = ProviderMiniMaxTTSAPI(
            {
                "id": "mini",
                "type": "minimax_tts_api",
                "model": "speech-2.6-hd",
                "minimax-voice-id": "voice",
                **{f"minimax-voice-{key}": value for key, value in configured.items()},
            },
            {},
        )
        original_voice = minimax.voice_setting.copy()
        prepared = prepare_call(
            ProviderResolution(minimax, "minimax_tts_api"), result, settings
        )
        body = json.loads(prepared.provider._build_tts_stream_body(prepared.text))
        voice = body["voice_setting"]
        assert voice["emotion"] == "happy"
        assert {key: voice[key] for key in voice_fields if key in voice} == expected
        assert minimax.voice_setting == original_voice
        assert "emotion" not in minimax.voice_setting

    gemini = ProviderGeminiTTSAPI.__new__(ProviderGeminiTTSAPI)
    gemini.provider_config = {"id": "gemini", "type": "gemini_tts"}
    gemini.prefix = "Existing style"
    gemini.voice_name = "Leda"
    gemini.client = SimpleNamespace(models=GeminiModels())
    gemini_models = ["gemini-2.5-flash-preview-tts"]
    if uses_4_30_providers:
        gemini_models.append("gemini-3.8-flash-tts")
    for model in gemini_models:
        gemini.model = model
        resolution = ProviderResolution(gemini, "gemini_tts")
        happy = prepare_call(resolution, result, settings)
        calm = prepare_call(resolution, replace(result, emotion="calm"), settings)
        for prepared, tone, other_tone in (
            (happy, "happy", "calm"),
            (calm, "calm", "happy"),
        ):
            await prepared.provider.get_audio(prepared.text)
            request = GeminiModels.captured
            assert request["model"] == model
            assert request["contents"].startswith("Existing style ")
            assert request["contents"].endswith("Transcript: 訳文")
            assert tone in request["contents"] and other_tone not in request["contents"]
            assert request["config"].response_modalities == ["AUDIO"]
        await gemini.get_audio("訳文")
        assert GeminiModels.captured["contents"] == "Existing style: 訳文"
        assert gemini.prefix == "Existing style"

    print(f"AstrBot {astrbot.__version__} provider parameter probe: PASS (4 providers)")
    print(f"Source package: {package_dir}")


if __name__ == "__main__":
    asyncio.run(main())
