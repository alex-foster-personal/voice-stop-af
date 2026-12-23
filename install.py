#!/usr/bin/env python3
"""Add (or with --uninstall, remove) the Stop hook in Claude Code's settings.json.

The file is copied to a timestamped backup before it is changed.
"""
from __future__ import annotations

import argparse
import json
import shlex
import shutil
import sys
from datetime import datetime
from pathlib import Path

HOOK = Path(__file__).resolve().parent / "stop_hook.py"
COMMAND = f"python3 {shlex.quote(str(HOOK))}"


def set_hook(settings: dict, command: str, install: bool) -> dict:
    """A copy of settings with exactly one (install) or no (uninstall) entry for command."""
    result = json.loads(json.dumps(settings))
    hooks = result.setdefault("hooks", {})
    groups = []
    for group in hooks.get("Stop", []):
        kept = [h for h in group.get("hooks", []) if h.get("command") != command]
        if kept or not group.get("hooks"):
            groups.append({**group, "hooks": kept})
    if install:
        groups.append({"hooks": [{"type": "command", "command": command, "timeout": 10}]})
    if groups:
        hooks["Stop"] = groups
    else:
        hooks.pop("Stop", None)
    if not hooks:
        del result["hooks"]
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path, default=Path.home() / ".claude" / "settings.json")
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()
    path = args.settings.resolve()  # write through a symlinked settings file, keep the link
    try:
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        new = set_hook(old, COMMAND, not args.uninstall)
    except (ValueError, AttributeError, TypeError) as error:
        print(f"[ERROR] {path} is not a settings file this script understands: {error}", file=sys.stderr)
        return 1
    if new == old:
        print(f"nothing to change in {path}")
        return 0
    if path.exists():
        # Microseconds: two runs in the same second must not overwrite the first backup.
        backup = path.with_name(f"{path.name}.backup-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}")
        shutil.copy2(path, backup)
        print(f"backup: {backup}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(new, indent=2) + "\n", encoding="utf-8")
    print(f"{'removed' if args.uninstall else 'installed'} the Stop hook in {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
