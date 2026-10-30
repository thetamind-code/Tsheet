"""Speech to text for dictation (weekly summary). See app/services/speech_service.py.

  * POST /speech/transcribe - record, then transcribe the finished clip (any provider).
  * WS   /speech/live       - live streaming: the browser sends 16 kHz PCM, we relay it to
                              Gemini's Live API (google-genai SDK) and stream the words back as
                              they are recognised. The API key never leaves the server.
"""
import asyncio
import logging

from fastapi import APIRouter, Depends, File, UploadFile, WebSocket
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocketDisconnect

from app.core.security import decode_access_token
from app.db.database import get_connection
from app.dependencies import get_current_user
from app.repositories import user_repo
from app.services import speech_service

log = logging.getLogger("tsheet.speech")

router = APIRouter(prefix="/speech", tags=["speech"])


class SpeechStatus(BaseModel):
    enabled: bool
    provider: str
    live: bool = False


class Transcript(BaseModel):
    text: str


@router.get("/status", response_model=SpeechStatus)
def status(current_user: dict = Depends(get_current_user)):
    """Lets the UI hide the microphone when no provider is configured."""
    p = speech_service.provider()
    return SpeechStatus(enabled=bool(p), provider=p, live=speech_service.live_enabled())


@router.post("/transcribe", response_model=Transcript)
async def transcribe(file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    audio = await file.read()
    # The provider call is blocking; run it off the event loop.
    text = await run_in_threadpool(
        speech_service.transcribe, audio, file.content_type or "audio/webm", file.filename or "speech.webm"
    )
    return Transcript(text=text)


# How long to keep listening for the last words after the browser says it has stopped.
_TAIL_SECONDS = 2.5


@router.websocket("/live")
async def live_transcribe(ws: WebSocket):
    """The browser can't set headers on a WebSocket, and a token in the URL would end up in
    access logs - so the first message is {"token": "<access token>"}."""
    await ws.accept()
    user = None
    try:
        first = await asyncio.wait_for(ws.receive_json(), timeout=10)
        payload = decode_access_token(str((first or {}).get("token", "")))
        if payload:
            with get_connection() as db:
                user = user_repo.get_by_id(db, payload["sub"])
    except Exception:
        user = None
    if not user:
        await ws.close(code=4401)
        return
    if not speech_service.live_enabled():
        await ws.send_json({"type": "error", "message": "Live dictation isn't set up on this server."})
        await ws.close()
        return

    from google.genai import types

    client = speech_service._client()
    try:
        async with client.aio.live.connect(**speech_service.live_connect_args()) as session:

            relayed = [0]  # transcript pieces sent to the browser
            audio_chunks = [0]

            async def browser_to_google():
                try:
                    while True:
                        msg = await ws.receive()
                        if msg["type"] == "websocket.disconnect":
                            return
                        if msg.get("bytes"):
                            audio_chunks[0] += 1
                            await session.send_realtime_input(
                                audio=types.Blob(data=msg["bytes"], mime_type="audio/pcm;rate=16000")
                            )
                        elif msg.get("text") == "end":
                            await session.send_realtime_input(audio_stream_end=True)
                            await asyncio.sleep(_TAIL_SECONDS)  # let the final words arrive
                            return
                except WebSocketDisconnect:
                    return

            async def google_to_browser():
                seen = 0
                # receive() stops at the end of each turn; keep listening for the whole dictation.
                while True:
                    async for message in session.receive():
                        if seen < 12:  # a few samples in the log make "nothing shows up" diagnosable
                            seen += 1
                            log.warning("live dictation: %s", speech_service.describe_live_message(message))
                        for kind, text in speech_service.live_events(message):
                            relayed[0] += 1
                            await ws.send_json({"type": kind, "text": text})

            sender = asyncio.create_task(browser_to_google())
            receiver = asyncio.create_task(google_to_browser())
            await asyncio.wait({sender, receiver}, return_when=asyncio.FIRST_COMPLETED)
            for t in (sender, receiver):
                t.cancel()
            if not relayed[0]:
                log.warning("live dictation ended with no transcript (%d audio chunks received from the browser)", audio_chunks[0])
        await ws.send_json({"type": "done"})
    except Exception:
        log.exception("live dictation failed")
        try:
            await ws.send_json({"type": "error", "message": "The live speech service dropped the connection."})
        except Exception:
            pass
    finally:
        try:
            await ws.close()
        except Exception:
            pass
