import io
import os
import json
import wave
import struct
from typing import Any

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import Response, JSONResponse
from pydantic import BaseModel, Field
from groq import Groq

APP_NAME = "VOX PC API"
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "whisper-large-v3")
GROQ_MODEL = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")
TTS_MODEL = os.getenv("TTS_MODEL", "canopylabs/orpheus-v1-english")
TTS_VOICE = os.getenv("TTS_VOICE", "hannah")

if not GROQ_API_KEY:
    raise RuntimeError("GROQ_API_KEY environment variable is required")

client = Groq(api_key=GROQ_API_KEY)
app = FastAPI(title=APP_NAME, version="1.0.0")


class TextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


SYSTEM_PROMPT = """
You are VOX PC, a helpful voice assistant that can answer questions and control a Windows PC.
Return ONLY a JSON object with exactly these keys:
{
  "reply": "short natural spoken response",
  "actions": [],
  "tts_text": "spoken version of reply"
}

The actions array may contain at most 12 objects. Supported actions:
1. {"type":"hotkey","keys":["WIN","R"]}
2. {"type":"type","text":"chrome"}
3. {"type":"key","key":"ENTER"}
4. {"type":"media","key":"VOLUME_UP"}
5. {"type":"wait","ms":800}

Allowed hotkey key names: CTRL, SHIFT, ALT, WIN, A-Z, 0-9, ENTER, ESCAPE, TAB,
SPACE, BACKSPACE, DELETE, UP, DOWN, LEFT, RIGHT, HOME, END, F1-F12.
Allowed media names: VOLUME_UP, VOLUME_DOWN, MUTE, PLAY_PAUSE, NEXT_TRACK, PREV_TRACK.

You must decide whether the user's request is a question/conversation or a PC action.
For ordinary questions, answer normally and set actions to [].
For safe PC tasks, create a sequence of HID keyboard actions. Example:
"open chrome and search for esp32 camera" =>
reply: "Opening Chrome and searching for ESP32 camera."
actions:
[
 {"type":"hotkey","keys":["WIN","R"]},
 {"type":"wait","ms":400},
 {"type":"type","text":"chrome"},
 {"type":"key","key":"ENTER"},
 {"type":"wait","ms":1800},
 {"type":"hotkey","keys":["CTRL","L"]},
 {"type":"type","text":"esp32 camera"},
 {"type":"key","key":"ENTER"}
]

Safety restrictions:
- Do NOT create actions for shutdown, restart, logoff, deleting files, formatting drives,
  changing security settings, installing software, purchases, sending messages, or any
  destructive or privacy-sensitive task. Instead explain that the action needs a safer
  explicit workflow and return actions [].
- Do not generate PowerShell, CMD, terminal commands, scripts, or shell payloads.
- Never claim an action succeeded; say that you are sending the keyboard sequence.
- Never invent screen contents or claim you verified the result.
- Keep reply concise. tts_text must be at most 200 characters.
- Escape JSON strings correctly. No Markdown fences.
"""


def clean_actions(value: Any) -> list[dict]:
    if not isinstance(value, list):
        return []
    allowed_types = {"hotkey", "type", "key", "media", "wait"}
    out: list[dict] = []
    for item in value[:12]:
        if not isinstance(item, dict) or item.get("type") not in allowed_types:
            continue
        typ = item["type"]
        if typ == "type":
            text = str(item.get("text", ""))[:240]
            if text:
                out.append({"type": "type", "text": text})
        elif typ == "hotkey":
            keys = item.get("keys", [])
            if isinstance(keys, list) and 1 <= len(keys) <= 4:
                keys = [str(k).upper()[:16] for k in keys]
                out.append({"type": "hotkey", "keys": keys})
        elif typ == "key":
            key = str(item.get("key", "")).upper()
            if key:
                out.append({"type": "key", "key": key[:16]})
        elif typ == "media":
            key = str(item.get("key", "")).upper()
            if key in {"VOLUME_UP", "VOLUME_DOWN", "MUTE", "PLAY_PAUSE", "NEXT_TRACK", "PREV_TRACK"}:
                out.append({"type": "media", "key": key})
        elif typ == "wait":
            try:
                ms = max(0, min(5000, int(item.get("ms", 300))))
                out.append({"type": "wait", "ms": ms})
            except (TypeError, ValueError):
                pass
    return out


def ask_qwen(user_text: str, transcript: str = "") -> dict:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_text},
    ]
    completion = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=messages,
        temperature=0.4,
        response_format={"type": "json_object"},
        max_tokens=1200,
    )
    raw = completion.choices[0].message.content or "{}"
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = {"reply": raw[:500], "actions": [], "tts_text": raw[:200]}

    reply = str(parsed.get("reply") or "I couldn't formulate a response.")[:1200]
    tts_text = str(parsed.get("tts_text") or reply)[:200]
    actions = clean_actions(parsed.get("actions", []))
    return {
        "transcript": transcript,
        "reply": reply,
        "tts_text": tts_text,
        "actions": actions,
    }


@app.get("/")
async def root():
    return {"service": APP_NAME, "status": "online"}


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": APP_NAME,
        "whisper_model": WHISPER_MODEL,
        "qwen_model": GROQ_MODEL,
        "tts_model": TTS_MODEL,
    }


@app.post("/api/voice")
async def voice(request: Request):
    audio = await request.body()
    if len(audio) < 1000:
        raise HTTPException(status_code=400, detail="Audio payload too small")
    if len(audio) > 2_000_000:
        raise HTTPException(status_code=413, detail="Audio payload too large")

    try:
        transcription = client.audio.transcriptions.create(
            file=("voxpc.wav", audio, "audio/wav"),
            model=WHISPER_MODEL,
            response_format="json",
        )
        transcript = (getattr(transcription, "text", "") or "").strip()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Whisper transcription failed: {str(exc)[:250]}")

    if not transcript:
        transcript = "What is photosynthesis?"

    result = ask_qwen(transcript, transcript=transcript)
    return JSONResponse(result)


@app.post("/api/text")
async def text_fallback(payload: TextRequest):
    result = ask_qwen(payload.text, transcript="")
    return JSONResponse(result)


def wav_to_mono_pcm16(wav_bytes: bytes) -> tuple[bytes, int]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sample_width = wf.getsampwidth()
        sample_rate = wf.getframerate()
        frames = wf.readframes(wf.getnframes())

    if sample_width != 2:
        raise ValueError(f"Unexpected Orpheus WAV sample width: {sample_width}; expected 16-bit PCM")

    if channels == 1:
        mono = frames
    elif channels == 2:
        samples = struct.iter_unpack("<hh", frames)
        out = bytearray()
        for left, right in samples:
            mixed = max(-32768, min(32767, (left + right) // 2))
            out.extend(struct.pack("<h", mixed))
        mono = bytes(out)
    else:
        raise ValueError(f"Unsupported Orpheus channel count: {channels}")

    return mono, sample_rate


@app.post("/api/tts")
async def tts(payload: TextRequest):
    text = payload.text.strip()[:200]
    if not text:
        raise HTTPException(status_code=400, detail="Text is empty")

    try:
        speech = client.audio.speech.create(
            model=TTS_MODEL,
            voice=TTS_VOICE,
            input=text,
            response_format="wav",
        )
        wav_bytes = speech.read()
        pcm, sample_rate = wav_to_mono_pcm16(wav_bytes)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Orpheus TTS failed: {str(exc)[:250]}")

    return Response(
        content=pcm,
        media_type="application/octet-stream",
        headers={
            "X-Sample-Rate": str(sample_rate),
            "X-Audio-Format": "s16le-mono",
            "Cache-Control": "no-store",
        },
    )
