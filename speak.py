#!/usr/bin/env python3
"""Speak one line, one speaker at a time.

  echo "Tests pass." | python3 speak.py      speak a line
  python3 speak.py mute on|off|status        silence or restore
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

from common import load_settings, log, state_dir

HTTP_TIMEOUT_SECONDS = 60


class SpeechError(Exception):
    pass


def mute(action: str) -> str:
    flag = state_dir() / "muted"
    if action == "on":
        flag.touch()
    elif action == "off":
        flag.unlink(missing_ok=True)
    elif action != "status":
        raise ValueError("usage: speak.py mute on|off|status")
    return "muted" if flag.exists() else "unmuted"


def _run(command: list, timeout: float, stdin: str = "") -> None:
    try:
        done = subprocess.run(command, input=stdin.encode(), capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        raise SpeechError(f"{command[0]} ran longer than {timeout}s and was stopped") from None
    except OSError as error:
        raise SpeechError(f"cannot run {command[0]}: {error.strerror}") from None
    if done.returncode != 0:
        message = done.stderr.decode(errors="replace").strip()
        if stdin:
            message = message.replace(stdin, "<line>")
        raise SpeechError(f"{command[0]} exited {done.returncode}: {message}")


def _check_say_voice(command: list, voice: str) -> None:
    """`say` exits 0 and uses another voice for a name it does not know, so check first."""
    try:
        listing = subprocess.run(command + ["-v", "?"], capture_output=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError):
        raise SpeechError(f"cannot list the voices of {command[0]}") from None
    rows = listing.stdout.decode(errors="replace").splitlines()
    names = {re.split(r"\s+[a-z]{2,3}[_-]\w+\s+#", row)[0].strip().lower() for row in rows}
    names |= {name.split(" (")[0] for name in names}  # "Name (Language (Region))" also answers to Name
    if voice.lower() not in names:
        raise SpeechError(f"say has no voice named '{voice}'; list them with: say -v '?'")


def _say(text: str, settings: dict) -> None:
    command = list(settings["say_command"])
    if settings["say_voice"]:
        _check_say_voice(command, settings["say_voice"])
        command += ["-v", settings["say_voice"]]
    # The line goes in on stdin, so it never shows in the process list or reads as an option.
    _run(command, settings["timeout_seconds"], stdin=text)


def _kokoro(text: str, settings: dict) -> None:
    body = {"model": "kokoro", "input": text, "voice": settings["kokoro_voice"],
            "speed": settings["kokoro_speed"]}
    url = settings["kokoro_url"].rstrip("/") + "/v1/audio/speech"
    request = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never proxy the line
    try:
        with direct.open(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            audio = response.read()
    except urllib.error.HTTPError as error:
        try:
            reason = json.load(error)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            reason = "no error message"
        raise SpeechError(f"Kokoro server returned HTTP {error.code}: {reason}") from None
    except OSError as error:
        raise SpeechError(f"Kokoro server not reachable at {url}: {error}") from None
    if audio[:4] != b"RIFF":
        raise SpeechError(f"{url} did not return WAV audio")
    handle, path = tempfile.mkstemp(suffix=".wav")
    try:
        with os.fdopen(handle, "wb") as wav:
            wav.write(audio)
        _run(list(settings["player_command"]) + [path], settings["timeout_seconds"])
    finally:
        os.unlink(path)


def speak(text: str) -> str:
    """Wait for the floor, speak, log. Returns the outcome: ok, muted or error."""
    engine = voice = ""
    try:
        settings = load_settings()
        engine = settings["engine"]
        voice = settings["kokoro_voice"] if engine == "kokoro" else settings["say_voice"] or "system"
        # The kernel drops this lock when the process ends, so a crash cannot leave it stuck.
        with open(state_dir() / "queue.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if mute("status") == "muted":  # checked after the wait: mute also covers queued lines
                outcome = "muted"
            else:
                (_kokoro if engine == "kokoro" else _say)(text, settings)
                outcome = "ok"
        log(outcome, chars=len(text), engine=engine, voice=voice)
    except Exception as error:  # noqa: BLE001  detached: the log is the only place to be loud
        outcome = "error"
        detail = str(error) if isinstance(error, (SpeechError, ValueError, OSError)) else type(error).__name__
        log(outcome, chars=len(text), engine=engine, voice=voice, detail=detail)
    return outcome


def main(argv: list) -> int:
    if argv[:1] == ["mute"] and len(argv) == 2 and argv[1] in ("on", "off", "status"):
        print(mute(argv[1]))
        return 0
    if argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    text = sys.stdin.buffer.read().decode("utf-8", errors="replace").strip()
    if not text:
        return 0
    outcome = speak(text)
    if outcome == "error":
        print(f"speech failed, see {state_dir() / 'speech.log'}", file=sys.stderr)
    return 1 if outcome == "error" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
