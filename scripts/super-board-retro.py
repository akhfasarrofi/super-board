#!/usr/bin/env python3
"""Publish a suggestions-only retro to the reviewed PR."""
import argparse
import fcntl
import json
from pathlib import Path
import re
import subprocess
import sys

READER = Path(__file__).resolve().with_name("super-board-github-read.py")


def guarded(*args):
    return subprocess.check_output([sys.executable, str(READER), *args], text=True)


def publish(args):
    config = json.loads(args.config.read_text(encoding="utf-8"))
    if not args.manual and config.get("retro", "auto") != "auto":
        print("skipped")
        return 0
    repo = config["repo"]["remote"].removeprefix("https://github.com/").removesuffix(".git")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo, re.ASCII):
        raise ValueError("config needs a GitHub owner/repo")
    body = args.body_file.read_text(encoding="utf-8").strip()
    if not body or "<!-- super-board:retro" in body:
        raise ValueError("body file needs suggestions without a retro marker")
    marker = f"<!-- super-board:retro head={args.expect_head} -->"
    body = f"{marker}\n[reviewer] [report] 📝 retro\n\n{body}"
    endpoint = f"repos/{repo}/issues/{args.pr}/comments"
    root = Path(config["repo"].get("path", ".")).resolve()
    locks = root / ".claude" / "super-board" / "retro-locks"
    locks.mkdir(parents=True, exist_ok=True)
    try:
        with (locks / ".gitignore").open("x", encoding="utf-8") as ignore:
            ignore.write("*\n")
    except FileExistsError:
        pass

    with (locks / f"{repo.replace('/', '+')}+{args.pr}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pages = json.loads(guarded("--kind", "comments", "--", "api", endpoint, "--paginate", "--slurp"))
        publisher = json.loads(guarded("--kind", "object", "--", "api", "user")).get("id")
        if type(publisher) is not int or publisher < 1:
            raise ValueError("GitHub publisher account ID missing")
        existing = [
            c for page in pages for c in page
            if c["user"].get("id") == publisher and c["body"].splitlines()[:1] == [marker]
        ]

        pr = json.loads(guarded("--kind", "object", "--", "pr", "view", str(args.pr), "--repo", repo,
                                "--json", "number,state,isDraft,headRefOid,baseRefName"))
        if (pr.get("number") != args.pr or pr.get("headRefOid") != args.expect_head
                or pr.get("baseRefName") != config.get("base_branch", "main")
                or pr.get("state") not in ("OPEN", "MERGED") or pr.get("isDraft") is not False):
            print("retro: PR no longer matches reviewed head, base, or ready state", file=sys.stderr)
            return 6
        if len(existing) > 1:
            raise ValueError("multiple reports for this PR head")
        if existing and (not args.manual or existing[0]["body"] == body):
            print("unchanged")
            return 0
        method = "POST"
        if existing:
            comment = existing[0]
            method = "PATCH"
            endpoint = f"repos/{repo}/issues/comments/{comment['id']}"

        guarded("--check")
        result = subprocess.run(["gh", "api", "--method", method, endpoint, "--input", "-"],
                                input=json.dumps({"body": body}), text=True, stdout=subprocess.PIPE)
        try:
            published = json.loads(result.stdout)
            if result.returncode or published["body"] != body or not published["html_url"]:
                raise ValueError("unexpected comment response")
        except (ValueError, KeyError, TypeError):
            guarded("--halt", f"Retro write outcome unknown for PR #{args.pr} at {args.expect_head}; reconcile before restarting")
            return 79
        print(published["html_url"])
        return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--expect-head", required=True)
    parser.add_argument("--body-file", type=Path, required=True)
    parser.add_argument("--manual", action="store_true")
    args = parser.parse_args()
    if args.pr < 1 or not re.fullmatch(r"[0-9a-f]{40}", args.expect_head):
        parser.error("use a positive PR number and the full reviewed SHA")
    try:
        return publish(args)
    except subprocess.CalledProcessError as error:
        return error.returncode
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(f"retro: {error}", file=sys.stderr)
        return 64


if __name__ == "__main__":
    sys.exit(main())
