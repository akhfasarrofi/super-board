#!/usr/bin/env python3
"""Install missing Emil skills and remove only unchanged entries we created."""

import hashlib
import json
import os
from pathlib import Path
from runpy import run_path
import shutil
import stat
import sys
import tempfile

SKILLS = ("emil-design-eng", "ui-research", "animation-vocabulary")
HOSTS = ("claude", "codex", "opencode")
inside = run_path(str(Path(__file__).with_name("super-board-install-paths.py")))["inside"]


def tree_state(path):
    mode = path.lstat().st_mode
    if stat.S_ISLNK(mode):
        return ["link", os.readlink(path)]
    if stat.S_ISDIR(mode):
        return ["dir", mode, {child.name: tree_state(child) for child in sorted(path.iterdir())}]
    if stat.S_ISREG(mode):
        return ["file", mode, hashlib.sha256(path.read_bytes()).hexdigest()]
    return ["other", mode]


def entry_state(path, root):
    # Do not manage skills through an alias to a different project.
    parent = path.parent.resolve().relative_to(root).as_posix()
    entry = tree_state(path)
    # Keep a host link when the installed skill was edited through that link.
    linked = None
    if path.is_symlink() and path.exists() and path.resolve().is_relative_to(root):
        linked = tree_state(path.resolve())
    identity = path.lstat()
    return [parent, identity.st_dev, identity.st_ino, entry, linked]


def receipt(state, path):
    return state / f"{path.parent.parent.name}-{path.name}.json"


def install(dest, source, root, state, link=False):
    if os.path.lexists(dest):
        return
    if not inside(root, dest.parent, dest):
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        if link:
            try:
                dest.symlink_to(os.path.relpath(source, dest.parent.resolve()), target_is_directory=True)
            except FileExistsError:
                raise
            except OSError:
                shutil.copytree(source, dest, symlinks=True)
        else:
            shutil.copytree(source, dest, symlinks=True)
    except FileExistsError:
        # Another writer created the path after the existence check.
        return
    # Replace the receipt itself. An interrupted write must never certify a path.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=state, delete=False) as stream:
        json.dump(entry_state(dest, root), stream)
    Path(stream.name).replace(receipt(state, dest))


def remove(dest, root, state):
    record = receipt(state, dest)
    if record.is_symlink() or not inside(root, dest.parent, dest):
        return
    try:
        if json.loads(record.read_text(encoding="utf-8")) != entry_state(dest, root):
            return
    except (OSError, ValueError, RuntimeError):
        return
    if dest.is_symlink():
        dest.unlink()
    else:
        shutil.rmtree(dest)
    record.unlink(missing_ok=True)


def refers_to(path, shared):
    try:
        return (path.is_symlink() and path.parent.resolve() != shared.parent.resolve()
                and path.samefile(shared))
    except (OSError, RuntimeError):
        return False


def update(action, root, state, hosts):
    sources = Path(__file__).resolve().parents[1] / "vendor" / "emilkowalski" / "skills"
    for skill in SKILLS:
        shared = root / ".agents" / "skills" / skill
        paths = [root / f".{host}" / "skills" / skill for host in HOSTS if action == "remove" or host in hosts]
        if action == "install":
            install(shared, sources / skill, root, state)
            use_shared = inside(root, shared.parent, shared) and (shared / "SKILL.md").is_file()
            source = shared.resolve() if use_shared else sources / skill
            for path in paths:
                install(path, source, root, state, link=use_shared)
        else:
            for path in paths:
                remove(path, root, state)
            if not any(refers_to(path, shared) for path in paths):
                remove(shared, root, state)


def main():
    action, target, *hosts = sys.argv[1:]
    root = Path(target).resolve()
    state = root / ".claude" / "super-board" / "emil-skills"
    if not inside(root, state):
        state = root / ".agents" / "super-board" / "emil-skills"
    if not inside(root, state, state / ".lock"):
        print("    ! Emil skills skipped: ownership state is outside the project", file=sys.stderr)
        return
    if action == "remove" and not state.is_dir():
        return
    state.mkdir(parents=True, exist_ok=True)
    # Serialize the receipt checks against concurrent installs and uninstalls.
    with (state / ".lock").open("ab") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
        update(action, root, state, hosts)


if __name__ == "__main__":
    main()
