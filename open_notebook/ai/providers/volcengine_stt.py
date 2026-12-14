"""
Volcengine Doubao recording-file speech recognition (豆包录音文件识别 2.0).

Registered on Esperanto's speech-to-text factory so ModelManager and
content-core resolve it through AIFactory.create_speech_to_text. The request
is the flash endpoint with base64 audio. The default resource id is
volc.seedasr.auc (model 2.0); a credential or VOLCENGINE_RESOURCE_ID can
override it. The JSON model_name stays "bigmodel".

Authentication is the new-console API key (X-Api-Key) or, when that is
absent, the legacy App Key plus Access Key. Keys are read from the model
config or the environment and are never logged.
"""

import asyncio
import base64
import os
import unicodedata
import uuid
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Dict, List, Optional, Union

import httpx
from esperanto.common_types import Model, TranscriptionResponse
from esperanto.factory import AIFactory
from esperanto.providers.stt.base import SpeechToTextModel
from loguru import logger

from open_notebook.exceptions import ConfigurationError, ExternalServiceError
from open_notebook.utils.ssl_config import httpx_verify_setting
from open_notebook.utils.url_validation import prepare_pinned_http_target

MODEL_NAME = "豆包录音文件识别 2.0"
API_MODEL_NAME = "bigmodel"
DEFAULT_RESOURCE_ID = "volc.seedasr.auc"
DEFAULT_BASE_URL = "https://openspeech.bytedance.com"
RECOGNIZE_PATH = "/api/v3/auc/bigmodel/recognize/flash"
DEFAULT_TIMEOUT_SECONDS = 300
_SUCCESS_STATUS = "20000000"
_SILENT_STATUS = "20000003"
_PROVIDER = "volcengine"
_DEFAULT_HOST = "openspeech.bytedance.com"

_ENV_API_KEY = "VOLCENGINE_API_KEY"
_ENV_APP_KEY = "VOLCENGINE_APP_KEY"
_ENV_ACCESS_KEY = "VOLCENGINE_ACCESS_KEY"
_ENV_BASE_URL = "VOLCENGINE_BASE_URL"
_ENV_RESOURCE_ID = "VOLCENGINE_RESOURCE_ID"
_ENV_SPEAKER_INFO = "VOLCENGINE_ENABLE_SPEAKER_INFO"
_TRUE_VALUES = {"1", "true", "yes", "on"}


def register_volcengine_speech_to_text() -> None:
    """Point Esperanto's factory at this adapter. Safe to call more than once."""
    AIFactory._provider_modules.setdefault("speech_to_text", {})
    AIFactory._provider_modules["speech_to_text"][_PROVIDER] = (
        "open_notebook.ai.providers.volcengine_stt:VolcengineSpeechToTextModel"
    )


def format_diarized_transcript(utterances: List[Any]) -> str:
    """Format utterances from a diarized recognition result.

    One distinct speaker, or no speaker info, is plain text: utterance texts
    are concatenated, with no extra space between CJK characters. Two or more
    speakers stay one ``说话人{id}: {text}`` line per turn, merging consecutive
    utterances from the same speaker. Empty when nothing qualifies.
    """
    pieces = _utterance_pieces(utterances)
    if not pieces:
        return ""
    speakers = {speaker for speaker, _text in pieces if speaker is not None}
    if len(speakers) < 2:
        return _join_utterance_texts([text for _speaker, text in pieces])

    lines: List[str] = []
    turn_speaker: Optional[str] = None
    turn_texts: List[str] = []
    for speaker, text in pieces:
        label = speaker if speaker is not None else "?"
        if label == turn_speaker:
            turn_texts.append(text)
            continue
        if turn_speaker is not None:
            lines.append(f"说话人{turn_speaker}: {_join_utterance_texts(turn_texts)}")
        turn_speaker = label
        turn_texts = [text]
    if turn_speaker is not None:
        lines.append(f"说话人{turn_speaker}: {_join_utterance_texts(turn_texts)}")
    return "\n".join(lines)


def _utterance_pieces(utterances: List[Any]) -> List[tuple[Optional[str], str]]:
    pieces: List[tuple[Optional[str], str]] = []
    for utterance in utterances:
        if not isinstance(utterance, dict):
            continue
        text = str(utterance.get("text") or "").strip()
        if not text:
            continue
        pieces.append((_speaker_id(utterance), text))
    return pieces


def _speaker_id(utterance: Dict[str, Any]) -> Optional[str]:
    additions = utterance.get("additions")
    candidates: List[Any] = []
    if isinstance(additions, dict):
        candidates.extend([additions.get("speaker"), additions.get("speaker_id")])
    candidates.extend([utterance.get("speaker"), utterance.get("speaker_id")])
    for candidate in candidates:
        if candidate is None:
            continue
        label = str(candidate).strip()
        if label:
            return label
    return None


def _is_cjk(char: str) -> bool:
    return unicodedata.east_asian_width(char) in {"W", "F"}


def _join_utterance_texts(parts: List[str]) -> str:
    """Concatenate utterance texts, without a space between CJK characters."""
    if not parts:
        return ""
    merged = parts[0]
    for part in parts[1:]:
        if _needs_space(merged, part):
            merged += " "
        merged += part
    return merged


def _needs_space(left: str, right: str) -> bool:
    if not left or not right:
        return False
    prev, nxt = left[-1], right[0]
    if prev.isspace() or nxt.isspace():
        return False
    # No space between CJK characters; Latin words still get one.
    return not (_is_cjk(prev) and _is_cjk(nxt))


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in _TRUE_VALUES
    return bool(value)


@dataclass
class VolcengineSpeechToTextModel(SpeechToTextModel):
    """Doubao recording-file recognition 2.0 (flash endpoint, base64 audio)."""

    resource_id: str = ""
    app_key: Optional[str] = field(default=None, repr=False)
    access_key: Optional[str] = field(default=None, repr=False)
    enable_speaker_info: Optional[bool] = None

    def __post_init__(self) -> None:
        super().__post_init__()
        self._apply_defaults()

    def _apply_defaults(self) -> None:
        config = self.config or {}

        if not (self.api_key or "").strip():
            self.api_key = _first_text(config.get("api_key"), _env(_ENV_API_KEY))
        if not (self.app_key or "").strip():
            self.app_key = _first_text(config.get("app_key"), _env(_ENV_APP_KEY))
        if not (self.access_key or "").strip():
            self.access_key = _first_text(
                config.get("access_key"), _env(_ENV_ACCESS_KEY)
            )
        if not (self.base_url or "").strip():
            self.base_url = _first_text(
                config.get("base_url"), _env(_ENV_BASE_URL), DEFAULT_BASE_URL
            )
        if not (self.resource_id or "").strip():
            configured = _first_text(config.get("resource_id"), _env(_ENV_RESOURCE_ID))
            self.resource_id = configured or DEFAULT_RESOURCE_ID
        if self.enable_speaker_info is None and "enable_speaker_info" in config:
            self.enable_speaker_info = _as_bool(config.get("enable_speaker_info"))
        elif self.enable_speaker_info is not None and not isinstance(
            self.enable_speaker_info, bool
        ):
            self.enable_speaker_info = _as_bool(self.enable_speaker_info)
        if self.enable_speaker_info is None:
            flag = _env(_ENV_SPEAKER_INFO)
            if flag:
                self.enable_speaker_info = flag.lower() in _TRUE_VALUES
        if not (self.model_name or "").strip():
            self.model_name = MODEL_NAME

    @property
    def provider(self) -> str:
        return _PROVIDER

    def _get_default_model(self) -> str:
        return MODEL_NAME

    def _get_models(self) -> List[Model]:
        return [
            Model(
                id=MODEL_NAME,
                owned_by=_PROVIDER,
                context_window=None,
                type="speech_to_text",
            )
        ]

    def transcribe(
        self,
        audio_file: Union[str, BinaryIO],
        language: Optional[str] = None,
        prompt: Optional[str] = None,
    ) -> TranscriptionResponse:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.atranscribe(audio_file, language, prompt))
        raise RuntimeError(
            "Volcengine transcription is already inside an event loop; "
            "await atranscribe() instead of calling transcribe()"
        )

    async def atranscribe(
        self,
        audio_file: Union[str, BinaryIO],
        language: Optional[str] = None,
        prompt: Optional[str] = None,
    ) -> TranscriptionResponse:
        # language and prompt are intentionally ignored: the API detects language.
        del language, prompt
        audio_bytes, audio_format = _read_audio(audio_file)
        if not audio_bytes:
            raise ConfigurationError("No audio data was provided for transcription")

        headers = self._headers()
        body = self._request_body(audio_bytes, audio_format)
        url = self._recognize_url()
        timeout = self._timeout_seconds()
        diarize = bool(self.enable_speaker_info)

        if _uses_default_host(url):
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(url, json=body, headers=headers)
        else:
            prepared = await prepare_pinned_http_target(url, "volcengine")
            pinned_headers = dict(headers)
            pinned_headers.update(prepared.headers)
            async with httpx.AsyncClient(
                timeout=timeout,
                verify=httpx_verify_setting(),
            ) as client:
                response = await client.post(
                    prepared.url,
                    json=body,
                    headers=pinned_headers,
                    extensions=prepared.extensions,
                )
        return _interpret_response(
            response,
            diarize=diarize,
            model_name=self.model_name or MODEL_NAME,
        )

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "X-Api-Resource-Id": (self.resource_id or DEFAULT_RESOURCE_ID).strip(),
            "X-Api-Request-Id": str(uuid.uuid4()),
            "X-Api-Sequence": "-1",
        }
        api_key = (self.api_key or "").strip()
        app_key = (self.app_key or "").strip()
        access_key = (self.access_key or "").strip()
        if api_key:
            headers["X-Api-Key"] = api_key
            return headers
        if app_key and access_key:
            headers["X-Api-App-Key"] = app_key
            headers["X-Api-Access-Key"] = access_key
            return headers
        raise ConfigurationError(
            "Volcengine speech recognition needs an API key, or both an "
            "App Key and an Access Key. Add them under Manage → Models."
        )

    def _request_body(self, audio_bytes: bytes, audio_format: str) -> Dict[str, Any]:
        request: Dict[str, Any] = {
            "model_name": API_MODEL_NAME,
            "enable_itn": True,
            "enable_punc": True,
            "enable_ddc": False,
        }
        if self.enable_speaker_info:
            request["show_utterances"] = True
            request["enable_speaker_info"] = True
            request["ssd_version"] = "200"
        return {
            "user": {"uid": "open-notebook"},
            "audio": {
                "data": base64.b64encode(audio_bytes).decode("ascii"),
                "format": audio_format,
            },
            "request": request,
        }

    def _recognize_url(self) -> str:
        base = (self.base_url or DEFAULT_BASE_URL).strip().rstrip("/")
        return f"{base}{RECOGNIZE_PATH}"

    def _timeout_seconds(self) -> float:
        # content-core passes its own STT timeout (often an hour). Cap it so a
        # hung recognition call cannot occupy a worker longer than five minutes.
        raw = self.timeout
        if raw is None:
            return float(DEFAULT_TIMEOUT_SECONDS)
        try:
            seconds = float(raw)
        except (TypeError, ValueError):
            return float(DEFAULT_TIMEOUT_SECONDS)
        if seconds <= 0 or seconds > DEFAULT_TIMEOUT_SECONDS:
            return float(DEFAULT_TIMEOUT_SECONDS)
        return seconds


def _first_text(*values: Any) -> Optional[str]:
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return None


def _read_audio(audio_file: Union[str, BinaryIO]) -> tuple[bytes, str]:
    if isinstance(audio_file, (str, os.PathLike)):
        path = os.fspath(audio_file)
        audio_format = _format_from_name(path)
        with open(path, "rb") as handle:
            return handle.read(), audio_format
    name = getattr(audio_file, "name", "") or ""
    payload = audio_file.read()
    if isinstance(payload, str):
        payload = payload.encode()
    return payload, _format_from_name(str(name))


def _format_from_name(name: str) -> str:
    _, ext = os.path.splitext(name.lower())
    ext = ext.lstrip(".")
    return ext or "mp3"


def _uses_default_host(url: str) -> bool:
    without_scheme = url.split("://", 1)[-1]
    host = without_scheme.split("/", 1)[0].split("@")[-1]
    host = host.split(":")[0].lower()
    return host == _DEFAULT_HOST


def _interpret_response(
    response: httpx.Response, *, diarize: bool, model_name: str
) -> TranscriptionResponse:
    code = str(response.headers.get("X-Api-Status-Code") or "").strip()
    message = str(response.headers.get("X-Api-Message") or "").strip()
    if code == _SILENT_STATUS:
        return TranscriptionResponse(text="", model=model_name, provider=_PROVIDER)
    if code != _SUCCESS_STATUS:
        detail = _failure_detail(code, message, response.status_code)
        logger.warning("Volcengine speech recognition failed ({})", detail)
        raise ExternalServiceError(f"Volcengine speech recognition failed ({detail})")

    try:
        payload = response.json()
    except Exception as exc:
        raise ExternalServiceError(
            "Volcengine speech recognition returned a response that was not JSON"
        ) from exc
    if not isinstance(payload, dict):
        raise ExternalServiceError(
            "Volcengine speech recognition returned an unexpected response"
        )
    result = payload.get("result")
    if not isinstance(result, dict):
        result = {}
    text = str(result.get("text") or "")
    if diarize:
        utterances = result.get("utterances")
        if isinstance(utterances, list):
            labelled = format_diarized_transcript(utterances)
            if labelled:
                text = labelled
    return TranscriptionResponse(text=text, model=model_name, provider=_PROVIDER)


def _failure_detail(code: str, message: str, http_status: int) -> str:
    # Status code and the vendor message only. Never the response body: it
    # can contain the submitted audio or a transcript.
    if code and message:
        return f"{code}: {message}"
    if code:
        return code
    if message:
        return message
    return f"HTTP {http_status}"


register_volcengine_speech_to_text()
