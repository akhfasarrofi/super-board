"""Safety and readiness checks for the pinned full-stop lane."""
import contextlib
import importlib.machinery
import importlib.util
import io
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
WATCHER = ROOT / "skills" / "babysit-pr" / "scripts" / "pr-wait"
loader = importlib.machinery.SourceFileLoader("pr_wait", str(WATCHER))
spec = importlib.util.spec_from_loader(loader.name, loader)
watch = importlib.util.module_from_spec(spec)
loader.exec_module(watch)
HEAD = "a" * 40


class FullStopWatcherTests(unittest.TestCase):
    def setUp(self):
        self.pr = dict(
            state="OPEN", url="https://github.com/test/test/pull/1", headRefOid=HEAD,
            isDraft=False, title="Fix", autoMergeRequest=None, mergeQueueEntry=None,
            reviewDecision=None, reviewThreads={"nodes": [], "pageInfo": {"hasPreviousPage": False}},
            baseRefName="staging", baseRef={"target": {"oid": "b" * 40}},
            mergeable="MERGEABLE", mergeStateStatus="CLEAN", viewer="test",
            author={"login": "test"}, comments={"nodes": []}, reviews={"nodes": []},
        )
        with patch.object(watch.Watcher, "load", return_value=None):
            self.watcher = watch.Watcher("test/test", 1, "ready", 5, HEAD, "staging")
        self.watcher.fetch_pr = Mock(return_value=self.pr)
        self.watcher.fetch_checks = Mock(return_value={})
        self.watcher.save = Mock()
        self.watcher.required = set()

    def expect_exit(self, code, polls=1):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as result:
            for _ in range(polls):
                self.watcher.poll()
        self.assertEqual(result.exception.code, code)
        return output.getvalue()

    def test_ready_without_review_bots_or_ci(self):
        with patch.object(watch, "gh", return_value=SimpleNamespace(stdout="0")) as compare:
            self.assertIn(f"ready for human merge on {HEAD}", self.expect_exit(0, polls=2))
        self.assertIn(f"compare/{'b' * 40}...{HEAD}", compare.call_args.args[0][1])

    def test_required_checks_cannot_be_missing(self):
        self.watcher.required = {"CI"}
        self.watcher.poll()
        self.watcher.poll()
        self.watcher.fetch_checks.return_value = {"CI": {"bucket": "fail", "link": "/checks/1"}}
        self.assertIn("required check failed", self.expect_exit(1))

    def test_unstable_with_advisory_checks_is_ready(self):
        for advisory in ("CodeRabbit", "optional scan"):
            for bucket in ("pending", "fail"):
                with self.subTest(advisory=advisory, bucket=bucket):
                    self.pr["mergeStateStatus"] = "UNSTABLE"
                    self.watcher.prev_snapshot = None
                    self.watcher.required = {"CI"}
                    self.watcher.fetch_checks.return_value = {
                        "CI": {"bucket": "pass", "link": "/ci"},
                        advisory: {"bucket": bucket, "description": "", "link": "/advisory"},
                    }
                    with patch.object(watch, "gh", return_value=SimpleNamespace(stdout="0")):
                        self.assertIn("ready for human merge", self.expect_exit(0, polls=2))

    def test_unstable_keeps_required_and_gating_bot_checks(self):
        self.pr["mergeStateStatus"] = "UNSTABLE"
        self.watcher.required = {"CI", "CodeRabbit"}
        checks = {"CI": {"bucket": "pass", "link": "/ci"},
                  "CodeRabbit": {"bucket": "pending", "description": "", "link": "/rabbit"},
                  "optional scan": {"bucket": "fail", "link": "/advisory"}}
        self.watcher.fetch_checks.return_value = checks
        self.watcher.poll()
        self.watcher.poll()
        checks["CodeRabbit"]["bucket"] = "fail"
        self.assertIn("required check failed: CodeRabbit", self.expect_exit(1))
        checks["CodeRabbit"]["bucket"] = "pass"
        checks["Greptile"] = {"bucket": "pending", "link": "/review"}
        self.watcher.poll()
        self.watcher.poll()
        checks["Greptile"]["bucket"] = "fail"
        self.assertIn("greptile check failed", self.expect_exit(1))

    def test_unstable_without_advisory_explanation_stays_pending(self):
        self.pr["mergeStateStatus"] = "UNSTABLE"
        self.watcher.required = {"CI"}
        self.watcher.fetch_checks.return_value = {"CI": {"bucket": "pass", "link": "/ci"}}
        self.watcher.poll()
        self.watcher.poll()

    def test_board_state_is_ignored_in_a_clean_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            subprocess.run(["git", "init", "-q", directory], check=True)
            with patch.object(watch.Path, "cwd", return_value=Path(directory)):
                watcher = watch.Watcher("test/test", 1, "ready", 5, HEAD, "staging")
            with watch.lock("test/test", 1, watcher.path.parent, board=True):
                watcher.save()
            status = subprocess.check_output(["git", "-C", directory, "status", "--porcelain"], text=True)
            self.assertEqual(status, "")

    def test_author_note_alone_is_not_a_finding(self):
        note = {"id": "1", "body": "<!-- super-board:author-note v1 key=test -->",
                "url": "/note", "author": {"login": "test"}}
        thread = {"isResolved": False, "path": "test.py", "line": 1, "comments": {"nodes": [note]}}
        self.pr["reviewThreads"]["nodes"] = [thread]
        with patch.object(watch, "gh", return_value=SimpleNamespace(stdout="0")):
            self.expect_exit(0, polls=2)
        thread["comments"]["nodes"].append(
            {"id": "2", "body": "Please fix this.", "url": "/reply", "author": {"login": "reviewer"}}
        )
        self.assertIn("unresolved review threads", self.expect_exit(1))

    def test_head_moved(self):
        self.pr["headRefOid"] = "c" * 40
        self.assertIn("head moved", self.expect_exit(6))

    def test_rejects_unsafe_pr_state(self):
        for field, value in [
            ("state", "MERGED"), ("baseRefName", "main"), ("isDraft", True), ("title", "WIP: fix"),
            ("autoMergeRequest", {"enabledAt": "2027-01-01"}),
            ("mergeQueueEntry", {"id": "queued"}), ("reviewDecision", "CHANGES_REQUESTED"),
            ("mergeStateStatus", "BEHIND"),
        ]:
            with self.subTest(field=field), patch.dict(self.pr, {field: value}):
                self.expect_exit(1)

    def test_no_readiness_if_base_moved(self):
        with patch.object(watch, "gh", return_value=SimpleNamespace(stdout="1")):
            self.assertIn("branch is not current", self.expect_exit(1, polls=2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
