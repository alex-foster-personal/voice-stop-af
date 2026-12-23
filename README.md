# voice-stop-af

A Claude Code Stop hook that speaks one short line aloud when a turn ends, using voices that run on your Mac, free of charge. It is for people who run Claude Code and want to hear how a turn went without watching the terminal.

Started Wed 1 Jul 2026 as a private tool. This public copy was cleaned up and published, with a fresh history, on Wed 23 Dec 2026.

![A Claude Code reply ends with a marked line; the hook passes only that line to the voice, here a stand-in that writes it down, and the log records that it spoke or was muted but not the words.](docs/demo.svg)

## Requirements

- macOS for the default voices (`say` and `afplay` come with it).
- `python3` 3.9 or newer. No Python packages needed.
- A Claude Code version that passes `last_assistant_message` to Stop hooks.
- For the optional Kokoro voice: an Apple silicon Mac, [uv](https://docs.astral.sh/uv/) and about 900 MB of disk.

## Install

Clone or copy this folder somewhere permanent. Then either paste this into `~/.claude/settings.json`, with your own path, in single quotes if it contains spaces (if you already have a `Stop` list, add the inner object to it):

```json
{
  "hooks": {
    "Stop": [
      { "hooks": [ { "type": "command", "command": "python3 /path/to/voice-stop-af/stop_hook.py", "timeout": 10 } ] }
    ]
  }
}
```

or run `python3 install.py`, which copies `settings.json` to a timestamped backup and then adds the same entry (`--settings PATH` picks another file).

Finally, paste the paragraph in [examples/CLAUDE.md.example](examples/CLAUDE.md.example) into your `CLAUDE.md` so the agent ends its replies with a spoken line.

## Use

The hook speaks only when the **last non-empty line** of the reply starts with the loudspeaker emoji (U+1F50A):

```text
The retry logic is in place and the tests pass.

🔊 <e>calm</e> Retries are in, and all tests pass.
```

That speaks "Retries are in, and all tests pass." No such line means silence. Markdown, HTML tags and emoji are stripped, and URLs are read as "link". Subagent turns are silent.

From a terminal, in this folder:

```sh
echo "This is a test line." | python3 speak.py   # speak something now
python3 speak.py mute on                          # silence
python3 speak.py mute off
python3 speak.py mute status
tail ~/.voice-stop-af/speech.log                  # what happened
```

The log holds one JSON line per event with the time, outcome, length in characters, engine and voice, plus a reason on failure. It does not record the spoken text. The error output of a failing speech program is logged with the whole line blanked out; a custom program that prints only part of the line would get that part into the log.

## Settings

Optional file `~/.voice-stop-af/config.json`. Include only what you want to change. A misspelled setting is an error in the log.

| Setting | Default | Meaning |
| --- | --- | --- |
| `engine` | `"say"` | `"say"` or `"kokoro"` |
| `say_voice` | `""` | A name from `say -v '?'`; empty uses the system voice |
| `say_command` | `["/usr/bin/say"]` | Program that reads the line on standard input |
| `kokoro_url` | `"http://127.0.0.1:8880"` | Where the Kokoro server listens |
| `kokoro_voice` | `"af_heart"` | An English voice from `/v1/audio/voices` |
| `kokoro_speed` | `1.0` | 0.25 to 4.0 |
| `player_command` | `["/usr/bin/afplay"]` | Plays the WAV file Kokoro returns (path added as last argument) |
| `timeout_seconds` | `120` | A line still playing after this is stopped |

The environment variable `VOICE_STOP_HOME` moves the whole folder (settings, log, mute flag and queue). Set it for both Claude Code and your terminal, or for neither.

## The Kokoro voice (better, optional)

```sh
cd kokoro
uv sync --frozen                    # install the pinned packages into kokoro/.venv
uv run python download_model.py     # fetch the model and English voices into kokoro/model
uv run python server.py             # leave this running; --port and --model-dir are options
```

Then set `{"engine": "kokoro"}` in `config.json`. The server listens on 127.0.0.1 only. If it is down or fails, the line is not spoken and the log says why; the hook does not switch to `say` for you.

## How it works

`stop_hook.py` reads the reply from the hook input, picks out the marked line, hands it to `speak.py` in a detached process and returns. `speak.py` takes a file lock, so lines from several sessions play one after another, checks the mute flag, then runs the chosen engine.

## Test

```sh
python3 -m unittest discover -s tests
```

The tests replace `say` and `afplay` with a fake program, so they make no sound. They do not cover the Kokoro model or server.

## Uninstall

```sh
python3 install.py --uninstall    # or delete the Stop entry from settings.json by hand
rm -rf ~/.voice-stop-af
```

Stop the Kokoro server with Ctrl-C, delete this folder, and remove the paragraph from your `CLAUDE.md`.

## Known gaps

- The Kokoro server needs Apple silicon (it runs on MLX).
- Nothing starts the Kokoro server for you. After a reboot, start it again.
- The `<e>tone</e>` tag is accepted and removed, but neither engine can act on it.
- Queued lines are not guaranteed to play in the order they arrived, and a newer line does not replace an older one still waiting.
- `mute on` silences waiting and future lines, not the one already playing.
- The hook cuts lines at 1000 characters.
- English only for Kokoro.
- You hear lines on the machine where Claude Code runs. Nothing is forwarded from a remote machine.
- It does not check whether you are in a call or playing music.
- The log is never rotated.

## Licence

Apache-2.0, see [LICENSE](LICENSE). The model and the packages the Kokoro server installs have their own licences, listed in [NOTICE](NOTICE). Some are GPL or LGPL.
