#!/usr/bin/env python3
"""Require Emil's design skill before changing web motion through Claude's file tools."""

import json
import os
import re
import sys
from pathlib import Path

SKILL = "emil-design-eng"
STYLESHEETS = {".css", ".scss", ".sass", ".less"}
WEB_FILES = STYLESHEETS | {".html", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".vue", ".svelte", ".astro"}
STYLE_BLOCK = re.compile(r"<style\b[^>]*>(.*?)</style\s*>", re.S | re.I)
CSS_MOTION = re.compile(
    r"@(?:-\w+-)?keyframes\s+[^\s{]+\s*\{(?:[^{}]|\{[^{}]*\})*\}"
    r"|@media\s*\([^)]*prefers-reduced-motion[^)]*\)"
    r"|(?<![\w-])(?:-\w+-)?(?:animation|transition)(?:-[\w-]+)?\s*:\s*[^;}]+"
)
SASS_MOTION = re.compile(r"^\s*(?:-\w+-)?(?:animation|transition)(?:-[\w-]+)?\s*:[^\n]+", re.M)
JS_MOTION = re.compile(
    r"(?:\.animate|\bgsap\.(?:to|from|fromTo|timeline))"
    r"\s*\((?:[^()]|\([^()]*\))*\)"
)
STRING = r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\x60(?:\\.|[^\x60\\])*\x60)"""
QUOTED = re.compile(STRING)
STYLE_TEMPLATE = re.compile(
    r"\b(?:css|createGlobalStyle|styled(?:\.\w+|\s*\((?:[^()]|\([^()]*\))*\)))"
    r"\s*(?:<(?:[^<>]|<[^<>]*>)*>\s*)?(\x60(?:\\.|[^\x60\\])*\x60)"
)
JSX_TOKENS = re.compile(STRING + r"|[{}>]")
ATTRS = re.compile(r"(?<![\w-])((?:v-bind:|:)?class(?:Name)?|style|sx|css)\s*=\s*")
OBJECT_BINDING = re.compile(r"\b(?:const|let|var)\s+([\w$]+)(?:\s*:\s*[^=;\n]+)?\s*=\s*(?=\{)")
MOTION_TAG = re.compile(r"<(?:motion|m)\.[\w-]+\b")
MOTION_PROP = re.compile(r"\b(initial|animate|exit|variants|transition|layoutId|while\w+)\s*=\s*")
STYLE_PROP = re.compile(
    r"\b((?:animation|transition)(?:[A-Z]\w*)?)\s*:\s*(" + STRING + r"|[^,}\n]+)"
)
APPLY = re.compile(r"@apply\s+([^;}]+)")
VARIANT = r"(?:[\w-]+:)*"
UTILITY_VALUE = r"(?:[\w-]+|\[[^\s]+\])"
MOTION_CLASS = re.compile(VARIANT + r"(?:animate-" + UTILITY_VALUE
    + r"|transition(?:-(?:none|all|colors|opacity|shadow|transform|normal|discrete|\[[^\s]+\]))?)")
MOTION_MODIFIER = re.compile(VARIANT + r"(?:duration|delay|ease)-" + UTILITY_VALUE)


def jsx_value_end(text, start, in_tag=False):
    """Find the end of a JSX expression or opening tag, ignoring quoted delimiters."""
    depth = 0
    for token in JSX_TOKENS.finditer(text, start):
        value = token.group()
        if value == "{":
            depth += 1
        elif value == "}":
            depth -= 1
            if not in_tag and depth == 0:
                return token.end()
        elif in_tag and value == ">" and depth == 0:
            return token.end()
    return start


def attribute(text, start):
    quoted = QUOTED.match(text, start)
    if quoted:
        return quoted.group()[1:-1]
    if text[start:start + 1] == "{":
        end = jsx_value_end(text, start)
        if end > start:
            return text[start + 1:end - 1]
    return ""


def motion_classes(values):
    names = " ".join(values).split()
    if any(MOTION_CLASS.fullmatch(name) for name in names):
        return [name for name in names if MOTION_CLASS.fullmatch(name) or MOTION_MODIFIER.fullmatch(name)]
    return []


def motion(text, suffix):
    text = re.sub(r"/\*.*?\*/|^\s*//[^\n]*", "", text, flags=re.S | re.M)
    styles = [text] if suffix in STYLESHEETS else STYLE_BLOCK.findall(text)
    declarations = []
    classes = []
    if suffix not in STYLESHEETS:
        declarations.extend(JS_MOTION.findall(text))
        styles.extend(value[1:-1] for value in STYLE_TEMPLATE.findall(text))
        style_references = set()
        for attr in ATTRS.finditer(text):
            value = attribute(text, attr.end())
            if attr[1] in {"style", "sx", "css"}:
                if text[attr.end():attr.end() + 1] == "{":
                    declarations.extend(name + ":" + val for name, val in STYLE_PROP.findall(value))
                    if re.fullmatch(r"[\w$]+", value.strip()):
                        style_references.add(value.strip())
                elif attr[1] == "style":
                    styles.append(value)
            else:
                if ":" in attr[1] or text[attr.end():attr.end() + 1] == "{":
                    values = [part[1:-1] for part in QUOTED.findall(value)]
                else:
                    values = [value]
                classes.extend(motion_classes(values))
        for binding in OBJECT_BINDING.finditer(text):
            if binding[1] in style_references:
                value = attribute(text, binding.end())
                declarations.extend(name + ":" + val for name, val in STYLE_PROP.findall(value))
        for tag in MOTION_TAG.finditer(text):
            props = text[tag.end():jsx_value_end(text, tag.end(), in_tag=True)]
            for prop in MOTION_PROP.finditer(props):
                declarations.append(prop[1] + "=" + attribute(props, prop.end()))
    for style in styles:
        declarations.extend((SASS_MOTION if suffix == ".sass" else CSS_MOTION).findall(style))
        for rule in APPLY.findall(style):
            classes.extend(motion_classes([rule]))
    return [re.sub(r"\s+", "", value) for value in declarations], classes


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
    return motion(before, path.suffix.lower()) != motion(after, path.suffix.lower())


def marker(payload):
    # Claude keeps one directory per session alongside its JSONL transcript.
    # Sibling agents share that directory but do not share loaded instructions.
    agent = payload.get("agent_id") or "main"
    if not re.fullmatch(r"[\w-]+", agent):
        raise ValueError("Invalid Claude agent ID")
    return Path(payload["transcript_path"]).with_suffix("") / "super-board" / f"{SKILL}-{agent}"


def skill_available(root):
    path = Path(root) / ".claude" / "skills" / SKILL / "SKILL.md"
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return False
    frontmatter = re.match(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", text, re.S)
    if not frontmatter or not text[frontmatter.end():].strip():
        return False
    name = re.search(r"^name:[ \t]*(.*)$", frontmatter[1], re.M)
    disabled = re.search(r"^disable-model-invocation:[ \t]*['\"]?true\b", frontmatter[1], re.M | re.I)
    return (name is None or name[1].split("#", 1)[0].strip().strip("'\"") == SKILL) and not disabled


def main():
    try:
        payload = json.load(sys.stdin)
        if payload["hook_event_name"] == "PostToolUse":
            if (payload["tool_input"].get("skill") == SKILL
                    and payload["tool_response"].get("success") is True):
                used = marker(payload)
                used.parent.mkdir(parents=True, exist_ok=True)
                used.touch()
        elif (skill_available(os.environ.get("CLAUDE_PROJECT_DIR") or payload["cwd"])
              and edits_motion(payload) and not marker(payload).is_file()):
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": f"Invoke {SKILL} with the Skill tool before editing animation.",
            }}))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # A malformed hook event must not interrupt unrelated work.
        pass


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--skill-available":
        sys.exit(0 if skill_available(sys.argv[2]) else 1)
    main()
