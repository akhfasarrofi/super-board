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
    def test_marketplaces_point_to_the_pack_root(self):
        for marketplace, manifest in (
            (".claude-plugin/marketplace.json", ".claude-plugin/plugin.json"),
            (".agents/plugins/marketplace.json", "plugin.json"),
        ):
            with self.subTest(marketplace=marketplace):
                catalog = json.loads((ROOT / marketplace).read_text())
                self.assertEqual(catalog["name"], "super-board")
                entries = [plugin for plugin in catalog["plugins"] if plugin["name"] == "super-board"]
                self.assertEqual(len(entries), 1)
                entry = entries[0]
                source = entry["source"]
                if marketplace.startswith(".agents/"):
                    self.assertEqual(source["source"], "local")
                    source = source["path"]
                self.assertTrue(source.startswith("./"))
                target = (ROOT / source).resolve(strict=True)
                self.assertEqual(target, ROOT)
                self.assertEqual(json.loads((target / manifest).read_text())["name"], entry["name"])

    def test_qa_crawler_section_references(self):
        crawler = ROOT / "skills/super-qa/route-crawler.md"
        crawler_text = crawler.read_text()
        self.assertIn("## Critical paths (HUMAN GATE)", crawler_text)
        self.assertIn("### Project resolution", crawler_text)
        for path, reference in (
            (crawler, "[critical paths](#critical-paths-human-gate)"),
            (crawler.parent / "references/iteration-preamble.md", "[Project resolution](../route-crawler.md#project-resolution)"),
            (ROOT / "scripts/super-qa-file-bug.sh", "skills/super-qa/route-crawler.md#project-resolution"),
        ):
            with self.subTest(source=path.relative_to(ROOT)):
                self.assertTrue(reference in path.read_text(), reference)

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
