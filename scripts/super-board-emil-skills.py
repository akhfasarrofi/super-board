#!/usr/bin/env python3
"""Install missing Emil skills and remove only unchanged entries we created."""

import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path, PurePosixPath
from runpy import run_path
import shutil
import stat
import sys
import tarfile
import tempfile
from urllib.request import urlopen

SKILLS = ("emil-design-eng", "ui-research", "animation-vocabulary")
HOSTS = ("claude", "codex", "opencode")
COMMIT = "3ee2f065beba5b627beba0217d79d17b9c2a8423"
ARCHIVE_URL = f"https://codeload.github.com/emilkowalski/skills/tar.gz/{COMMIT}"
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


def readable_skill(path):
    file = path / "SKILL.md"
    try:
        return file.is_file() and bool(file.read_text(encoding="utf-8").strip())
    except (OSError, UnicodeError):
        return False


def unpack_upstream(destination):
    fixture = os.environ.get("SUPER_BOARD_EMIL_TARBALL")
    archive = destination / "upstream.tar.gz"
    with Path(fixture).open("rb") if fixture else urlopen(ARCHIVE_URL, timeout=20) as result:
        with archive.open("wb") as output:
            shutil.copyfileobj(result, output)
    prefix = f"skills-{COMMIT}"
    with tarfile.open(archive, "r:gz") as pack:
        license_member = pack.getmember(f"{prefix}/LICENSE")
        if not license_member.isfile():
            raise ValueError("upstream LICENSE is not a regular file")
        with pack.extractfile(license_member) as stream:
            license_text = stream.read()
        if b"MIT License" not in license_text:
            raise ValueError("upstream MIT license missing")
        for member in pack:
            parts = PurePosixPath(member.name).parts
            if len(parts) < 4 or parts[0:2] != (prefix, "skills") or parts[2] not in SKILLS:
                continue
            if (any(part == ".." or "\\" in part or ":" in part for part in parts[2:])
                    or not (member.isfile() or member.isdir())):
                raise ValueError(f"unsafe upstream archive entry: {member.name}")
            if member.isfile():
                path = destination.joinpath(*parts[2:])
                path.parent.mkdir(parents=True, exist_ok=True)
                with pack.extractfile(member) as source, path.open("xb") as output:
                    shutil.copyfileobj(source, output)
    for skill in SKILLS:
        path = destination / skill
        if not readable_skill(path):
            raise ValueError(f"upstream {skill}/SKILL.md is missing or unreadable")
        (path / "LICENSE").write_bytes(license_text)


def install_skills(root, state, hosts):
    plan = []
    for skill in SKILLS:
        shared = root / ".agents" / "skills" / skill
        shareable = inside(root, shared.parent, shared)
        paths = [root / f".{host}" / "skills" / skill for host in hosts]
        missing = []
        for path in paths:
            if readable_skill(path):
                continue
            if os.path.lexists(path) or not inside(root, path.parent, path):
                raise ValueError(f"{path}: destination unavailable; existing files were preserved")
            missing.append(path)
        if missing:
            plan.append((shared, missing, shareable))

    if not plan:
        return
    with tempfile.TemporaryDirectory() as temporary:
        sources = Path(temporary)
        if any(not shareable or not readable_skill(shared) for shared, _, shareable in plan):
            unpack_upstream(sources)
        for shared, paths, shareable in plan:
            if shareable and not os.path.lexists(shared):
                install(shared, sources / shared.name, root, state)
            use_shared = shareable and readable_skill(shared)
            source = shared.resolve() if use_shared else sources / shared.name
            for path in paths:
                install(path, source, root, state, link=use_shared)
                if not readable_skill(path):
                    raise ValueError(f"{path}/SKILL.md: missing or unreadable after installation")


def remove_skills(root, state):
    for skill in SKILLS:
        shared = root / ".agents" / "skills" / skill
        paths = [root / f".{host}" / "skills" / skill for host in HOSTS]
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
        raise ValueError("ownership state is outside the project")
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
        if action == "install":
            install_skills(root, state, hosts)
        else:
            remove_skills(root, state)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError, EOFError, HTTPException, tarfile.TarError) as error:
        operation = "installation" if sys.argv[1] == "install" else "removal"
        print(f"    ! Emil skill {operation} failed ({ARCHIVE_URL}): {error}", file=sys.stderr)
        sys.exit(1)
