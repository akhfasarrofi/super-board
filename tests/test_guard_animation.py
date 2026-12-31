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


if __name__ == "__main__":
    unittest.main()
