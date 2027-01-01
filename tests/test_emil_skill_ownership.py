import json
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

from emil_fixture import make_archive

PACK = Path(__file__).resolve().parents[1]
SKILL = "emil-design-eng"


class EmilSkillOwnershipTests(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name) / "project"
        self.root.mkdir()
        self.env = {**os.environ, "SUPER_BOARD_EMIL_TARBALL": make_archive(Path(fixture.name) / "emil.tgz")}
        self.shared = self.root / ".agents" / "skills" / SKILL
        self.claude = self.root / ".claude" / "skills" / SKILL

    def run_installer(self, *flags, expected=0):
        result = subprocess.run(["bash", str(PACK / "install.sh"), *flags, str(self.root)],
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        if expected:
            self.assertIn("Emil skill installation failed", result.stderr)

    def put_custom(self, path, name="My local design skill"):
        path.mkdir(parents=True)
        (path / "SKILL.md").write_text(name)
        (path / "MY-NOTES.md").write_text("keep this")

    def assert_custom(self, path, name="My local design skill"):
        self.assertEqual((path / "SKILL.md").read_text(), name)
        self.assertEqual((path / "MY-NOTES.md").read_text(), "keep this")

    def test_install_preserves_user_shared_skill_and_links(self):
        self.put_custom(self.shared)
        self.claude.parent.mkdir(parents=True)
        self.claude.symlink_to(self.shared, target_is_directory=True)
        self.run_installer("--no-hooks")
        self.assert_custom(self.shared)
        self.assertEqual(self.claude.readlink(), self.shared)

    def test_install_preserves_user_regular_host_skill(self):
        self.put_custom(self.claude)
        self.run_installer("--no-hooks")
        self.assertFalse(self.claude.is_symlink())
        self.assert_custom(self.claude)

    def test_install_preserves_external_and_dangling_host_links(self):
        external = self.root / "external" / SKILL
        self.put_custom(external)
        self.claude.parent.mkdir(parents=True)
        self.claude.symlink_to(external, target_is_directory=True)
        dangling = self.claude.with_name("ui-research")
        dangling.symlink_to("missing", target_is_directory=True)
        self.run_installer("--no-hooks", expected=1)
        self.assert_custom(external)
        self.assertEqual(dangling.readlink(), Path("missing"))

    def test_upgrade_preserves_edits_to_installed_skills_and_links(self):
        self.run_installer("--no-hooks")
        (self.root / ".agents/skills/super-board/VERSION").write_text("1.0.0")
        (self.shared / "SKILL.md").write_text("My local design skill")
        (self.shared / "MY-NOTES.md").write_text("keep this")
        self.run_installer("--no-hooks", "--hosts=codex")
        self.assert_custom(self.claude)
        self.assert_custom(self.root / ".codex" / "skills" / SKILL)
        self.assertTrue((self.root / ".claude/super-board/upgrade.json").is_file())

    def test_uninstall_removes_only_unchanged_owned_entries(self):
        shadow = self.root / ".opencode/skills/ui-research"
        self.put_custom(shadow)
        self.run_installer("--no-hooks", "--hosts=codex,opencode")
        (self.shared / "SKILL.md").write_text("My local design skill")
        (self.shared / "MY-NOTES.md").write_text("keep this")
        alternate = self.root / ".codex/skills/animation-vocabulary"
        alternate.unlink()
        alternate.symlink_to(shadow, target_is_directory=True)
        self.run_installer("--remove-emil-skills")
        self.run_installer("--remove-emil-skills")
        self.assert_custom(self.claude)
        self.assert_custom(shadow)
        self.assertEqual(alternate.readlink(), shadow)
        self.assertFalse(os.path.lexists(self.claude.with_name("ui-research")))
        self.assertFalse(os.path.lexists(self.shared.with_name("animation-vocabulary")))
        self.assertTrue((self.root / ".claude/skills/super-board/SKILL.md").is_file())

    def test_uninstall_keeps_unrecorded_even_when_identical_to_pack(self):
        with tempfile.TemporaryDirectory() as temporary:
            subprocess.run(["bash", str(PACK / "install.sh"), "--no-hooks", temporary],
                           env=self.env, check=True, capture_output=True)
            original = Path(temporary) / ".agents/skills" / SKILL
            shutil.copytree(original, self.shared)
            self.run_installer("--no-hooks")
            self.run_installer("--remove-emil-skills")
            for file in original.iterdir():
                self.assertEqual((self.shared / file.name).read_bytes(), file.read_bytes())

    def test_external_aliases_keep_project_boundaries_and_usable_hooks(self):
        for alias in (".claude", ".agents", ".claude/skills"):
            with self.subTest(alias=alias), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "project"
                outside = Path(tmp) / "outside"
                outside.mkdir()
                (outside / "keep").write_text("mine")
                link = root / alias
                link.parent.mkdir(parents=True)
                link.symlink_to(outside, target_is_directory=True)
                result = subprocess.run(["bash", str(PACK / "install.sh"), str(root)],
                                        env=self.env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0 if alias == ".agents" else 1,
                                 result.stdout + result.stderr)
                if alias != ".agents":
                    self.assertIn("destination unavailable", result.stderr)
                self.assertEqual(link.readlink(), outside)
                self.assertEqual([name.name for name in outside.iterdir()], ["keep"])
                self.assertEqual((outside / "keep").read_text(), "mine")
                settings = root / ".claude/settings.json"
                if alias == ".claude":
                    self.assertFalse(settings.exists())
                else:
                    hooks = settings.read_text()
                    self.assertIn("guard-secrets.py", hooks)
                    self.assertEqual("guard-animation.py" in hooks, alias == ".agents")
                    self.assertEqual((root / ".claude/skills" / SKILL / "SKILL.md").is_file(),
                                     alias == ".agents")

    def test_install_requires_board_skill_and_scripts_even_when_emil_is_present(self):
        for alias in (".claude", ".claude/skills", ".claude/skills/super-board",
                      ".claude/bin", "dangling-board"):
            with self.subTest(alias=alias), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "project"
                outside = Path(tmp) / "outside"
                outside.mkdir()
                (outside / "keep").write_text("mine")
                link = root / (".claude/skills/super-board" if alias == "dangling-board" else alias)
                link.parent.mkdir(parents=True)
                target = outside / "missing" if alias == "dangling-board" else outside
                link.symlink_to(target, target_is_directory=True)
                if alias in (".claude", ".claude/skills"):
                    base = outside / "skills" if alias == ".claude" else outside
                    for skill in (SKILL, "ui-research", "animation-vocabulary"):
                        self.put_custom(base / skill)
                before = {path.relative_to(outside): path.read_bytes()
                          for path in outside.rglob("*") if path.is_file()}
                result = subprocess.run(["bash", str(PACK / "install.sh"), str(root)],
                                        env=self.env, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn(" is installed", result.stdout)
                self.assertIn(".claude/bin/" if alias == ".claude/bin" else ".claude/skills/super-board/",
                              result.stderr)
                self.assertEqual(link.readlink(), target)
                self.assertEqual(before, {path.relative_to(outside): path.read_bytes()
                                          for path in outside.rglob("*") if path.is_file()})

    def test_failed_upgrade_retains_journal_and_retry_finishes_install(self):
        version = self.root / ".claude/skills/super-board/VERSION"
        version.parent.mkdir(parents=True)
        version.write_text("3.2.0\n")
        record = self.root / ".claude/super-board/upgrade.json"
        failed_env = {**self.env, "SUPER_BOARD_EMIL_TARBALL": str(self.root / "missing.tgz")}
        command = ["bash", str(PACK / "install.sh"), str(self.root)]
        failure = subprocess.run(command, env=failed_env, capture_output=True, text=True)
        self.assertEqual(failure.returncode, 1, failure.stdout + failure.stderr)
        self.assertNotIn(" is installed", failure.stdout)
        self.assertTrue(record.is_file(), failure.stdout + failure.stderr)
        pending = record.read_bytes()
        self.assertEqual(json.loads(pending)["from"], "3.2.0")
        self.assertEqual(json.loads(pending)["to"], (PACK / "VERSION").read_text().strip())
        failure = subprocess.run(command, env=failed_env, capture_output=True, text=True)
        self.assertEqual(failure.returncode, 1, failure.stdout + failure.stderr)
        self.assertEqual(record.read_bytes(), pending)
        self.run_installer()
        self.assertEqual(record.read_bytes(), pending)
        self.assertTrue((self.claude / "SKILL.md").is_file())

    def test_failed_upgrade_preserves_an_earlier_journal_byte_for_byte(self):
        record = self.root / ".claude/super-board/upgrade.json"
        record.parent.mkdir(parents=True)
        pending = b'{ "from": "3.1.0", "to": "3.2.0", "added_skills": [], "at": "pending" }\n'
        record.write_bytes(pending)
        version = self.root / ".claude/skills/super-board/VERSION"
        version.parent.mkdir(parents=True)
        version.write_text("3.2.0\n")
        failure = subprocess.run(["bash", str(PACK / "install.sh"), str(self.root)], capture_output=True,
                                 env={**self.env, "SUPER_BOARD_EMIL_TARBALL": str(self.root / "missing.tgz")}, text=True)
        self.assertEqual(failure.returncode, 1, failure.stdout + failure.stderr)
        self.assertEqual(record.read_bytes(), pending)
        self.run_installer()
        self.assertEqual(json.loads(record.read_bytes())["from"], "3.1.0")
        self.assertEqual(json.loads(record.read_bytes())["to"], (PACK / "VERSION").read_text().strip())

    def test_reinstall_disables_stale_animation_hooks_if_skill_is_unavailable(self):
        self.run_installer()
        self.claude.unlink()
        self.claude.symlink_to("missing", target_is_directory=True)
        settings = self.root / ".claude/settings.json"
        value = json.loads(settings.read_text())
        value["hooks"]["PreToolUse"].append({"matcher": "Write", "hooks": [
            {"type": "command", "command": "echo user hook"}]})
        settings.write_text(json.dumps(value))
        self.run_installer(expected=1)
        self.assertNotIn("guard-animation.py", settings.read_text())
        self.assertIn("echo user hook", settings.read_text())
        self.assertEqual(self.claude.readlink(), Path("missing"))

    def test_project_local_aliases_install_and_remove_through_one_copy(self):
        managed = self.root / "managed"
        managed.mkdir()
        self.claude.parent.parent.symlink_to(managed / "claude", target_is_directory=True)
        self.shared.parent.parent.symlink_to(managed / "agents", target_is_directory=True)
        (managed / "claude").mkdir()
        (managed / "agents" / "skills").mkdir(parents=True)
        self.claude.parent.symlink_to(managed / "agents" / "skills", target_is_directory=True)
        self.run_installer()
        self.assertTrue((self.claude / "SKILL.md").samefile(self.shared / "SKILL.md"))
        self.assertIn("guard-animation.py", (managed / "claude/settings.json").read_text())
        self.run_installer("--remove-emil-skills")
        self.assertFalse(os.path.lexists(self.shared))
        self.assertTrue(self.claude.parent.is_symlink())

    def test_unavailable_upstream_fails_and_preserves_user_skill(self):
        self.put_custom(self.claude)
        env = {**os.environ, "SUPER_BOARD_EMIL_TARBALL": str(self.root / "missing.tar.gz")}
        result = subprocess.run(["bash", str(PACK / "install.sh"), str(self.root)],
                                env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Emil skill installation failed", result.stderr)
        self.assert_custom(self.claude)
        self.assertFalse(self.claude.with_name("ui-research").exists())

    def test_reinstall_uses_existing_skills_without_contacting_upstream(self):
        self.run_installer()
        Path(self.env["SUPER_BOARD_EMIL_TARBALL"]).unlink()
        self.run_installer()
        self.assertTrue((self.claude / "LICENSE").is_file())

    def test_invalid_archive_leaves_emil_skills_uninstalled(self):
        Path(self.env["SUPER_BOARD_EMIL_TARBALL"]).write_text("not an archive")
        self.run_installer(expected=1)
        self.assertFalse(self.claude.exists())
        self.assertNotIn("guard-animation.py", (self.root / ".claude/settings.json").read_text())

    def test_archive_path_escape_does_not_reach_the_project(self):
        make_archive(self.env["SUPER_BOARD_EMIL_TARBALL"],
                     {"skills/emil-design-eng/folder\\..\\..\\outside": b"unsafe"})
        self.run_installer(expected=1)
        self.assertFalse(self.claude.exists())


if __name__ == "__main__":
    unittest.main()
