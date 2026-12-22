"""Stateless TTS service (safe for --scale tts=2): edge-tts en-IN online, Piper offline."""

from __future__ import annotations

import hashlib
import os
import shutil
import socket
import subprocess
import wave
from pathlib import Path
from typing import Literal

import edge_tts
from fastapi import Depends, FastAPI, HTTPException
from mutagen.mp3 import MP3
from pydantic import BaseModel, Field

from app.common.config import ensure_dirs, get_settings
from app.common.db import get_kill_switch
from app.common.schemas import TokenUser
from app.common.security import require_auth

app = FastAPI(title="KLH-AI Tutor TTS Service")
INSTANCE_ID = socket.gethostname()


class SynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    voice: str | None = None
    mode: Literal["auto", "online", "offline"] = "auto"


def _mp3_duration(path: Path) -> float:
    try:
        audio = MP3(str(path))
        return round(float(audio.info.length), 2)
    except Exception:
        return round(max(1.0, path.stat().st_size / 8000.0), 2)


def _wav_duration(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            return round(frames / float(rate), 2) if rate else 0.0
    except Exception:
        return 0.0


def _piper_available() -> bool:
    cfg = get_settings()
    piper_bin = shutil.which("piper")
    return bool(piper_bin and Path(cfg.piper_voice_path).is_file())


async def _synth_edge(text: str, voice: str, out_path: Path) -> float:
    tmp = out_path.with_suffix(".tmp.mp3")
    communicate = edge_tts.Communicate(text=text, voice=voice)
    await communicate.save(str(tmp))
    os.replace(tmp, out_path)
    return _mp3_duration(out_path)


def _synth_piper(text: str, out_path: Path) -> float:
    cfg = get_settings()
    piper_bin = shutil.which("piper")
    if not piper_bin:
        raise RuntimeError("piper binary not installed")
    model_path = Path(cfg.piper_voice_path)
    if not model_path.is_file():
        raise RuntimeError(f"piper voice file missing at {model_path}")
    tmp = out_path.with_suffix(".tmp.wav")
    cmd = [piper_bin, "--model", str(model_path), "--output_file", str(tmp)]
    cfg_path = Path(cfg.piper_voice_config)
    if cfg_path.is_file():
        cmd.extend(["--config", str(cfg_path)])
    proc = subprocess.run(cmd, input=text.encode("utf-8"), capture_output=True, timeout=60)
    if proc.returncode != 0 or not tmp.is_file():
        raise RuntimeError(f"piper failed: {proc.stderr.decode('utf-8', errors='ignore')[:200]}")
    os.replace(tmp, out_path)
    return _wav_duration(out_path)


@app.get("/health")
async def health():
    ensure_dirs()
    return {
        "service": "tts",
        "instance": INSTANCE_ID,
        "status": "ok",
        "piper_ready": _piper_available(),
        "online_voice": get_settings().tts_online_voice,
    }


@app.post("/tts/synthesize")
async def synthesize(body: SynthesizeRequest, user: TokenUser = Depends(require_auth)):
    cfg = get_settings()
    ensure_dirs(cfg)
    audio_dir = Path(cfg.media_dir) / "audio"
    text = body.text.strip()
    voice = (body.voice or cfg.tts_online_voice).strip()
    kill = await get_kill_switch()

    use_offline = (body.mode == "offline") or (body.mode == "auto" and kill)

    if not use_offline:
        key = hashlib.sha256(f"edge|{voice}|{text}".encode("utf-8")).hexdigest()[:24]
        out_path = audio_dir / f"{key}.mp3"
        try:
            if out_path.is_file() and out_path.stat().st_size > 200:
                dur = _mp3_duration(out_path)
                return {
                    "audio_url": f"/media/audio/{out_path.name}",
                    "duration_s": dur,
                    "provider": "edge-tts",
                    "voice": voice,
                    "mode": "online",
                    "cached": True,
                    "instance": INSTANCE_ID,
                }
            dur = await _synth_edge(text, voice, out_path)
            return {
                "audio_url": f"/media/audio/{out_path.name}",
                "duration_s": dur,
                "provider": "edge-tts",
                "voice": voice,
                "mode": "online",
                "cached": False,
                "instance": INSTANCE_ID,
            }
        except Exception as edge_err:
            # Fall through to Piper offline
            fallback_reason = f"edge-tts failed: {type(edge_err).__name__}"
    else:
        fallback_reason = "kill switch enabled" if kill else "offline mode requested"

    key = hashlib.sha256(f"piper|{cfg.piper_voice_path}|{text}".encode("utf-8")).hexdigest()[:24]
    out_path = audio_dir / f"{key}.wav"
    try:
        if out_path.is_file() and out_path.stat().st_size > 200:
            dur = _wav_duration(out_path)
            cached = True
        else:
            dur = _synth_piper(text, out_path)
            cached = False
        return {
            "audio_url": f"/media/audio/{out_path.name}",
            "duration_s": dur,
            "provider": "piper",
            "voice": Path(cfg.piper_voice_path).stem,
            "mode": "offline",
            "cached": cached,
            "fallback_reason": fallback_reason,
            "instance": INSTANCE_ID,
        }
    except Exception as piper_err:
        raise HTTPException(
            status_code=503,
            detail=f"TTS unavailable ({fallback_reason}; piper error: {piper_err})",
        )
