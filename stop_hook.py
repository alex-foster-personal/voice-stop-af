#!/usr/bin/env python3
"""Claude Code Stop hook: hand the closing spoken line to speak.py and return at once."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from common import log

MARKER = "\U0001F50A"  # the loudspeaker emoji
SPEAKER = Path(__file__).resolve().parent / "speak.py"
MAX_CHARS = 1000
# Emoji and pictographs, which speech engines read out by name.
SYMBOLS = re.compile("[\u200d\u20e3\u2190-\u21ff\u2300-\u23ff\u25a0-\u27bf\u2b00-\u2bff"
                     "\ufe00-\ufe0f\U0001F000-\U0001FAFF\U000E0020-\U000E007F]")


def strip_markup(text: str) -> str:
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)        # links and images keep their label
    text = re.sub(r"<(https?://[^\s<>]*)>", r"\1", text)          # <url> is a link, not a tag
    text = re.sub(r"</?[A-Za-z][^>]*>", "", text)                 # HTML tags, before their URLs are touched
    text = re.sub(r"""https?://[^\s<>"]*[^\s<>"'.,;:!?)]""", "link", text)  # nobody wants a URL read out
    text = re.sub(r"`|\*+|~~|(?<!\w)_+|_+(?!\w)", "", text)      # emphasis, not snake_case
    while "[[" in text or "]]" in text:                           # `say` runs [[...]] as commands
        text = text.replace("[[", "").replace("]]", "")           # repeat: a removal can join a new pair
    text = SYMBOLS.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r" ([,.;:!?])", r"\1", text)


def spoken_line(message: str) -> str:
    """The text to speak, or "" when the message does not end with a marked line."""
    lines = [line.strip() for line in message.splitlines() if line.strip()]
    if not lines or not lines[-1].startswith(MARKER):
        return ""
    line = re.sub(r"<e>.*?</e>", "", lines[-1][1:])  # tone tag: neither engine can act on it
    return strip_markup(line)[:MAX_CHARS]


def hand_off(text: str) -> None:
    worker = subprocess.Popen([sys.executable, str(SPEAKER)], stdin=subprocess.PIPE,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              start_new_session=True)  # outlives the hook's process group
    worker.stdin.write(text.encode("utf-8", errors="replace"))
    worker.stdin.close()


def handle(payload: dict) -> None:
    if payload.get("hook_event_name") != "Stop" or payload.get("agent_id"):
        return  # subagents stay silent
    message = payload.get("last_assistant_message")
    if message is None:
        log("error", detail="hook input has no last_assistant_message; update Claude Code")
        return
    text = spoken_line(message)
    if text:
        hand_off(text)


def main() -> int:
    try:
        handle(json.loads(sys.stdin.buffer.read()))
    except Exception as error:  # noqa: BLE001  a voice problem must never disturb the turn
        try:
            log("error", detail=f"stop hook failed: {type(error).__name__}")
        except OSError as broken:  # the state folder itself is unusable
            print(f"voice-stop-af: cannot write the log: {broken.strerror}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
