"""Speech to text for the weekly-summary dictation button.

The browser records a short clip and posts it here; this sends it to the
provider chosen by STT_PROVIDER ("gemini" or "elevenlabs") and returns the
transcript. API keys stay on the server - the browser never sees them.
"""
import base64
import logging

import httpx
from google import genai
from google.genai import types

from app.core.config import settings
from app.gateway.errors import AppError, ConflictError

log = logging.getLogger("tsheet.speech")

ELEVENLABS_URL = "https://api.elevenlabs.io/v1/speech-to-text"
GEMINI_PROMPT = (
    "Transcribe the speech in this audio exactly as spoken, in the language spoken. "
    "Return only the transcript text - no preface, no quotes, no notes. "
    "If there is no speech, return an empty string."
)


def provider() -> str:
    p = (settings.STT_PROVIDER or "").strip().lower()
    if p == "gemini" and settings.GEMINI_API_KEY:
        return "gemini"
    if p == "elevenlabs" and settings.ELEVENLABS_API_KEY:
        return "elevenlabs"
    return ""


def live_enabled() -> bool:
    """Streaming dictation runs on Gemini's Live API, so it needs the Gemini provider."""
    return provider() == "gemini"


_clients: dict[tuple[str, str], genai.Client] = {}


def _client() -> genai.Client:
    """One long-lived SDK client per (key, base URL). It has to be kept alive: the SDK closes
    its HTTP session when a Client is garbage-collected, which would break an in-flight call."""
    key = (settings.GEMINI_API_KEY, settings.GEMINI_API_BASE)
    if key not in _clients:
        # GEMINI_API_BASE is only for tests / a corporate proxy; leave blank for Google.
        opts = types.HttpOptions(base_url=settings.GEMINI_API_BASE) if settings.GEMINI_API_BASE else None
        _clients[key] = genai.Client(api_key=settings.GEMINI_API_KEY, http_options=opts)
    return _clients[key]


def live_connect_args() -> dict:
    """Arguments for `client.aio.live.connect(...)` - Gemini Live API, transcription only."""
    return {
        "model": settings.GEMINI_LIVE_MODEL,
        "config": types.LiveConnectConfig(
            response_modalities=["TEXT"],
            # Empty language_codes = automatic language detection.
            input_audio_transcription=types.AudioTranscriptionConfig(language_codes=[], mode=settings.GEMINI_LIVE_MODE),
        ),
    }


def live_events(message) -> list[tuple[str, str]]:
    """("interim" | "final", text) pairs carried by one Live API message.

    Transcripts can arrive in `interim_input_transcription` / `input_transcription`, or - for the
    dedicated transcription models - as `audio_transcription` parts of the model turn."""
    out: list[tuple[str, str]] = []
    content = message.server_content
    if not content:
        return out
    if content.interim_input_transcription and content.interim_input_transcription.text:
        out.append(("interim", content.interim_input_transcription.text))
    if content.input_transcription and content.input_transcription.text:
        out.append(("final", content.input_transcription.text))
    if content.model_turn:
        for part in content.model_turn.parts or []:
            heard = part.audio_transcription
            if heard and heard.text:
                out.append(("final" if heard.finished else "interim", heard.text))
            elif part.text and not part.thought:
                out.append(("final", part.text))
    return out


def describe_live_message(message) -> str:
    """Field names only (never the spoken words) - for diagnosing what the service sends."""
    top = [k for k, v in message.model_dump(exclude_none=True).items() if v not in (None, {}, [])]
    inner = []
    if message.server_content:
        inner = [k for k, v in message.server_content.model_dump(exclude_none=True).items() if v not in (None, {}, [])]
    return f"message fields={top} server_content fields={inner}"


def _response_text(response) -> str:
    """Text out of a generate_content response. Ordinary models answer in text parts; dedicated
    transcription models answer in `audio_transcription` parts (which `response.text` skips)."""
    pieces: list[str] = []
    for candidate in response.candidates or []:
        for part in (candidate.content.parts if candidate.content else None) or []:
            if getattr(part, "thought", None):
                continue
            if part.text:
                pieces.append(part.text)
            elif part.audio_transcription and part.audio_transcription.text:
                pieces.append(part.audio_transcription.text)
        break  # first candidate only
    return " ".join(p.strip() for p in pieces if p.strip()).strip()


def _base_mime(mime: str) -> str:
    # "audio/webm;codecs=opus" -> "audio/webm"
    return (mime or "audio/webm").split(";")[0].strip().lower() or "audio/webm"


def _fail(name: str, res: httpx.Response) -> AppError:
    return AppError(f"The {name} speech service couldn't transcribe that (HTTP {res.status_code}).", code="STT_FAILED", status_code=502)


def transcribe(audio: bytes, mime: str, filename: str = "speech.webm") -> str:
    chosen = provider()
    if not chosen:
        raise ConflictError("Speech to text isn't set up on this server.")
    if not audio:
        raise ConflictError("No audio received.")
    if len(audio) > settings.STT_MAX_UPLOAD_MB * 1024 * 1024:
        raise ConflictError(f"That recording is too long (limit {settings.STT_MAX_UPLOAD_MB} MB).")
    mime = _base_mime(mime)
    try:
        if chosen == "gemini":
            response = _client().models.generate_content(
                model=settings.GEMINI_MODEL,
                contents=[GEMINI_PROMPT, types.Part.from_bytes(data=audio, mime_type=mime)],
            )
            text = _response_text(response)
            log.info("gemini stt: %d bytes %s -> %d chars", len(audio), mime, len(text))
            if not text:
                log.warning("gemini stt returned no text: prompt_feedback=%s", getattr(response, "prompt_feedback", None))
            return text
        res = httpx.post(
            ELEVENLABS_URL,
            headers={"xi-api-key": settings.ELEVENLABS_API_KEY},
            data={"model_id": settings.ELEVENLABS_STT_MODEL},
            files={"file": (filename, audio, mime)},
            timeout=60,
        )
        if res.status_code != 200:
            raise _fail("ElevenLabs", res)
        text = (res.json().get("text") or "").strip()
        log.info("elevenlabs stt: %d bytes %s -> %d chars", len(audio), mime, len(text))
        return text
    except AppError:
        raise
    except Exception as exc:  # network errors, SDK API errors (bad key, quota, ...)
        log.warning("%s stt failed: %s", chosen, exc)
        raise AppError(f"The {chosen} speech service couldn't transcribe that. Try again.", code="STT_FAILED", status_code=502)
