# Notes for coding agents

Files: `stop_hook.py` (hook), `speak.py` (queue, mute, engines), `common.py` (settings, log),
`install.py` (settings.json editor), `kokoro/` (optional local server).

- Test: `python3 -m unittest discover -s tests`. Standard library only outside `kokoro/`.
- Never make sound in tests. Set both `say_command` and `player_command` to a fake.
- Never run `install.py` against a real settings file while developing.
- The log must never contain spoken text.
- The hook must exit 0 and return quickly. A failing engine is logged, never swapped for another.
