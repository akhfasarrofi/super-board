#!/usr/bin/env python3
"""Check that install destinations and their parents resolve inside the project."""

from pathlib import Path
import sys


def inside(root, *destinations):
    root = Path(root).resolve()
    for argument in destinations:
        path = Path(argument)
        try:
            resolved = path.resolve()
            if resolved != root and resolved.is_relative_to(root) and path.parent.resolve().is_relative_to(root):
                continue
        except (OSError, RuntimeError):
            pass
        return False
    return True


if __name__ == "__main__":
    sys.exit(0 if inside(sys.argv[1], *sys.argv[2:]) else 1)
