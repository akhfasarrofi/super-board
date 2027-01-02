#!/usr/bin/env python3
"""GitLab project issue board and merge request adapter."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import time
import sys
from urllib.parse import quote, urlencode, urlsplit


COLUMNS = ("Backlog", "Ready", "Building", "QA", "Review", "Blocked")
SHA = re.compile(r"[0-9a-f]{40}\Z")
DRAFT_PREFIX = re.compile(r"^(?:(?:\[(?:draft|wip)\]|\((?:draft|wip)\)|(?:draft|wip):)\s*)+",
                          re.I)
PENDING_MERGE_STATUS = {"unchecked", "checking", "preparing", "approvals_syncing"}


def project_ref(remote):
    if remote.startswith("git@"):
        remote = "ssh://" + remote.replace(":", "/", 1)
    url = urlsplit(remote)
    path = url.path.strip("/").removesuffix(".git")
    if (url.scheme not in ("https", "ssh") or not url.hostname or url.query or url.fragment
            or url.password or (url.scheme == "https" and url.username)
            or not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)+", path)
            or any(part in (".", "..") for part in path.split("/"))):
        raise ValueError("repo.remote must be a GitLab HTTPS or SSH clone URL")
    host = url.netloc if url.scheme == "https" else url.hostname
    return host.lower(), path


class GitLab:
    def __init__(self, config):
        self.host, self.path = project_ref(config["repo"]["remote"])
        if config.get("forge_host", self.host).lower() != self.host:
            raise ValueError("forge_host must match repo.remote")
        self.project = "projects/" + quote(self.path, safe="")
        self.config = config

    def api(self, endpoint, *, pages=False, method="GET", data=None, missing_member=False):
        cmd = ["glab", "api", "--hostname", self.host, "--method", method]
        if pages:
            cmd.append("--paginate")
        if missing_member:
            cmd.append("--include")
        if data is not None:
            cmd += ["--header", "Content-Type: application/json", "--input", "-"]
        result = subprocess.run(
            [*cmd, endpoint], input=json.dumps(data) if data is not None else None,
            capture_output=True, text=True, encoding="utf-8", timeout=120,
            cwd=self.config["repo"].get("path", "."),
        )
        payload = result.stdout
        if missing_member:
            headers, separator, payload = payload.partition("\n\n")
            status = re.match(r"HTTP/\S+ ([0-9]{3})(?: |\n|$)", headers)
            if not separator or status is None:
                raise ValueError(f"missing HTTP status from {endpoint}")
            if status[1] == "404" and result.returncode:
                return None
            if status[1] != "200":
                raise ValueError(f"membership lookup failed (HTTP {status[1]})")
        if result.returncode:
            raise ValueError(f"glab {method} {endpoint}: {result.stderr.strip()[:500]}")
        if not pages:
            value = json.loads(payload)
            if missing_member and not isinstance(value, dict):
                raise ValueError("invalid project member response")
            return value
        # glab prints each REST page as a JSON array.
        rest = result.stdout.strip()
        if not rest:
            raise ValueError(f"empty response from {endpoint}")
        records = []
        decoder = json.JSONDecoder()
        while rest:
            page, end = decoder.raw_decode(rest)
            if not isinstance(page, list) or any(not isinstance(row, dict) for row in page):
                raise ValueError(f"invalid page from {endpoint}")
            records.extend(page)
            rest = rest[end:].lstrip()
        return records

    def read(self, resource, *, pages=False, **query):
        if pages:
            query["per_page"] = 100
        endpoint = f"{self.project}/{resource}"
        if query:
            endpoint += "?" + urlencode(query)
        return self.api(endpoint, pages=pages)

    def member(self, user_id):
        return self.api(f"{self.project}/members/all/{user_id}", missing_member=True)

    def write(self, method, resource, **data):
        return self.api(f"{self.project}/{resource}", method=method, data=data)

    def board(self):
        number = self.config["project"]["number"]
        if type(number) is not int or number < 1:
            raise ValueError("project.number must be the GitLab board ID")
        board = self.read(f"boards/{number}")
        labels = {f"sb::{name}": name for name in COLUMNS}
        lists = self.read(f"boards/{number}/lists", pages=True)
        actual = {row["label"]["name"] for row in lists if row.get("label")}
        if not labels.keys() <= actual:
            raise ValueError(f"board is missing lists for {', '.join(sorted(labels.keys() - actual))}")
        if any(board.get(key) for key in ("milestone", "assignee", "labels", "weight", "iteration")):
            raise ValueError("use a project board without board-level filters")
        return board, labels

    @staticmethod
    def status(issue, columns):
        matches = columns.keys() & set(issue["labels"])
        if not matches:
            return None
        if issue["state"] == "closed":
            return "Done"
        if issue["state"] != "opened" or len(matches) != 1:
            raise ValueError(f"issue #{issue['iid']} needs exactly one board column label")
        return columns[matches.pop()]

    def items(self):
        board, columns = self.board()
        cards = []
        for issue in self.read("issues", pages=True, scope="all", issue_type="issue"):
            status = self.status(issue, columns)
            if status is None:
                continue
            cards.append({
                "id": str(issue["id"]), "status": status,
                "labels": issue["labels"], "title": issue["title"],
                "content": {"type": "Issue", "number": issue["iid"], "title": issue["title"],
                            "url": issue["web_url"], "repository": self.path,
                            "assignees": [u["username"] for u in issue["assignees"]]},
            })
        return {"items": cards, "totalCount": len(cards), "title": board["name"]}

    def notes(self, number):
        return [note for note in self.read(f"issues/{number}/notes", pages=True, sort="asc", order_by="created_at") if not note["system"]]

    def issue_dependencies(self):
        entries = []
        for issue in self.read("issues", pages=True, scope="all", state="opened"):
            entries.append({"number": issue["iid"], "title": issue["title"],
                            "body": issue["description"] or "", "state": "OPEN",
                            "labels": {"nodes": [{"name": name} for name in issue["labels"]]},
                            "comments": {"nodes": self.notes(issue["iid"])}})
        return entries

    def move(self, number, column):
        _, columns = self.board()
        resource = f"issues/{number}"
        issue = self.read(resource)
        if not columns.keys() & set(issue["labels"]):
            raise ValueError(f"issue #{number} is outside this board")
        if column == "Done":
            if issue["state"] != "closed":
                self.write("PUT", resource, state_event="close")
            return
        label = f"sb::{column}"
        data = {"add_labels": label, "remove_labels": ",".join(sorted(columns.keys() - {label}))}
        if issue["state"] == "closed":
            data["state_event"] = "reopen"
        self.write("PUT", resource, **data)

    def create_mr(self, issue, source, title, body):
        _, columns = self.board()
        card = self.read(f"issues/{issue}")
        if self.status(card, columns) != "Building":
            raise ValueError(f"move issue #{issue} to Building before opening its MR")
        target = self.config.get("base_branch", "main")
        existing = self.read("merge_requests", pages=True, state="opened",
                             source_branch=source, target_branch=target)
        if existing:
            if len(existing) != 1 or existing[0]["source_project_id"] != card["project_id"] or (
                f"Closes #{issue}" not in (existing[0].get("description") or "").splitlines()
            ):
                raise ValueError("source branch already has a different open MR")
            return existing[0]
        description = f"{body.rstrip()}\n\nCloses #{issue}".lstrip()
        title = DRAFT_PREFIX.sub("", title.strip())
        if not title:
            raise ValueError("MR title is empty")
        return self.write("POST", "merge_requests", source_branch=source, target_branch=target,
                          title=f"Draft: {title}", description=description)

    def ready(self, number):
        resource = f"merge_requests/{number}"
        mr = self.read(resource)
        if mr["state"] != "opened" or mr["source_project_id"] != mr["target_project_id"]:
            raise ValueError("MR must be open and from the same project")
        if mr["draft"]:
            title = DRAFT_PREFIX.sub("", mr["title"])
            if not title or title == mr["title"]:
                raise ValueError("could not clear the draft title")
            mr = self.write("PUT", resource, title=title)
        if mr["draft"] is not False:
            raise ValueError("GitLab still reports a draft MR")
        return mr

    def state(self, number):
        mr = self.read(f"merge_requests/{number}")
        sha = mr["sha"]
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise ValueError("MR head is unavailable")
        return mr

    def wait_for_readiness(self, number, mr, head):
        for _ in range(4):
            result = self.readiness(mr, head)
            if result is not None:
                return result
            time.sleep(1)
            mr = self.state(number)
        return self.readiness(mr, head) or (
            7, f"MR mergeability is still pending ({mr['detailed_merge_status']}); retry the gate"
        )

    def readiness(self, mr, head):
        if mr["sha"] != head:
            return 6, "MR head moved; review the current head"
        if mr["state"] != "opened":
            return 3, "MR is closed; refusing merge"
        if mr["source_project_id"] != mr["target_project_id"]:
            return 7, "fork MR requires a human merge"
        if mr["target_branch"] != self.config.get("base_branch", "main"):
            return 7, "MR target differs from base_branch"
        if mr["draft"] is not False:
            return 7, "MR is draft"
        pipeline = mr.get("head_pipeline") or {}
        if pipeline.get("sha") != head or pipeline.get("status") != "success":
            return 7, "MR needs a successful pipeline for the current head"
        if mr["detailed_merge_status"] in PENDING_MERGE_STATUS:
            return None
        if mr["detailed_merge_status"] == "conflict":
            return 5, "MR conflicts with the base branch; this is a rebase pass for the Builder lane"
        if mr["detailed_merge_status"] != "mergeable":
            return 7, f"MR is not mergeable ({mr['detailed_merge_status']})"
        return 0, ""

    def metadata(self, number, head, mr=None):
        mr = self.state(number) if mr is None else mr
        if mr["sha"] != head:
            raise ValueError("MR head changed before reading diff")
        rows = self.read(f"merge_requests/{number}/diffs", pages=True)
        if (mr.get("diff_refs", {}).get("head_sha") != head or not rows
                or not str(mr.get("changes_count", "")).isdigit()
                or int(mr["changes_count"]) != len(rows)
                or any(row.get("collapsed") or row.get("too_large") for row in rows)):
            raise ValueError("MR diff is incomplete or for a different head")
        files = []
        diffs = []
        for row in rows:
            diff = row["diff"]
            diffs.append(diff)
            files.append({"path": row["new_path"],
                          "additions": sum(line.startswith("+") for line in diff.splitlines()),
                          "deletions": sum(line.startswith("-") for line in diff.splitlines())})
            if row["old_path"] != row["new_path"]:
                files.append({"path": row["old_path"], "additions": 0, "deletions": 0})
        return {"labels": [{"name": name} for name in mr["labels"]],
                "files": files, "body": mr["description"] or ""}, "\n".join(diffs)

    def check_origin(self):
        result = subprocess.run(["git", "remote", "get-url", "origin"], check=True,
                                capture_output=True, text=True, cwd=self.config["repo"].get("path", "."))
        if project_ref(result.stdout.strip()) != (self.host, self.path):
            raise ValueError("origin does not match the configured GitLab project")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="project config file, or - for stdin")
    verbs = parser.add_subparsers(dest="verb", required=True)
    verbs.add_parser("items")
    verbs.add_parser("issue-dependencies")
    create_issue = verbs.add_parser("issue-create")
    create_issue.add_argument("--title", required=True)
    create_issue.add_argument("--body-file", type=Path, required=True)
    verbs.add_parser("verify-board")
    verbs.add_parser("check-origin")
    verbs.add_parser("repo-key")
    for verb in ("issue-view", "notes", "status", "item-id", "move", "pr-create", "pr-view",
                 "pr-ready", "head", "merge-state", "readiness", "metadata", "merge"):
        command = verbs.add_parser(verb)
        command.add_argument("number", type=int)
        if verb == "move":
            command.add_argument("column", choices=(*COLUMNS, "Done"))
        elif verb == "pr-create":
            command.add_argument("--source", required=True)
            command.add_argument("--title", required=True)
            command.add_argument("--body-file", type=Path, required=True)
        elif verb in ("readiness", "metadata", "merge"):
            command.add_argument("--head", required=True)
            if verb == "metadata":
                command.add_argument("--meta-file", required=True, type=Path)
            elif verb == "merge":
                command.add_argument("--subject")
                command.add_argument("--body-file", type=Path)
    args = parser.parse_args()
    try:
        cfg = json.load(sys.stdin) if args.config == "-" else json.loads(Path(args.config).read_text(encoding="utf-8"))
        if cfg.get("forge") != "gitlab":
            raise ValueError('this adapter requires forge: "gitlab"')
        lab = GitLab(cfg)
        verb = args.verb
        if hasattr(args, "number") and args.number < 1:
            raise ValueError("issue or MR IID must be positive")
        if verb == "repo-key":
            print(f"{lab.host}/{lab.path}")
        elif verb == "check-origin":
            lab.check_origin()
        elif verb == "verify-board":
            board, _ = lab.board()
            print(board["name"])
        elif verb == "items":
            print(json.dumps(lab.items()))
        elif verb == "issue-create":
            lab.board()
            print(json.dumps(lab.write("POST", "issues", title=args.title, labels="sb::Backlog",
                                       description=args.body_file.read_text(encoding="utf-8"))))
        elif verb == "issue-dependencies":
            print(json.dumps(lab.issue_dependencies()))
        elif verb == "move":
            lab.move(args.number, args.column)
        elif verb == "notes":
            print(json.dumps({"comments": lab.notes(args.number)}))
        elif verb in ("issue-view", "status", "item-id"):
            issue = lab.read(f"issues/{args.number}")
            if verb == "issue-view":
                print(json.dumps(issue))
            else:
                _, columns = lab.board()
                status = lab.status(issue, columns)
                if status is None:
                    return 3
                print(status if verb == "status" else issue["id"])
        elif verb == "pr-create":
            print(json.dumps(lab.create_mr(args.number, args.source, args.title,
                                           args.body_file.read_text(encoding="utf-8"))))
        elif verb == "pr-ready":
            print(json.dumps(lab.ready(args.number)))
        elif verb == "metadata":
            meta, diff = lab.metadata(args.number, args.head)
            args.meta_file.write_text(json.dumps(meta), encoding="utf-8")
            print(diff)
        else:
            mr = lab.state(args.number)
            if verb == "pr-view":
                print(json.dumps(mr))
            elif verb == "head":
                print(mr["source_branch"], mr["sha"])
            elif verb == "merge-state":
                print(json.dumps({"state": {"opened": "OPEN", "merged": "MERGED", "closed": "CLOSED"}[mr["state"]],
                                  "headRefOid": mr["sha"]}))
            else:
                code, why = lab.wait_for_readiness(args.number, mr, args.head)
                if code:
                    print(why, file=sys.stderr)
                    return code
                if verb == "merge":
                    data = {"sha": args.head, "squash": True, "should_remove_source_branch": True}
                    if args.subject or args.body_file:
                        body = args.body_file.read_text(encoding="utf-8") if args.body_file else ""
                        data["squash_commit_message"] = "\n\n".join(filter(None, (args.subject, body)))
                    merged = lab.write("PUT", f"merge_requests/{args.number}/merge", **data)
                    if merged.get("state") != "merged":
                        raise ValueError("GitLab did not confirm the merge")
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as error:
        print(f"GitLab: {error}", file=sys.stderr)
        return 69


if __name__ == "__main__":
    sys.exit(main())
