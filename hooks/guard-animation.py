#!/usr/bin/env python3
"""Require Emil's design skill before changing web motion through Claude's file tools."""

import json
import re
import sys
from pathlib import Path

SKILL = "emil-design-eng"
WEB_FILES = {".css", ".scss", ".sass", ".less", ".html", ".js", ".jsx",
             ".ts", ".tsx", ".mjs", ".vue", ".svelte", ".astro"}
MOTION = re.compile(
    r"@(?:-\w+-)?keyframes\s+[^\s{]+\s*\{(?:[^{}]|\{[^{}]*\})*\}"
    r"|@media\s*\([^)]*prefers-reduced-motion[^)]*\)"
    r"|(?<![\w-])(?:-\w+-)?(?:animation|transition)(?:-[\w-]+)?\s*:\s*[^;}\n]+"
    r"|\b(?:animation(?:Name|Duration|TimingFunction)?|transition(?:Duration|TimingFunction)?|"
    r"animate|layoutId|whileHover|whileTap|whileInView)\s*=\s*\{(?:[^{}]|\{[^{}]*\})*\}"
    r"|(?:\.animate|\brequestAnimationFrame|\bgsap\.(?:to|from|fromTo|timeline))"
    r"\s*\((?:[^()]|\([^()]*\))*\)"
)
CLASSES = re.compile(r"""\bclass(?:Name)?\s*=\s*\{?\s*(["'\x60])([^"'\x60]*)\1""")
MOTION_CLASS = re.compile(r"(?:[\w-]+:)*(?:animate-[\w-]+|transition(?:-[\w-]+)?|motion-(?:safe|reduce):[\w:-]+)")
MOTION_MODIFIER = re.compile(r"(?:[\w-]+:)*(?:duration|delay|ease)-[\w-]+")


def motion(text):
    text = re.sub(r"/\*.*?\*/|^\s*//[^\n]*", "", text, flags=re.S | re.M)
    declarations = [re.sub(r"\s+", "", match.group()) for match in MOTION.finditer(text)]
    classes = []
    for _, value in CLASSES.findall(text):
        names = value.split()
        if any(MOTION_CLASS.fullmatch(name) for name in names):
            classes.extend(name for name in names
                           if MOTION_CLASS.fullmatch(name) or MOTION_MODIFIER.fullmatch(name))
    return declarations, classes


def edits_motion(payload):
    tool_input = payload["tool_input"]
    path = Path(payload["cwd"]) / tool_input["file_path"]
    if path.suffix.lower() not in WEB_FILES:
        return False

    try:
        before = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        before = ""
    if payload["tool_name"] == "Write":
        after = tool_input["content"]
    else:
        after = before
        for edit in tool_input.get("edits", [tool_input]):
            count = -1 if edit.get("replace_all") else 1
            after = after.replace(edit["old_string"], edit["new_string"], count)
    return motion(before) != motion(after)


def marker(payload):
    # Claude keeps one directory per session alongside its JSONL transcript.
    # Sibling agents share that directory but do not share loaded instructions.
    agent = payload.get("agent_id") or "main"
    if not re.fullmatch(r"[\w-]+", agent):
        raise ValueError("Invalid Claude agent ID")
    return Path(payload["transcript_path"]).with_suffix("") / "super-board" / f"{SKILL}-{agent}"


def main():
    try:
        payload = json.load(sys.stdin)
        if payload["hook_event_name"] == "PostToolUse":
            if (payload["tool_input"].get("skill") == SKILL
                    and payload["tool_response"].get("success") is True):
                used = marker(payload)
                used.parent.mkdir(parents=True, exist_ok=True)
                used.touch()
        elif edits_motion(payload) and not marker(payload).is_file():
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": f"Invoke {SKILL} with the Skill tool before editing animation.",
            }}))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # A malformed hook event must not interrupt unrelated work.
        pass


if __name__ == "__main__":
    main()
