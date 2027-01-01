"""Offline checks for the shared skills-only plugin packages."""

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parent.parent
MANIFESTS = (
    ".claude-plugin/plugin.json",
    ".cursor-plugin/plugin.json",
    "gemini-extension.json",
    "plugin.json",
)


class PluginPackagesTest(unittest.TestCase):
    def test_manifests_share_release_and_skills(self):
        version = (ROOT / "VERSION").read_text().strip()
        for filename in MANIFESTS:
            with self.subTest(manifest=filename):
                manifest = json.loads((ROOT / filename).read_text())
                self.assertEqual(manifest["name"], "super-board")
                self.assertEqual(manifest["version"], version)
                self.assertEqual(
                    (ROOT / manifest.get("skills", "skills")).resolve(),
                    ROOT / "skills",
                )

    def test_skill_bodies_fit_antigravity(self):
        # The agy loader truncates skill bodies above 24,000 UTF-8 bytes.
        for skill in sorted((ROOT / "skills").glob("*/SKILL.md")):
            with self.subTest(skill=skill.parent.name):
                frontmatter, _, body = skill.read_bytes().partition(b"\n---\n")
                self.assertTrue(frontmatter.startswith(b"---\n"))
                self.assertTrue(body.strip())
                self.assertLessEqual(len(body.strip()), 24_000)


if __name__ == "__main__":
    unittest.main()
