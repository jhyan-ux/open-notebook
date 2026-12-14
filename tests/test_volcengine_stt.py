"""Volcengine Doubao recording-file recognition 2.0 (flash, base64 audio)."""

import base64
import os

import httpx
import pytest
from pydantic import SecretStr

from open_notebook.ai.provider_registry import PROVIDERS
from open_notebook.ai.providers.volcengine_stt import (
    DEFAULT_RESOURCE_ID,
    MODEL_NAME,
    VolcengineSpeechToTextModel,
    format_diarized_transcript,
)
from open_notebook.domain.credential import Credential
from open_notebook.exceptions import ConfigurationError, ExternalServiceError

_ENDPOINT = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/recognize/flash"


def _response(code: str, body: dict, message: str = "") -> httpx.Response:
    return httpx.Response(
        200,
        headers={"X-Api-Status-Code": code, "X-Api-Message": message},
        json=body,
    )


def _install_client(monkeypatch, response: httpx.Response) -> dict:
    sink: dict = {}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            sink["client_kwargs"] = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, json=None, headers=None, extensions=None):
            sink["url"] = url
            sink["json"] = json
            sink["headers"] = headers
            return response

    monkeypatch.setattr(
        "open_notebook.ai.providers.volcengine_stt.httpx.AsyncClient",
        FakeClient,
    )
    return sink


@pytest.mark.asyncio
async def test_success_uses_seedasr_resource_and_base64_audio(tmp_path, monkeypatch):
    audio = tmp_path / "clip.m4a"
    audio.write_bytes(b"fake-m4a")
    sink = _install_client(
        monkeypatch,
        _response("20000000", {"result": {"text": "你好，世界"}}),
    )
    model = VolcengineSpeechToTextModel(
        model_name=MODEL_NAME, api_key="new-console-key", timeout=3600
    )

    result = await model.atranscribe(str(audio), language="zh")

    assert result.text == "你好，世界"
    assert sink["url"] == _ENDPOINT
    assert sink["client_kwargs"]["timeout"] == 300
    headers = sink["headers"]
    assert headers["X-Api-Resource-Id"] == "volc.seedasr.auc"
    assert headers["X-Api-Key"] == "new-console-key"
    assert headers["X-Api-Sequence"] == "-1"
    assert headers["X-Api-Request-Id"]
    assert "X-Api-App-Key" not in headers
    assert "X-Api-Access-Key" not in headers
    body = sink["json"]
    assert body["request"]["model_name"] == "bigmodel"
    assert body["request"]["enable_itn"] is True
    assert body["request"]["enable_punc"] is True
    assert body["request"]["enable_ddc"] is False
    assert "language" not in body["request"]
    assert "show_utterances" not in body["request"]
    assert body["audio"]["format"] == "m4a"
    assert base64.b64decode(body["audio"]["data"]) == b"fake-m4a"


@pytest.mark.asyncio
async def test_silent_audio_returns_empty_text(monkeypatch):
    sink = _install_client(monkeypatch, _response("20000003", {"result": {"text": ""}}))
    model = VolcengineSpeechToTextModel(api_key="k")
    buffer = _named_buffer(b"\x00\x00", "test_speech.mp3")

    result = await model.atranscribe(buffer, language="en")

    assert result.text == ""
    assert sink["json"]["audio"]["format"] == "mp3"
    assert "language" not in sink["json"]["request"]


@pytest.mark.asyncio
async def test_error_status_includes_vendor_message_not_the_key(monkeypatch):
    _install_client(
        monkeypatch,
        _response(
            "45000001", {"result": {"text": "secret-audio"}}, message="bad request"
        ),
    )
    model = VolcengineSpeechToTextModel(
        api_key="super-secret-key", resource_id="custom.resource"
    )

    with pytest.raises(ExternalServiceError) as caught:
        await model.atranscribe(_named_buffer(b"abc", "note.wav"))

    message = str(caught.value)
    assert "45000001" in message
    assert "bad request" in message
    assert "super-secret-key" not in message
    assert "secret-audio" not in message


@pytest.mark.asyncio
async def test_diarization_requests_speaker_info_and_formats_lines(monkeypatch):
    sink = _install_client(
        monkeypatch,
        _response(
            "20000000",
            {
                "result": {
                    "text": "plain",
                    "utterances": [
                        {"text": "第一句", "additions": {"speaker": "1"}},
                        {"text": "第二句", "additions": {"speaker_id": "2"}},
                        {"text": "   "},
                    ],
                }
            },
        ),
    )
    model = VolcengineSpeechToTextModel(api_key="k", enable_speaker_info=True)

    result = await model.atranscribe(_named_buffer(b"abc", "talk.wav"), language="zh")

    assert result.text == "说话人1: 第一句\n说话人2: 第二句"
    request = sink["json"]["request"]
    assert request["show_utterances"] is True
    assert request["enable_speaker_info"] is True
    assert request["ssd_version"] == "200"
    assert "language" not in request


@pytest.mark.asyncio
async def test_api_key_is_preferred_over_legacy_keys(monkeypatch):
    sink = _install_client(
        monkeypatch, _response("20000000", {"result": {"text": "ok"}})
    )
    model = VolcengineSpeechToTextModel(
        api_key="new-key", app_key="app", access_key="access"
    )

    await model.atranscribe(_named_buffer(b"abc", "a.mp3"))

    assert sink["headers"]["X-Api-Key"] == "new-key"
    assert "X-Api-App-Key" not in sink["headers"]
    assert "X-Api-Access-Key" not in sink["headers"]


@pytest.mark.asyncio
async def test_legacy_console_headers_when_api_key_is_absent(monkeypatch):
    sink = _install_client(
        monkeypatch, _response("20000000", {"result": {"text": "ok"}})
    )
    model = VolcengineSpeechToTextModel(app_key="app-id", access_key="access-secret")

    await model.atranscribe(_named_buffer(b"abc", "a.mp3"))

    assert sink["headers"]["X-Api-App-Key"] == "app-id"
    assert sink["headers"]["X-Api-Access-Key"] == "access-secret"
    assert "X-Api-Key" not in sink["headers"]
    assert sink["headers"]["X-Api-Resource-Id"] == DEFAULT_RESOURCE_ID


@pytest.mark.asyncio
async def test_missing_auth_fails_before_http(monkeypatch):
    called = {"post": False}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, *args, **kwargs):
            called["post"] = True
            raise AssertionError("HTTP should not be called")

    monkeypatch.setattr(
        "open_notebook.ai.providers.volcengine_stt.httpx.AsyncClient",
        FakeClient,
    )
    model = VolcengineSpeechToTextModel()

    with pytest.raises(ConfigurationError):
        await model.atranscribe(_named_buffer(b"abc", "a.mp3"))
    assert called["post"] is False


def test_factory_resolves_the_local_adapter():
    from esperanto.factory import AIFactory

    model = AIFactory.create_speech_to_text(
        "volcengine", MODEL_NAME, {"api_key": "k", "timeout": 30}
    )
    assert isinstance(model, VolcengineSpeechToTextModel)
    assert model.api_key == "k"
    assert model.resource_id == "volc.seedasr.auc"
    assert model.timeout == 30


def test_registry_names_model_2_not_turbo():
    spec = PROVIDERS["volcengine"]
    assert spec.display_name == "火山引擎 豆包录音文件识别 2.0"
    assert spec.test_model == MODEL_NAME
    assert spec.modalities == ("speech_to_text",)
    assert DEFAULT_RESOURCE_ID == "volc.seedasr.auc"
    assert "极速" not in spec.display_name
    assert "auc_turbo" not in (spec.optional_env + spec.required_any_env)


def test_diarized_formatter_skips_blank_utterances():
    text = format_diarized_transcript(
        [
            {"text": "", "speaker": "1"},
            "not-a-dict",
            {"text": "有人说话", "speaker_id": "3"},
        ]
    )
    assert text == "有人说话"


def test_single_speaker_is_plain_text_without_labels():
    chinese = format_diarized_transcript(
        [
            {"text": "今天天气", "additions": {"speaker": "1"}},
            {"text": "很好。", "additions": {"speaker": "1"}},
            {"text": "我们出发吧。", "speaker": "1"},
        ]
    )
    assert chinese == "今天天气很好。我们出发吧。"
    assert "说话人" not in chinese

    english = format_diarized_transcript(
        [
            {"text": "Hello", "speaker": "1"},
            {"text": "there.", "speaker": "1"},
        ]
    )
    assert english == "Hello there."


def test_no_speaker_field_is_plain_text():
    text = format_diarized_transcript(
        [
            {"text": "第一句"},
            {"text": "第二句。", "additions": {}},
            {"text": "第三句", "speaker": None, "speaker_id": None},
        ]
    )
    assert text == "第一句第二句。第三句"
    assert "说话人" not in text


def test_two_speakers_merge_consecutive_same_speaker_utterances():
    text = format_diarized_transcript(
        [
            {"text": "你好", "additions": {"speaker": "1"}},
            {"text": "   ", "additions": {"speaker": "1"}},
            {"text": "世界", "additions": {"speaker": "1"}},
            {"text": "Hi", "speaker_id": "2"},
            {"text": "there", "speaker": "2"},
            {"text": "还有", "additions": {"speaker": "1"}},
            {"text": "一句", "additions": {"speaker": "1"}},
        ]
    )
    assert text == "说话人1: 你好世界\n说话人2: Hi there\n说话人1: 还有一句"


@pytest.mark.asyncio
async def test_provision_drops_a_stale_api_key(monkeypatch):
    monkeypatch.setenv("VOLCENGINE_API_KEY", "stale-key")
    monkeypatch.setenv("VOLCENGINE_RESOURCE_ID", "stale-resource")
    cred = Credential(
        name="Doubao",
        provider="volcengine",
        app_key=SecretStr("app"),
        access_key=SecretStr("access"),
        enable_speaker_info=False,
    )
    from open_notebook.ai.key_provider import _provision_volcengine

    assert await _provision_volcengine(cred) is True
    assert "VOLCENGINE_API_KEY" not in os.environ
    assert "VOLCENGINE_RESOURCE_ID" not in os.environ
    assert os.environ["VOLCENGINE_APP_KEY"] == "app"
    assert os.environ["VOLCENGINE_ACCESS_KEY"] == "access"
    assert os.environ["VOLCENGINE_ENABLE_SPEAKER_INFO"] == "false"


def test_legacy_keys_round_trip_encrypted(monkeypatch):
    import open_notebook.utils.encryption as enc

    monkeypatch.setenv("OPEN_NOTEBOOK_ENCRYPTION_KEY", "test-passphrase")
    monkeypatch.delenv("OPEN_NOTEBOOK_ENCRYPTION_KEY_FILE", raising=False)
    monkeypatch.setattr(enc, "_ENCRYPTION_KEY", None)
    monkeypatch.setattr(enc, "_FERNET", None)
    monkeypatch.setattr(enc, "_FERNET_LEGACY", None)
    monkeypatch.setattr(enc, "PBKDF2_ITERATIONS", 1_000)

    cred = Credential(
        name="Doubao",
        provider="volcengine",
        app_key=SecretStr("legacy-app"),
        access_key=SecretStr("legacy-access"),
        resource_id="volc.seedasr.auc",
        enable_speaker_info=False,
    )
    data = cred._prepare_save_data()
    stored_app = data["config"]["app_key"]
    stored_access = data["config"]["access_key"]
    assert stored_app.startswith("pbkdf2v1:")
    assert stored_access.startswith("pbkdf2v1:")
    assert "legacy-app" not in stored_app
    assert "legacy-access" not in stored_access
    assert data.get("app_key") is None
    assert data.get("access_key") is None

    loaded = Credential(
        name="Doubao",
        provider="volcengine",
        config={
            "app_key": stored_app,
            "access_key": stored_access,
            "resource_id": "volc.seedasr.auc",
            "enable_speaker_info": False,
        },
    )
    assert loaded.app_key is not None
    assert loaded.app_key.get_secret_value() == "legacy-app"
    assert loaded.access_key is not None
    assert loaded.access_key.get_secret_value() == "legacy-access"
    esperanto_config = loaded.to_esperanto_config()
    assert esperanto_config["app_key"] == "legacy-app"
    assert esperanto_config["access_key"] == "legacy-access"
    assert esperanto_config["enable_speaker_info"] is False
    assert esperanto_config["resource_id"] == "volc.seedasr.auc"

    from api.credentials_service import credential_to_response

    response = credential_to_response(loaded)
    dumped = response.model_dump()
    blob = str(dumped)
    assert "legacy-app" not in blob
    assert "legacy-access" not in blob
    assert dumped["has_app_key"] is True
    assert dumped["has_access_key"] is True
    assert dumped["resource_id"] == "volc.seedasr.auc"
    assert dumped["enable_speaker_info"] is False


def _named_buffer(payload: bytes, name: str):
    import io

    buffer = io.BytesIO(payload)
    buffer.name = name
    return buffer
