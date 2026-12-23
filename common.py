"""Shared pieces: the state folder, the settings file and the log."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

DEFAULTS = {
    "engine": "say",                  # "say" or "kokoro"
    "say_command": ["/usr/bin/say"],
    "say_voice": "",                  # empty means the macOS system voice
    "kokoro_url": "http://127.0.0.1:8880",
    "kokoro_voice": "af_heart",
    "kokoro_speed": 1.0,
    "player_command": ["/usr/bin/afplay"],     # plays the WAV file Kokoro returns
    "timeout_seconds": 120,           # longest one line may play
}


def state_dir() -> Path:
    path = Path(os.environ.get("VOICE_STOP_HOME") or Path.home() / ".voice-stop-af")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def load_settings() -> dict:
    """Defaults overlaid with config.json. A mistake in the file is an error, never ignored."""
    path = state_dir() / "config.json"
    if not path.exists():
        return dict(DEFAULTS)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} must hold a JSON object")  # noqa: TRY004
    for key, value in data.items():
        if key not in DEFAULTS:
            raise ValueError(f"{path}: unknown setting '{key}'")
        default = DEFAULTS[key]
        wanted = (int, float) if isinstance(default, (int, float)) else type(default)
        if not isinstance(value, wanted) or isinstance(value, bool):  # no setting is true/false
            raise ValueError(f"{path}: setting '{key}' has the wrong type")  # noqa: TRY004
        if isinstance(default, list) and not (value and all(isinstance(v, str) for v in value)):
            raise ValueError(f"{path}: setting '{key}' must be a non-empty list of strings")
    settings = {**DEFAULTS, **data}
    if settings["engine"] not in ("say", "kokoro"):
        raise ValueError(f"{path}: engine must be 'say' or 'kokoro'")
    return settings


def log(outcome: str, *, chars: int = 0, engine: str = "", voice: str = "", detail: str = "") -> None:
    """One JSON line per event. Callers must never pass the spoken text."""
    record = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "outcome": outcome,
              "chars": chars, "engine": engine, "voice": voice}
    if detail:
        record["detail"] = detail[:400]
    with open(state_dir() / "speech.log", "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
