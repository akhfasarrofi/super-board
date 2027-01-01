"""Synthetic offline archive for installer tests."""

from io import BytesIO
from pathlib import Path
import tarfile
import sys

PREFIX = "skills-3ee2f065beba5b627beba0217d79d17b9c2a8423"
SKILLS = ("emil-design-eng", "ui-research", "animation-vocabulary")


def make_archive(path, extra=None):
    with tarfile.open(path, "w:gz") as archive:
        entries = {"LICENSE": b"MIT License\nSynthetic installer test fixture\n"}
        for skill in (*SKILLS, "ask-emil"):
            entries[f"skills/{skill}/SKILL.md"] = f"---\nname: {skill}\n---\nOffline fixture.\n".encode()
        entries["skills/emil-design-eng/RECIPES.md"] = b"Offline fixture reference.\n"
        entries.update(extra or {})
        for name, body in entries.items():
            member = tarfile.TarInfo(f"{PREFIX}/{name}")
            member.size = len(body)
            archive.addfile(member, BytesIO(body))
    return str(Path(path).resolve())


if __name__ == "__main__":
    make_archive(sys.argv[1])
