#!/usr/bin/env python3
"""Run the GitLab issue-to-MR flow through fixture glab and a real local Git repo."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
REMOTE = "https://gitlab.example.test/team/sub/project.git"
CONFIG = ".claude/super-board/configs/gitlab.json"
COLUMNS = ("Backlog", "Ready", "Building", "QA", "Review", "Blocked")


def fake_glab():
    fixture = Path(os.environ["GITLAB_FIXTURE"])
    state = json.loads(fixture.read_text())
    args = sys.argv[2:]
    assert args[:3] == ["api", "--hostname", "gitlab.example.test"], args
    method = args[4]
    endpoint, _, query = args[-1].partition("?")
    if endpoint.startswith("users/"):
        print(json.dumps(state["users"][endpoint]))
        return
    base = "projects/team%2Fsub%2Fproject/"
    assert endpoint.startswith(base), endpoint
    resource = endpoint[len(base):]
    data = json.load(sys.stdin) if "--input" in args else {}
    if method != "GET":
        state["writes"].append([method, resource, data])
    issue = state["issue"]
    mr = state.get("mr")
    if resource == "boards/12":
        response = {"id": 12, "name": "Fixture board"}
    elif resource == "boards/12/lists":
        response = [{"label": {"name": f"sb::{column}"}} for column in COLUMNS]
    elif resource == "issues" and method == "POST":
        issue.update(title=data["title"], description=data["description"], labels=[data["labels"]])
        response = issue
    elif resource == "issues":
        assert "scope=all" in query
        response = [issue]
    elif resource == "issues/42/notes":
        response = []
    elif resource == "issues/42":
        if method == "PUT":
            labels = set(issue["labels"]) - set(data.get("remove_labels", "").split(","))
            if "add_labels" in data:
                labels.add(data["add_labels"])
            issue["labels"] = sorted(labels)
            if "state_event" in data:
                issue["state"] = {"close": "closed", "reopen": "opened"}[data["state_event"]]
        response = issue
    elif resource == "merge_requests":
        if method == "POST":
            mr = state["mr"] = {
                **data, "iid": 7, "web_url": "https://gitlab.example.test/team/sub/project/-/merge_requests/7",
                "draft": True, "state": "opened", "sha": state["head"], "labels": [],
                "source_project_id": 1, "target_project_id": 1, "changes_count": "1",
                "diff_refs": {"head_sha": state["head"]}, "detailed_merge_status": "mergeable",
            }
        response = mr if method == "POST" else ([mr] if mr else [])
    elif resource == "merge_requests/7":
        if method == "PUT":
            mr.update(title=data["title"], draft=False)
        response = mr
    elif resource == "merge_requests/7/notes":
        response = state.get("notes", [])
    elif resource == "merge_requests/7/diffs":
        response = [{"old_path": "feature.txt", "new_path": "feature.txt", "diff": "@@ -0,0 +1 @@\n+feature\n"}]
    elif resource.startswith("members/all/"):
        response = state["permissions"][resource]
    else:
        raise AssertionError((method, resource))
    fixture.write_text(json.dumps(state))
    print(json.dumps(response))
    if resource == "issues" and method == "GET":
        print("[]")


class GitLabForge(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        binary = self.root / "bin"
        binary.mkdir()
        for name, script in {
            "glab": f'#!/bin/sh\nexec "{sys.executable}" "{Path(__file__).resolve()}" --fake-glab "$@"\n',
            "gh": '#!/bin/sh\necho "GitHub called for a GitLab project" >&2\nexit 1\n',
            "git": (
                '#!/bin/sh\nif [ "$*" = "remote get-url origin" ]; then\n'
                f'  echo "{REMOTE}"\nelse\n  exec "{shutil.which("git")}" "$@"\nfi\n'
            ),
        }.items():
            path = binary / name
            path.write_text(script)
            path.chmod(0o755)
        self.fixture = self.root / "fixture.json"
        self.env.update(PATH=f"{binary}{os.pathsep}{os.environ['PATH']}", GITLAB_FIXTURE=str(self.fixture))
        self.run_command("git", "init", "-q", "-b", "staging")
        self.run_command("git", "config", "user.email", "fixture@example.test")
        self.run_command("git", "config", "user.name", "Fixture")
        self.run_command("git", "commit", "-q", "--allow-empty", "-m", "Base")
        self.run_command("git", "init", "-q", "--bare", "forge.git")
        self.run_command("git", "remote", "add", "origin", REMOTE)
        self.run_command("git", "config", f"url.{self.root / 'forge.git'}.insteadOf", REMOTE)
        self.run_command("git", "push", "-q", "origin", "staging")
        self.run_command("git", "checkout", "-q", "-b", "issue-42")
        (self.root / "feature.txt").write_text("feature\n")
        self.run_command("git", "add", "feature.txt")
        self.run_command("git", "commit", "-qm", "Implement issue 42")
        self.head = self.run_command("git", "rev-parse", "HEAD").strip()
        self.run_command("git", "push", "-q", "origin", "issue-42:refs/merge-requests/7/head")
        self.config = {
            "forge": "gitlab", "project": {"owner": "team/sub", "number": 12},
            "repo": {"path": ".", "remote": REMOTE}, "base_branch": "staging",
            "verify_commands": ["test -f feature.txt"],
        }
        config = self.root / CONFIG
        config.parent.mkdir(parents=True)
        self.save_config()
        self.write_fixture({
            "head": self.head, "writes": [], "issue": {
                "id": 101, "iid": 42, "project_id": 1, "state": "opened",
                "title": "Implement a feature", "description": "## Blocked by\n- None",
                "labels": ["feature", "sb::Ready"], "assignees": [],
                "web_url": "https://gitlab.example.test/team/sub/project/-/issues/42",
            },
        })

    def save_config(self):
        (self.root / CONFIG).write_text(json.dumps(self.config))

    def read_fixture(self):
        return json.loads(self.fixture.read_text())

    def write_fixture(self, state):
        self.fixture.write_text(json.dumps(state))

    def run_command(self, *cmd, code=0):
        result = subprocess.run(cmd, cwd=self.root, env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, code, f"{cmd}\n{result.stdout}\n{result.stderr}")
        return result.stdout + result.stderr

    def adapter(self, *cmd):
        return self.run_command(sys.executable, str(SCRIPTS / "super-board-gitlab.py"), "--config", CONFIG, *cmd)

    def card(self, *cmd):
        return self.run_command("bash", str(SCRIPTS / "super-board-card.sh"), "--config", CONFIG, *cmd)

    def gate(self, code=0, *, dry=True):
        return self.run_command("bash", str(SCRIPTS / "super-board-merge-gate.sh"),
                                "--config", CONFIG, "--pr", "7", "--expect-head", self.head,
                                *(["--dry-run"] if dry else []), code=code)

    def open_mr(self):
        self.card("move", "42", "Building")
        (self.root / "mr.md").write_text("Evidence: fixture verification.\n")
        args = ("pr-create", "42", "--source", "issue-42", "--title", "Issue 42", "--body-file", "mr.md")
        mr = json.loads(self.adapter(*args))
        self.assertEqual(json.loads(self.adapter(*args)), mr)
        self.assertTrue(mr["draft"])
        self.assertEqual(mr["target_branch"], "staging")
        self.assertIn("\nCloses #42", mr["description"])
        self.card("move", "42", "QA")
        return mr

    def ready_mr(self):
        self.adapter("pr-ready", "7")
        state = self.read_fixture()
        state["mr"]["head_pipeline"] = {"sha": self.head, "status": "success"}
        self.write_fixture(state)

    def test_board_to_draft_mr_and_gate(self):
        plan = self.run_command("bash", str(SCRIPTS / "super-board-wave-plan.sh"), "--config", CONFIG)
        self.assertEqual(json.loads(plan)["cards"][0]["number"], 42)
        status = self.run_command(sys.executable, str(SCRIPTS / "super-board-status.py"), "gitlab")
        self.assertIn("Fixture board", status)
        self.assertIn("Implement a feature", status)
        self.open_mr()
        self.assertEqual(self.card("status", "42").strip(), "QA")
        self.assertIn("MR is draft", self.gate(7, dry=False))
        state = self.read_fixture()
        self.assertEqual(state["issue"]["labels"], ["feature", "sb::QA"])
        self.assertEqual(sum(method == "POST" for method, _, _ in state["writes"]), 1)
        print("fixture issue #42: Ready → Building → QA; draft MR !7 opened once; gate exit 7")

    def test_pipeline_full_stop_and_verified_dry_run(self):
        self.open_mr()
        self.ready_mr()
        self.config["human_approves_merge"] = True
        self.save_config()
        self.assertIn("human_approves_merge: true", self.gate(7))
        self.config["human_approves_merge"] = False
        self.save_config()
        state = self.read_fixture()
        state["mr"]["head_pipeline"]["status"] = "failed"
        self.write_fixture(state)
        self.assertIn("successful pipeline", self.gate(7))
        state["mr"]["head_pipeline"] = {"sha": "0" * 40, "status": "success"}
        self.write_fixture(state)
        self.assertIn("successful pipeline", self.gate(7))
        self.ready_mr()
        # Keep the origin identity check active and route only the transport to a local bare repo.
        self.assertIn("dry run: would squash-merge MR !7", self.gate())
        self.assertFalse(any(path.endswith("/merge") for _, path, _ in self.read_fixture()["writes"]))
        print("fixture gate: full-stop, failed pipeline, and stale pipeline exit 7; verified staging dry run exit 0")

    def test_head_change_during_verification_holds_before_merge(self):
        self.open_mr()
        self.ready_mr()
        (self.root / "advance-head.py").write_text(
            "import json, os\n"
            "from pathlib import Path\n"
            "path = Path(os.environ['GITLAB_FIXTURE'])\n"
            "state = json.loads(path.read_text())\n"
            "state['mr']['sha'] = '0' * 40\n"
            "state['mr']['diff_refs']['head_sha'] = '0' * 40\n"
            "path.write_text(json.dumps(state))\n"
        )
        self.config["verify_commands"].append(f'"{sys.executable}" "{self.root / "advance-head.py"}"')
        self.save_config()
        self.assertIn("MR head moved", self.gate(6, dry=False))
        self.assertFalse(any(path.endswith("/merge") for _, path, _ in self.read_fixture()["writes"]))
        print("fixture gate: push during verification exits 6 before merge")

    def test_human_policy_requires_unedited_current_head_approval(self):
        self.open_mr()
        self.ready_mr()
        self.config["merge_policy"] = {"default": "human"}
        self.save_config()
        output = self.gate(7)
        request = next(line for line in output.splitlines() if line.startswith("approval-request:"))
        state = self.read_fixture()
        state.update(users={"users/1": {"id": 1, "bot": True}, "users/2": {"id": 2, "bot": False}},
                     permissions={"members/all/1": {"access_level": 30}, "members/all/2": {"access_level": 30}})
        state["notes"] = [
            {"id": 1, "body": request, "system": False, "author": {"id": 1},
             "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"},
            {"id": 2, "body": "done", "system": False, "author": {"id": 2},
             "created_at": "2026-01-01T00:01:00Z", "updated_at": "2026-01-01T00:02:00Z"},
        ]
        self.write_fixture(state)
        self.assertIn("waiting for a trusted human", self.gate(7))
        state["notes"][1]["updated_at"] = "2026-01-01T00:01:00Z"
        self.write_fixture(state)
        self.assertIn("dry run: would squash-merge MR !7", self.gate())
        print("fixture human policy: missing or edited approval exit 7; trusted current-head approval exit 0")


if __name__ == "__main__":
    if "--fake-glab" in sys.argv:
        fake_glab()
    else:
        unittest.main(verbosity=2)
