import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


HOOK = Path(__file__).resolve().parents[1] / "hooks" / "guard-animation.py"


class AnimationGuardTests(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        self.session = {"cwd": str(self.root), "transcript_path": str(self.root / "session.jsonl")}
        self.skill = self.root / ".claude/skills/emil-design-eng/SKILL.md"
        self.skill.parent.mkdir(parents=True)
        self.skill.write_text("---\nname: emil-design-eng\n---\nDesign notes.\n")

    def call(self, event, name, tool_input, **fields):
        payload = {**self.session, "hook_event_name": event, "tool_name": name,
                   "tool_input": tool_input, **fields}
        result = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload),
                                text=True, capture_output=True, check=True)
        return json.loads(result.stdout)["hookSpecificOutput"] if result.stdout else None

    def write(self, content, **fields):
        return self.call("PreToolUse", "Write", {"file_path": "chip.css", "content": content}, **fields)

    def use_skill(self, skill, success=True, **fields):
        self.call("PostToolUse", "Skill", {"skill": skill}, tool_response={"success": success}, **fields)

    def test_only_successful_design_skill_unlocks_motion_in_that_session(self):
        motion = ".chip { transition: opacity 150ms ease-out; }"
        self.assertIsNone(self.write(".chip { color: blue; }"))
        self.use_skill("animation-vocabulary")
        self.use_skill("emil-design-eng", success=False)
        denied = self.write(motion)
        self.assertEqual(denied["permissionDecision"], "deny")
        self.assertIn("emil-design-eng", denied["permissionDecisionReason"])
        self.use_skill("emil-design-eng")
        self.assertIsNone(self.write(motion))
        self.assertEqual(self.write(motion, transcript_path=str(self.root / "other.jsonl"))
                         ["permissionDecision"], "deny")
        self.assertEqual(self.write(motion, agent_id="build-a")["permissionDecision"], "deny")
        self.use_skill("emil-design-eng", agent_id="build-a")
        self.assertIsNone(self.write(motion, agent_id="build-a"))
        self.assertEqual(self.write(motion, agent_id="build-b")["permissionDecision"], "deny")

    def test_edit_checks_changed_motion_even_when_input_only_contains_a_value(self):
        (self.root / "chip.css").write_text(".chip { color: blue; transition: opacity 150ms; }")
        edit = {"file_path": "chip.css"}
        self.assertIsNone(self.call("PreToolUse", "Edit", {**edit, "old_string": "blue", "new_string": "red"}))
        denied = self.call("PreToolUse", "Edit", {**edit, "old_string": "150ms", "new_string": "200ms"})
        self.assertEqual(denied["permissionDecision"], "deny")

    def test_multiedit_detects_motion_removal(self):
        (self.root / "chip.css").write_text("@keyframes fade { to { opacity: 0; } }")
        denied = self.call("PreToolUse", "MultiEdit", {
            "file_path": "chip.css", "edits": [{"old_string": "opacity: 0;", "new_string": "opacity: 1;"}],
        })
        self.assertEqual(denied["permissionDecision"], "deny")

    def test_tailwind_duration_change_counts_as_motion(self):
        (self.root / "chip.tsx").write_text('<div className="transition-opacity duration-150" />')
        denied = self.call("PreToolUse", "Edit", {
            "file_path": "chip.tsx", "old_string": "duration-150", "new_string": "duration-200",
        })
        self.assertEqual(denied["permissionDecision"], "deny")

    def test_hook_stands_down_if_skill_is_removed_or_disabled(self):
        self.skill.write_text("---\nname: emil-design-eng\ndisable-model-invocation: true\n---\nNotes.\n")
        motion = ".chip { transition: opacity 150ms; }"
        self.assertIsNone(self.write(motion))
        self.skill.unlink()
        self.assertIsNone(self.write(motion))

    def test_review_motion_patterns_require_the_skill(self):
        cases = [
            ("chip.css", ".chip { transition:\n opacity 100ms,\n transform 150ms;\n}", "150ms", "200ms"),
            ("chip.tsx", '<div className={cn("transition duration-150", x)} />', "duration-150", "duration-200"),
            ("chip.css", ".chip { @apply transition duration-150; }", "duration-150", "duration-200"),
            ("chip.tsx", "<div style={{ transitionDuration: '150ms', color: 'red' }} />", "150ms", "200ms"),
            ("chip.tsx", "<motion.div initial={{ opacity: 0 }} />", "opacity: 0", "opacity: 1"),
            ("chip.tsx", "<motion.div variants={{ hidden: { opacity: 0 } }} />", "opacity: 0", "opacity: 1"),
            ("chip.vue", """<div :class="{ 'animate-spin': on }" />""", "animate-spin", "animate-bounce"),
            ("chip.vue", "<style>.chip { transition:\n opacity 150ms,\n transform 200ms; }</style>", "200ms", "250ms"),
            ("chip.tsx", "const Chip = styled.div\x60transition: opacity 150ms;\x60", "150ms", "200ms"),
            ("chip.tsx", "const s = { transition: 'opacity 150ms' }; <div style={s} />", "150ms", "200ms"),
            ("chip.tsx", "<Box sx={{ '&:hover': { transition: 'opacity 150ms' } }} />", "150ms", "200ms"),
            ("chip.tsx", "<div css={{ transition: 'opacity 150ms' }} />", "150ms", "200ms"),
            ("chip.tsx", "const Chip = styled(Box)\x60transition: opacity 150ms;\x60", "150ms", "200ms"),
            ("chip.tsx", "const Chip = styled.div<P>\x60transition: opacity 150ms;\x60", "150ms", "200ms"),
            ("chip.tsx", "const Global = createGlobalStyle\x60.box { transition: opacity 150ms; }\x60", "150ms", "200ms"),
        ]
        for path, original, old, new in cases:
            with self.subTest(original=original):
                result = self.edit(path, original, old, new)
                self.assertEqual((result or {}).get("permissionDecision"), "deny")

    def test_review_non_motion_edits_are_allowed(self):
        cases = [
            ("state.ts", "const state = { transition: 'idle' };", "'idle'", "'done'"),
            ("state.ts", "type State = { transition: string };", "string", "number"),
            ("chip.tsx", '<div className="transition-banner" />', "transition-banner", "transition-panel"),
            ("chip.ts", "requestAnimationFrame(() => a.focus());", "a.focus", "b.focus"),
            ("chip.tsx", "<div style={{ transitionDuration: '150ms', color: 'red' }} />", "red", "blue"),
            ("chip.sass", ".chip\n  transition: opacity 150ms\n  color: red\n", "red", "blue"),
            ("chip.tsx", "const s = { transition: 'opacity 150ms', color: 'red' }; <Box sx={s} />", "red", "blue"),
            ("chip.tsx", "<Box css={{ transition: 'opacity 150ms', color: 'red' }} />", "red", "blue"),
        ]
        for path, original, old, new in cases:
            with self.subTest(original=original):
                self.assertIsNone(self.edit(path, original, old, new))

    def edit(self, path, original, old, new):
        (self.root / path).write_text(original)
        return self.call("PreToolUse", "Edit", {"file_path": path, "old_string": old, "new_string": new})


if __name__ == "__main__":
    unittest.main()
