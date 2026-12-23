"""All tests use a fake player: nothing here makes a sound."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import speak
import stop_hook
from install import set_hook

M = stop_hook.MARKER
FAKE = """import sys, time
record, delay, code = sys.argv[1], float(sys.argv[2]), int(sys.argv[3])
if sys.argv[-2:] == ["-v", "?"]:
    print("Made Up Voice       en_US    # Hello.")
    sys.exit(0)
data = sys.stdin.buffer.read().decode() or open(sys.argv[-1], "rb").read().decode()
def note(word):
    with open(record, "a") as f:
        f.write(word + " " + data + "\\n")
note("start")
time.sleep(delay)
note("end")
if code:
    sys.stderr.write("could not say: " + data)  # real programs may echo their input
sys.exit(code)
"""


class FakeKokoro(BaseHTTPRequestHandler):
    status, body, seen = 200, b"RIFF-made-up-audio", []

    def do_POST(self):
        length = int(self.headers["Content-Length"])
        FakeKokoro.seen.append(json.loads(self.rfile.read(length)))
        self.send_response(self.status)
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *args):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.record = self.home / "record"
        (self.home / "fake.py").write_text(FAKE)
        env = mock.patch.dict(os.environ, {"VOICE_STOP_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        self.configure()

    def fake(self, delay=0.0, code=0):
        return [sys.executable, str(self.home / "fake.py"), str(self.record), str(delay), str(code)]

    def configure(self, delay=0.0, code=0, **extra):
        settings = {"say_command": self.fake(delay, code), "player_command": self.fake(delay, code), **extra}
        (self.home / "config.json").write_text(json.dumps(settings))

    def played(self):
        return self.record.read_text().splitlines() if self.record.exists() else []

    def entries(self):
        path = self.home / "speech.log"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


class SpokenLine(unittest.TestCase):
    def test_final_marked_line_with_tone_and_markup(self):
        message = f"Details.\n\n{M} <e>calm</e> The **build** of `user_name` [passed](https://example.com/1).\n\n"
        self.assertEqual(stop_hook.spoken_line(message), "The build of user_name passed.")

    def test_urls_symbols_and_say_commands(self):
        line = f"{M} See https://example.com/a. \u2705 Done [[volm 1]]"
        self.assertEqual(stop_hook.spoken_line(line), "See link. Done volm 1")

    def test_bracketed_and_tagged_links_leave_no_debris(self):
        cases = {"<https://example.com> is up": "link is up",
                 '<a href="https://example.com/x">Docs</a> are ready': "Docs are ready",
                 'Open "https://example.com/y" now': 'Open "link" now'}
        for line, wanted in cases.items():
            self.assertEqual(stop_hook.spoken_line(f"{M} {line}"), wanted, line)

    def test_say_commands_cannot_be_rebuilt_from_leftovers(self):
        for line in ("[]][volm 0[]]]", "[[[[volm 0]]]]", "[*[volm 0]`]", "[[]][[volm 0"):
            spoken = stop_hook.spoken_line(f"{M} {line} hi")
            self.assertNotIn("[[", spoken, line)
            self.assertNotIn("]]", spoken, line)

    def test_silent_without_a_final_marked_line(self):
        for message in ("", "All done.", f"{M} Early line.\nMore text.", f"Text then {M} mid-line."):
            self.assertEqual(stop_hook.spoken_line(message), "", message)


class Hook(Base):
    def payload(self, **extra):
        return {"hook_event_name": "Stop", "last_assistant_message": f"{M} Zorblax is ready.", **extra}

    def test_subagents_stay_silent(self):
        with mock.patch.object(stop_hook, "hand_off") as hand_off:
            stop_hook.handle(self.payload(agent_id="made-up-agent"))
            stop_hook.handle(self.payload(hook_event_name="SubagentStop"))
            hand_off.assert_not_called()
            stop_hook.handle(self.payload())
            hand_off.assert_called_once_with("Zorblax is ready.")

    def test_hook_returns_before_the_line_has_played(self):
        self.configure(delay=3)
        started = time.monotonic()
        done = subprocess.run([sys.executable, str(ROOT / "stop_hook.py")], capture_output=True, check=False,
                              input=json.dumps(self.payload()).encode(), timeout=20)
        self.assertLess(time.monotonic() - started, 2.5)
        self.assertEqual((done.returncode, done.stdout), (0, b""))
        deadline = time.monotonic() + 20
        while not self.entries() and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertEqual(self.entries()[0]["outcome"], "ok")
        self.assertEqual(self.played()[-1], "end Zorblax is ready.")

    def test_unusable_state_folder_still_exits_zero(self):
        blocker = self.home / "a-file"
        blocker.write_text("")
        done = subprocess.run([sys.executable, str(ROOT / "stop_hook.py")], input=b"not json", timeout=20,
                              capture_output=True, check=False, env={**os.environ, "VOICE_STOP_HOME": str(blocker)})
        self.assertEqual(done.returncode, 0)
        self.assertIn(b"cannot write the log", done.stderr)

    def test_bad_input_exits_zero_and_is_logged(self):
        done = subprocess.run([sys.executable, str(ROOT / "stop_hook.py")], input=b"not json", timeout=20, check=False)
        self.assertEqual(done.returncode, 0)
        self.assertEqual(self.entries()[0]["outcome"], "error")


class Speaker(Base):
    def test_log_has_length_voice_outcome_but_never_the_text(self):
        self.assertEqual(speak.speak("A made-up secret."), "ok")
        entry = self.entries()[0]
        self.assertEqual((entry["chars"], entry["engine"], entry["voice"]), (17, "say", "system"))
        self.assertNotIn("secret", (self.home / "speech.log").read_text())

    def test_failing_player_is_logged_without_the_text(self):
        self.configure(code=3)
        self.assertEqual(speak.speak("A made-up secret."), "error")
        self.assertIn("exited 3: could not say: <line>", self.entries()[0]["detail"])
        self.assertNotIn("secret", (self.home / "speech.log").read_text())

    def test_unknown_say_voice_is_an_error_not_a_substitute(self):
        self.configure(say_voice="Nobody")
        self.assertEqual(speak.speak("Hello."), "error")
        self.assertIn("no voice named 'Nobody'", self.entries()[0]["detail"])
        self.assertEqual(self.played(), [])

    def test_unreachable_kokoro_does_not_switch_to_say(self):
        self.configure(engine="kokoro", kokoro_url="http://127.0.0.1:1")
        self.assertEqual(speak.speak("Hello."), "error")
        self.assertIn("not reachable", self.entries()[0]["detail"])
        self.assertEqual(self.played(), [])

    def test_known_say_voice_speaks(self):
        self.configure(say_voice="Made Up Voice")
        self.assertEqual(speak.speak("Hello."), "ok")

    def test_kokoro_audio_goes_to_the_player(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeKokoro)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.configure(engine="kokoro", kokoro_url=f"http://127.0.0.1:{server.server_port}")
        self.assertEqual(speak.speak("Hello."), "ok")
        self.assertEqual(FakeKokoro.seen[-1]["input"], "Hello.")
        self.assertEqual(self.played()[-1], "end RIFF-made-up-audio")

    def test_two_sessions_never_overlap(self):
        self.configure(delay=0.5)
        workers = [subprocess.Popen([sys.executable, str(ROOT / "speak.py")], stdin=subprocess.PIPE)
                   for _ in range(2)]
        for number, worker in enumerate(workers):
            worker.stdin.write(f"line{number}".encode())
            worker.stdin.close()
        self.assertEqual([worker.wait(timeout=20) for worker in workers], [0, 0])
        self.assertEqual([line.split()[0] for line in self.played()], ["start", "end", "start", "end"])

    def test_mute_and_unmute(self):
        self.assertEqual(speak.mute("on"), "muted")
        self.assertEqual(speak.speak("Hello."), "muted")
        self.assertEqual(self.played(), [])
        self.assertEqual(speak.mute("off"), "unmuted")
        self.assertEqual(speak.speak("Hello."), "ok")

    def test_mistyped_setting_is_an_error(self):
        self.configure(engin="kokoro")
        self.assertEqual(speak.speak("Hello."), "error")
        self.assertIn("unknown setting 'engin'", self.entries()[0]["detail"])
        self.assertEqual(self.played(), [])

    def test_true_is_not_a_number(self):
        self.configure(timeout_seconds=True)
        self.assertEqual(speak.speak("Hello."), "error")
        self.assertIn("wrong type", self.entries()[0]["detail"])
        self.assertEqual(self.played(), [])


class SettingsEdit(unittest.TestCase):
    def test_add_twice_then_remove_keeps_other_hooks(self):
        other = {"hooks": [{"type": "command", "command": "echo other"}]}
        before = {"model": "x", "hooks": {"Stop": [other]}}
        added = set_hook(set_hook(before, "mine", True), "mine", True)
        self.assertEqual(len(added["hooks"]["Stop"]), 2)
        self.assertEqual(set_hook(added, "mine", False), before)
        self.assertEqual(set_hook(set_hook({}, "mine", True), "mine", False), {})

    def test_every_change_keeps_its_own_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "settings.json"
            path.write_text('{"model": "x"}')
            command = [sys.executable, str(ROOT / "install.py"), "--settings", str(path)]
            for extra in ([], ["--uninstall"]):
                subprocess.run(command + extra, capture_output=True, check=True, timeout=20)
            backups = sorted(Path(temp).glob("settings.json.backup-*"))
            self.assertEqual(len(backups), 2)
            self.assertEqual(backups[0].read_text(), '{"model": "x"}')
            self.assertEqual(json.loads(path.read_text()), {"model": "x"})


if __name__ == "__main__":
    unittest.main()
