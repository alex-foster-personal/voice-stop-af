"""A small local Kokoro-82M text-to-speech server. Apple silicon only (MLX).

POST /v1/audio/speech {"model": "kokoro", "input": "...", "voice": "af_heart", "speed": 1.0}
returns WAV audio. It listens on 127.0.0.1 only, loads one model and warms it before the port
opens, and does not download anything while running (see download_model.py).
"""
from __future__ import annotations

import argparse
import io
import os
import sys
import threading
import wave
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

import espeakng_loader
import mlx.core as mx
import numpy as np
import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response
from mlx_audio.tts.utils import load_model
from pydantic import BaseModel

HOST = "127.0.0.1"  # loopback only, on purpose
LANGUAGES = ("a", "b")  # first letter of a voice name: American or British English
MAX_INPUT_CHARS = 4096
ESPEAK_PATH_MAX = 160  # espeak-ng ignores longer data paths and then exits
HERE = Path(__file__).resolve().parent


class SpeechRequest(BaseModel):
    model: str
    input: str
    voice: str
    speed: float = 1.0


def error(status: int, message: str) -> JSONResponse:
    print(f"[ERROR] {status} {message}", flush=True)
    return JSONResponse(status_code=status, content={"error": {"message": message}})


class Engine:
    def __init__(self, model_dir: Path) -> None:
        if not (model_dir / "config.json").is_file():
            sys.exit(f"[ERROR] no model at {model_dir}; run download_model.py first")
        if "," in str(model_dir):  # mlx-audio reads a comma in a voice path as a list of voices
            sys.exit(f"[ERROR] the model path must not contain a comma: {model_dir}")
        data_path = espeakng_loader.get_data_path()
        if len(data_path) > ESPEAK_PATH_MAX:
            sys.exit(f"[ERROR] espeak-ng data path is over {ESPEAK_PATH_MAX} characters; "
                     f"move this folder somewhere shorter: {data_path}")
        self.voices = {p.stem: p for p in sorted((model_dir / "voices").glob("*.safetensors"))
                       if p.stem[0] in LANGUAGES}
        if not self.voices:
            sys.exit(f"[ERROR] no English voices in {model_dir / 'voices'}")
        self.lock = threading.Lock()  # MLX and espeak hold process-wide state
        mx.set_cache_limit(0)  # do not keep freed GPU buffers: lower peak memory
        # model_type is explicit: otherwise mlx-audio guesses it from the folder name.
        self.model = load_model(model_dir, model_type="kokoro")
        for language in LANGUAGES:  # pay the start-up cost now, not on the first real line
            voice = next((v for v in self.voices if v.startswith(language)), None)
            if voice:
                self.synthesize("The local speech server is warming up.", voice, 1.0)
                if self.model._get_pipeline(language).g2p.fallback is None:
                    sys.exit("[ERROR] espeak fallback is off: unknown words would be skipped")

    def synthesize(self, text: str, voice: str, speed: float) -> bytes:
        with self.lock:
            chunks = [np.asarray(r.audio, dtype=np.float32) for r in self.model.generate(
                text, voice=str(self.voices[voice]), speed=speed, lang_code=voice[0])]
        if not chunks or not sum(c.size for c in chunks):
            raise RuntimeError("synthesis produced no audio")
        pcm = (np.clip(np.concatenate(chunks), -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(int(self.model.sample_rate))
            out.writeframes(pcm)
        return buffer.getvalue()


def create_app(engine: Engine) -> FastAPI:
    app = FastAPI(title="kokoro-tts")

    @app.get("/v1/audio/voices")
    def voices() -> dict:
        return {"voices": list(engine.voices)}

    @app.post("/v1/audio/speech")
    def speech(request: SpeechRequest) -> Response:
        text = request.input.strip()
        if request.model != "kokoro":
            return error(400, "model must be 'kokoro'")
        if not text or len(text) > MAX_INPUT_CHARS:
            return error(400, f"input must be 1 to {MAX_INPUT_CHARS} characters")
        if request.voice not in engine.voices:
            return error(400, f"unknown voice '{request.voice}'; valid: {', '.join(engine.voices)}")
        if not 0.25 <= request.speed <= 4.0:
            return error(400, "speed must be between 0.25 and 4.0")
        try:
            audio = engine.synthesize(text, request.voice, request.speed)
        except RuntimeError as failure:
            return error(500, str(failure))
        return Response(content=audio, media_type="audio/wav")

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=HERE / "model")
    parser.add_argument("--port", type=int, default=8880)
    args = parser.parse_args()
    app = create_app(Engine(args.model_dir))
    print(f"[OK] listening on http://{HOST}:{args.port}", flush=True)
    uvicorn.run(app, host=HOST, port=args.port, log_level="warning", access_log=False)
