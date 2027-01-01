#!/usr/bin/env python3
"""super-board-settings.py — merge into .claude/settings.json without losing anything.

    super-board-settings.py hooks <settings.json> <snippet.json> [...] [--skip-animation] [--dry-run]
    super-board-settings.py allow <settings.json> <rule> [<rule> ...]  [--dry-run]

`hooks` adds each hook command from the snippets once per event + matcher
(install.sh and onboard's protect-main step). `allow` adds permission rules to
`permissions.allow` once each (onboard's Permissions step, after the user
approved the printed diff). Both keep every existing key, back the file up
(`settings.json.bak-<ts>`) before writing, write atomically, and leave an
invalid settings.json untouched. `--dry-run` prints what would be added
(`+ <line>`) and writes nothing.

Exit: 0 ok (including "already present"), 2 settings.json invalid, 64 usage.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time


def load(path: str):
    if not os.path.exists(path):
        return {}
    try:
        data = json.load(open(path))
    except ValueError as e:
        print(f"    ✗ {path} is not valid JSON ({e}); left untouched — merge by hand", file=sys.stderr)
        sys.exit(2)
    if not isinstance(data, dict):
        print(f"    ✗ {path} is not a JSON object; left untouched", file=sys.stderr)
        sys.exit(2)
    return data


def save(path: str, data: dict) -> None:
    if os.path.exists(path):
        prefix = f"{os.path.basename(path)}.bak-{time.strftime('%Y%m%d%H%M%S')}-"
        with tempfile.NamedTemporaryFile(prefix=prefix, dir=os.path.dirname(path) or ".", delete=False) as backup_file:
            with open(path, "rb") as original:
                shutil.copyfileobj(original, backup_file)
        backup = backup_file.name
        print(f"    ✓ backup: {backup}")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=os.path.dirname(path) or ".", delete=False) as f:
        json.dump(data, f, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    if os.path.exists(path):
        shutil.copymode(path, f.name)
    os.replace(f.name, path)


def skip_animation(settings: dict, snippets: list[dict]) -> list[str]:
    """Filter the exact packaged command, including stale entries from an earlier install."""
    removed = []
    for snippet in snippets:
        for event, entries in snippet["hooks"].items():
            for entry in entries:
                commands = [hook for hook in entry["hooks"]
                            if hook["command"].endswith("/guard-animation.py")]
                if not commands:
                    continue
                entry["hooks"] = [hook for hook in entry["hooks"] if hook not in commands]
                active = settings.get("hooks", {}).get(event, [])
                for installed in active[:]:
                    if installed.get("matcher") != entry.get("matcher"):
                        continue
                    current = installed.get("hooks", [])
                    remaining = [hook for hook in current if hook not in commands]
                    if len(remaining) != len(current):
                        installed["hooks"] = remaining
                        if not remaining and set(installed) <= {"matcher", "hooks"}:
                            active.remove(installed)
                        removed.append(f"{event}: guard-animation.py")
            entries[:] = [entry for entry in entries if entry["hooks"]]
    return removed


def merge_hooks(settings: dict, snippets: list[dict]) -> list[str]:
    hooks = settings.setdefault("hooks", {})
    added = []
    for event, entries in [kv for s in snippets for kv in s["hooks"].items()]:
        current = hooks.setdefault(event, [])
        for entry in entries:
            matcher = entry.get("matcher")
            target = next((e for e in current if e.get("matcher") == matcher), None)
            if target is None:
                target = {"matcher": matcher} if matcher is not None else {}
                target["hooks"] = []
                current.append(target)
            have = {h.get("command") for e in current if e.get("matcher") == matcher
                    for h in e.get("hooks", [])}
            for h in entry["hooks"]:
                if h["command"] not in have:
                    target.setdefault("hooks", []).append(h)
                    have.add(h["command"])
                    added.append(f"{event} {matcher or '*'}: {h['command']}")
    return added


def merge_allow(settings: dict, rules: list[str]) -> list[str]:
    allow = settings.setdefault("permissions", {}).setdefault("allow", [])
    added = []
    for r in rules:
        if r not in allow:
            allow.append(r)
            added.append(r)
    return added


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    disable_animation = "--skip-animation" in argv
    args = [a for a in argv if a not in ("--dry-run", "--skip-animation")]
    if len(args) < 3 or args[0] not in ("hooks", "allow"):
        print(__doc__, file=sys.stderr)
        return 64
    verb, path, rest = args[0], args[1], args[2:]
    settings = load(path)
    removed = []
    if verb == "hooks":
        snippets = [json.load(open(p)) for p in rest]
        if disable_animation:
            removed = skip_animation(settings, snippets)
        added = merge_hooks(settings, snippets)
        noun = "hook command(s)"
    else:
        added = merge_allow(settings, rest)
        noun = "permission rule(s)"
    if not added and not removed:
        print("    ✓ already present — nothing to change")
        return 0
    if dry:
        for a in added:
            print(f"+ {a}")
        for r in removed:
            print(f"- {r}")
        return 0
    save(path, settings)
    print(f"    ✓ {len(added)} {noun} added")
    if removed:
        print(f"    ✓ {len(removed)} unavailable animation checks removed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
