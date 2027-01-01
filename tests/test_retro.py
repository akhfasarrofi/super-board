#!/usr/bin/env python3
"""Exercise the installed retro command with PR #12 and issue #3."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HEAD = "a" * 40
GH = """#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
log = Path('gh.log')
with log.open('a') as out:
    out.write(json.dumps(args) + '\\n')
comments = Path('pr-comments.json')
if args == ['api', 'repos/x/y/issues/12/comments', '--paginate', '--slurp']:
    print('[' + comments.read_text() + ']')
elif args[:3] == ['pr', 'view', '12']:
    print(json.dumps(dict(number=12, state=os.environ.get('PR_STATE', 'OPEN'),
                          isDraft=False, baseRefName='main',
                          headRefOid=os.environ.get('PR_HEAD', 'a' * 40))))
elif args == ['api', 'user']:
    print('{"id":101,"login":"tester"}')
elif args[:3] in (['api', '--method', 'POST'], ['api', '--method', 'PATCH']):
    expected = 'repos/x/y/issues/12/comments' if args[2] == 'POST' else 'repos/x/y/issues/comments/5'
    assert args == ['api', '--method', args[2], expected, '--input', '-'], args
    result = dict(id=5, user={'id': 101, 'login': 'tester'}, created_at='now', updated_at='now',
                  html_url='https://github.com/x/y/pull/12#issuecomment-5', **json.load(sys.stdin))
    rows = [row for row in json.loads(comments.read_text()) if row["id"] != result["id"]]
    comments.write_text(json.dumps(rows + [result]))
    if os.environ.get('LOSE_RESPONSE'):
        sys.exit(1)
    print(json.dumps(result))
else:
    raise AssertionError(args)
"""


class RetroTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        subprocess.run(["git", "init", "-q", self.root], check=True)
        gh = self.root / "gh"
        gh.write_text(GH)
        gh.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}",
                        SB_GITHUB_HALT_FILE=str(self.root / "halt.json"))
        self.config = self.root / "config.json"
        self.configure()
        self.body = self.root / "retro.md"
        self.body.write_text("No changes suggested.")
        self.comments = self.root / "pr-comments.json"
        self.comments.write_text("[]")
        (self.root / "issue-3-comments.json").write_text(
            json.dumps([{"body": f"<!-- super-board:retro head={HEAD} -->\nOld issue report."}])
        )

    def configure(self, **extra):
        self.config.write_text(json.dumps(dict(repo={"remote": "https://github.com/x/y", "path": str(self.root)},
                                               **extra)))

    def command(self, *flags):
        return ["python3", str(ROOT / "scripts/super-board-retro.py"), "--config", str(self.config),
                "--pr", "12", "--expect-head", HEAD, "--body-file", str(self.body), *flags]

    def run_retro(self, *flags, **env):
        return subprocess.run(self.command(*flags), env=dict(self.env, **env), cwd=self.root,
                              capture_output=True, text=True)

    def test_auto_targets_reviewed_pr_and_reuses_report(self):
        result = self.run_retro()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("/pull/12#issuecomment-5", result.stdout)
        self.assertTrue((self.root / ".claude/super-board/retro-locks").is_dir())
        self.assertFalse((self.root / ".git/super-board-retro").exists())
        self.assertIn(f"head={HEAD}", json.loads(self.comments.read_text())[0]["body"])
        self.assertEqual(self.run_retro().stdout.strip(), "unchanged")
        log = (self.root / "gh.log").read_text()
        self.assertEqual(log.count('"POST"'), 1)
        self.assertNotIn("/issues/3/", log)

    def test_manual_skips_auto_and_updates_in_place(self):
        self.configure(retro="manual")
        self.assertEqual(self.run_retro().stdout.strip(), "skipped")
        self.assertFalse((self.root / "gh.log").exists())
        self.assertEqual(self.run_retro("--manual").returncode, 0)
        self.body.write_text("Add one test based on the latest reviewed evidence.")
        self.assertEqual(self.run_retro("--manual").returncode, 0)
        self.assertEqual(self.run_retro("--manual").stdout.strip(), "unchanged")
        log = (self.root / "gh.log").read_text()
        self.assertEqual(log.count('"POST"'), 1)
        self.assertEqual(log.count('"PATCH"'), 1)

    def test_foreign_markers_do_not_count_and_are_preserved(self):
        foreign = [{"id": n, "user": {"id": n, "login": "someone"},
                    "body": f"<!-- super-board:retro head={HEAD} -->\nForeign report.",
                    "created_at": "now", "updated_at": "now"} for n in (10, 11)]
        self.comments.write_text(json.dumps(foreign))
        result = self.run_retro()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("/pull/12#issuecomment-5", result.stdout)
        self.assertEqual(self.run_retro().stdout.strip(), "unchanged")
        self.body.write_text("Refresh my own report.")
        self.assertEqual(self.run_retro("--manual").returncode, 0)
        rows = json.loads(self.comments.read_text())
        self.assertEqual(rows[:-1], foreign)
        self.assertTrue(rows[-1]["body"].endswith("Refresh my own report."))

    def test_lock_state_does_not_dirty_checkout(self):
        subprocess.run(["git", "add", "."], cwd=self.root, check=True)
        self.assertEqual(self.run_retro().returncode, 0)
        paths = subprocess.check_output(["git", "ls-files", "--others", "--exclude-standard"],
                                        cwd=self.root, text=True).splitlines()
        self.assertNotIn(".claude/super-board/retro-locks/x+y+12.lock", paths)

    def test_changed_head_fails_before_write(self):
        self.assertEqual(self.run_retro(PR_HEAD="b" * 40).returncode, 6)
        self.assertEqual(json.loads(self.comments.read_text()), [])

    def test_confirmed_merge_can_publish(self):
        self.assertEqual(self.run_retro(PR_STATE="MERGED").returncode, 0)

    def test_unknown_write_is_not_replayed(self):
        self.assertEqual(self.run_retro(LOSE_RESPONSE="1").returncode, 79)
        self.assertEqual(self.run_retro().returncode, 79)
        self.assertEqual((self.root / "gh.log").read_text().count('"POST"'), 1)

    def test_concurrent_retries_share_a_lock(self):
        commands = [subprocess.Popen(self.command(), env=self.env, cwd=self.root,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        for process in commands:
            _, stderr = process.communicate(timeout=15)
            self.assertEqual(process.returncode, 0, stderr)
        self.assertEqual((self.root / "gh.log").read_text().count('"POST"'), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
