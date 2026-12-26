"""Exercise private Mode resources through the real package CLI."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from skill_relationships import catalog, load_manifest
from stack_state import tree_digest


ROOT = Path(__file__).resolve().parents[1]
MODE = "charlies-mode"
ENGINEERING = "charlies-workflow"
REVISION = "dfb45595d31ea5ab77164703fce60982b64c6ecb"


class ModeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.enterContext(patch.dict(os.environ, HOME=str(self.home), GIT_CONFIG_NOSYSTEM="1"))
        self.entries = catalog(load_manifest(ROOT))["entries"]
        self.project = self.home / "project"
        self.target = self.project / ".agents/skills"
        self.target.mkdir(parents=True)
        self.wrapper = self.target / MODE
        self.receipt = self.target / ".charlies-workflow-skills/receipt.json"
        self.base = self.target.parent / ".charlies-mode"

    def change(self, name, command="install", *, success=True, checkout=ROOT):
        cmd = [sys.executable, "-B", str(checkout / "scripts/skill-package.py"),
               command, "--scope", "project",
               "--project-dir", str(self.project), "--harness", "codex", "--workflow", name]
        result = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, success, result.stderr or result.stdout)
        return result.stderr

    def records(self):
        return {item["name"]: item for item in json.loads(self.receipt.read_text())["skills"]}

    def test_standalone_pickup_is_bound_to_receipt_not_home(self):
        self.change(MODE)
        self.assertEqual(list(self.records()), [MODE])
        paths = self.invoke()
        journal = Path(paths["journal"])
        journal.write_text("private")
        with patch.dict(os.environ, HOME=str(self.home / "changed")):
            self.assertEqual(self.invoke(), paths)
        self.assertEqual(journal.read_text(), "private")
        record = self.records()[MODE]
        root = Path(record["mode_root"])
        self.assertTrue(root.is_relative_to(self.base))
        self.assertEqual(root / "skills/charlies-workflow/SKILL.md", Path(paths["entry"]))
        self.assertEqual(root.parent / "runs/demo/handoff.md", journal)
        self.assertEqual(record["archive_sha256"], paths["digest"])
        self.change(MODE, "uninstall")
        self.assertFalse(self.wrapper.exists())
        self.assertFalse(self.receipt.exists())
        self.assertEqual(journal.read_text(), "private")

    def test_update_blocks_unpinned_mode_without_abandoning_journals(self):
        self.change(MODE)
        receipt = json.loads(self.receipt.read_text())
        record = receipt["skills"][0]
        record["source"].pop("archive_sha256")
        record.pop("archive_sha256")
        root = Path(record.pop("mode_root"))
        legacy = self.home / ".charlies-mode" / root.relative_to(self.base)
        journal = legacy.parent / "runs/demo/handoff.md"
        journal.parent.mkdir(parents=True)
        journal.write_text("private")
        original = json.dumps(receipt)
        self.receipt.write_text(original)

        error = self.change(MODE, "update", success=False)
        for hint in ("$HOME/.charlies-mode", "back up", "uninstall", "reinstall"):
            self.assertIn(hint, error)
        self.assertEqual(self.receipt.read_text(), original)
        self.assertEqual(tree_digest(self.wrapper), record["installed_digest"])
        self.assertEqual(journal.read_text(), "private")
        self.assertFalse(self.base.exists())

    def test_pickup_rejects_receipt_drift(self):
        self.change(MODE)
        original = self.receipt.read_bytes()
        for field, value in (("mode_root", str(self.home / "redirect")),
                             ("archive_sha256", "0" * 64), ("target_dir", str(self.home))):
            with self.subTest(field=field):
                receipt = json.loads(original)
                (receipt if field == "target_dir" else receipt["skills"][0])[field] = value
                self.receipt.write_text(json.dumps(receipt))
                self.invoke(success=False)
                self.change(MODE, "update", success=False)
        self.assertFalse(self.base.exists())
        self.assertFalse((self.home / "redirect").exists())

    def test_public_project_pins_fallback_and_never_switches_to_new_ignore(self):
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        self.change(MODE)
        paths = self.invoke()
        journal = Path(paths["journal"])
        self.assertFalse(journal.is_relative_to(self.project))
        journal.write_text("private")
        (self.project / ".gitignore").write_text(".agents/.charlies-mode/\n")
        with patch.dict(os.environ, HOME=str(self.home / "changed")):
            self.assertEqual(self.invoke(), paths)
            self.change(MODE, "update")
            self.assertEqual(self.invoke(), paths)
        self.assertFalse(self.base.exists())

    def test_git_global_ignore_cannot_change_mode_storage_across_homes(self):
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        # Case-insensitive filesystems may set a local override at git init.
        subprocess.run(["git", "-C", str(self.project), "config", "--unset-all", "core.ignoreCase"])
        (self.project / ".gitignore").write_text(".CHARLIES-MODE/\n")
        (self.home / ".gitconfig").write_text("[core]\n\texcludesFile = ~/ignore\n\tignoreCase = true\n")
        (self.home / "ignore").write_text(".charlies-mode/\n")
        self.change(MODE)
        paths = self.invoke()
        journal = Path(paths["journal"])
        journal.write_text("private")
        with patch.dict(os.environ, HOME=str(self.home / "changed")):
            self.assertEqual(self.invoke(), paths)
            self.change(MODE, "update")
            self.assertEqual(self.invoke(), paths)
        self.assertFalse(journal.is_relative_to(self.project))
        self.assertEqual(journal.read_text(), "private")

    def test_git_sibling_requires_ignored_and_untracked_storage(self):
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        ignore = self.project / ".gitignore"
        ignore.write_text(".agents/.charlies-mode/\n")
        self.change(MODE)
        journal = Path(self.invoke()["journal"])
        self.assertTrue(journal.is_relative_to(self.base))
        journal.write_text("private")
        subprocess.run(["git", "-C", str(self.project), "check-ignore", "-q", str(journal)],
                       check=True)
        ignore.unlink()
        self.invoke(success=False)
        ignore.write_text(".agents/.charlies-mode/\n")
        marker = self.base / "tracked"
        marker.touch()
        subprocess.run(["git", "-C", str(self.project), "add", "-f", str(marker)], check=True)
        self.invoke(success=False)
        self.assertEqual(journal.read_text(), "private")

    def update_mode_build(self):
        from stack_mode import ARCHIVE_SHA256, _build_archive

        checkout = self.home / "next"
        for folder in ("scripts", "workflows/charlies-mode", "packages/pstack"):
            shutil.copytree(ROOT / folder, checkout / folder, ignore=shutil.ignore_patterns("__pycache__"))
        for file in ("LICENSE", "THIRD_PARTY_NOTICES.md", "manifest.json"):
            shutil.copyfile(ROOT / file, checkout / file)
        with (checkout / "packages/pstack/docs/run-state.md").open("a") as doc:
            doc.write("\nFixture build.\n")
        digest = sha256(_build_archive(checkout)).hexdigest()
        script = checkout / "scripts/stack_mode.py"
        script.write_text(script.read_text().replace(ARCHIVE_SHA256, digest))
        error = self.change(MODE, "update", checkout=checkout, success=False)
        self.assertIn("Mode resource build mismatch", error)
        manifest = load_manifest(checkout)
        entry = next(item for item in manifest["skills"] if item["name"] == MODE)
        entry["source"]["archive_sha256"] = digest
        (checkout / "manifest.json").write_text(json.dumps(manifest))
        self.change(MODE, "update", checkout=checkout)
        return digest

    def test_installed_mode_is_routable_without_public_internal_skill(self):
        cmd = [sys.executable, str(ROOT / "scripts/skill-package.py"), "install",
               "--target-dir", str(self.target), "--workflow", "charlies-stack", "--workflow", MODE]
        installed = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(installed.returncode, 0, installed.stderr)
        self.assertFalse((self.target / ENGINEERING).exists())
        router = self.target / "charlies-stack/scripts/routes.py"
        request = {"intent": {"invocation": "charlies-stack", "deliverable": "feature"},
                   "capabilities": {"harness": "codex", "available": ["delegation"], "prefer_mode": True,
                                    "resolved": {n: str(self.target / n) for n in (MODE, "charlies-stack")}}}
        def route():
            result = subprocess.run([sys.executable, "-IB", str(router)],
                                    input=json.dumps(request), capture_output=True, text=True)
            return json.loads(result.stdout)["status"]
        self.assertEqual(route(), "route")
        self.assertIn("prefer_mode: true", (self.wrapper / "SKILL.md").read_text())
        self.invoke("stack", delegation=False, success=False)
        self.assertEqual(self.invoke("stack")["revision"], REVISION)
        index = json.loads((router.parents[1] / "references/catalog.json").read_text())
        archive = self.wrapper / "private/pstack.zip"
        self.assertEqual(index["entries"][MODE]["source"]["archive_sha256"],
                         sha256(archive.read_bytes()).hexdigest())
        original = archive.read_bytes()
        archive.write_bytes(b"modified")
        self.assertEqual(route(), "blocked")
        archive.write_bytes(original)
        before = self.records()[MODE]
        digest = self.update_mode_build()
        after = self.records()[MODE]
        self.assertEqual(after["source_digest"], before["source_digest"])
        self.assertEqual(after["source"]["revision"], REVISION)
        self.assertNotEqual(after["mode_root"], before["mode_root"])
        self.assertEqual(self.invoke()["digest"], digest)
        self.assertEqual(after["source"]["archive_sha256"], digest)
        self.assertEqual(route(), "blocked")

    def invoke(self, origin="direct", harness="codex", delegation=True, run_id="demo",
               success=True):
        args = [sys.executable, "-IB", str(self.wrapper / "scripts/stack_mode.py"),
                "--explicit", origin, "--harness", harness, "--run-id", run_id]
        if delegation:
            args.append("--delegation")
        result = subprocess.run(args, cwd=self.home, capture_output=True, text=True)
        if not success:
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def engineering(self):
        skill = self.target / ENGINEERING
        self.assertIn("output/workflow/<run-id>/run-state.json", (skill / "SKILL.md").read_text())
        template = skill / "assets/run-state-template.json"
        return tree_digest(skill), json.loads(template.read_text())

    def test_mode_cannot_shadow_engineering(self):
        marker = self.home / "bootstrap"
        for tool in ("bun", "bunx", "npm", "npx", "curl"):
            trap = self.home / tool
            trap.write_text('#!/bin/sh\ntouch "$HOME/bootstrap"\nexit 1\n')
            trap.chmod(0o700)
        self.enterContext(patch.dict(os.environ, PATH=str(self.home) + os.pathsep + os.environ["PATH"]))
        self.change(ENGINEERING)
        before_engineering = self.engineering()
        self.change(MODE)
        private = Path(self.records()[MODE]["mode_root"])
        self.assertFalse(private.exists())
        public_entries = set(self.target.glob("*/SKILL.md"))
        self.assertEqual({p.parent.name for p in public_entries}, self.records().keys())
        direct = self.invoke()
        self.assertEqual(direct["revision"], REVISION)
        self.assertEqual(self.entries[MODE]["source"]["revision"], REVISION)
        self.assertEqual(set(self.target.rglob("SKILL.md")), public_entries)
        self.assertEqual(Path(direct["entry"]), private / "skills/charlies-workflow/SKILL.md")
        self.assertIn("Orchestrate", Path(direct["entry"]).read_text())
        self.assertFalse(private.is_relative_to(self.target))
        self.assertTrue(private.is_relative_to(self.home))
        self.assertEqual(private.stat().st_mode & 0o077, 0)
        engineering_journal = self.project / "output/workflow/demo/run-state.json"
        engineering_journal.parent.mkdir(parents=True)
        engineering_journal.write_text(json.dumps(before_engineering[1]))
        mode_journal = Path(direct["journal"])
        self.assertNotEqual(mode_journal, engineering_journal)
        self.assertEqual(mode_journal.parent, Path(direct["state"]).parent)
        self.assertFalse(mode_journal.is_relative_to(self.target))
        mode_journal.write_text("Await independent proof")
        self.pause_and_resume(direct)
        self.assertEqual(json.loads(engineering_journal.read_text()), before_engineering[1])
        self.assertEqual(tree_digest(self.wrapper), self.records()[MODE]["installed_digest"])
        self.change(MODE, "uninstall")
        self.assertFalse(self.wrapper.exists())
        self.assertNotIn(MODE, self.records())
        self.assertEqual(before_engineering, self.engineering())
        self.assertEqual(json.loads(engineering_journal.read_text()), before_engineering[1])
        self.change(ENGINEERING, "uninstall")
        self.assertFalse(self.receipt.exists())
        self.change(MODE)
        self.assertEqual(self.invoke("stack"), direct)
        self.change(ENGINEERING)
        self.assertEqual(before_engineering, self.engineering())
        self.change(ENGINEERING, "uninstall")
        self.assertFalse((self.target / ENGINEERING).exists())
        self.assertEqual(list(self.records()), [MODE])
        self.assertEqual(self.invoke(), direct)
        self.assertEqual(mode_journal.read_text(), "Await independent proof")
        self.assertFalse(self.state_command(direct, "status")["pause"])
        self.change(MODE, "uninstall")
        self.assertFalse(self.receipt.exists())
        self.assertEqual(mode_journal.read_text(), "Await independent proof")
        self.assertFalse(marker.exists())

    def state_command(self, paths, command, payload=None):
        args = [sys.executable, "-IB", paths["controller"], "--state", paths["state"], command]
        if payload is not None:
            data = self.home / "input.json"
            data.write_text(json.dumps(payload))
            args.extend(["--input", str(data)])
        result = subprocess.run(args, cwd=self.home, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def pause_and_resume(self, paths):
        repo = self.home / "repo"
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=Fixture",
                        "-c", "user.email=test@example.invalid", "commit", "--allow-empty",
                        "--no-gpg-sign", "-qm", "fixture"], check=True)
        evidence = self.home / "approval"
        evidence.write_text("Fixture approved")
        self.state_command(paths, "init", {
            "repo": str(repo), "goal": "verify", "author": "fixture", "model": "requested",
            "effort": "high", "spec": str(evidence), "plan": str(evidence),
            "approval_evidence": str(evidence), "required_checks": ["unit"],
            "terminal_destination": "local", "standing_restrictions": [],
        })
        self.state_command(paths, "candidate")
        paused = self.state_command(paths, "pause", {"reason": "hold"})
        with patch.dict(os.environ, HOME=str(self.home / "changed")):
            resumed = self.invoke("stack")
        self.assertEqual(paths, resumed)
        status = self.state_command(resumed, "status")
        self.assertEqual(status["pause"]["pause_id"], paused["pause_id"])
        self.assertEqual(status["model"], "requested")
        approval = self.home / "resume"
        approval.write_text("Resume this hold")
        self.state_command(resumed, "resume", {"pause_id": paused["pause_id"],
                                                "evidence": str(approval)})

    def test_requires_codex_and_explicit_delegation(self):
        self.change(MODE)
        self.assertEqual(self.entries[MODE]["harnesses"], ["codex"])
        for origin in ("direct", "stack"):
            self.assertIn("delegation", self.invoke(origin, delegation=False, success=False))
            self.invoke(origin, harness="claude", success=False)
        self.invoke("implicit", success=False)
        self.invoke(run_id="../escape", success=False)
        self.assertFalse(self.base.exists())

    def test_only_pinned_files_are_staged(self):
        from stack_mode import stage_mode
        root = self.home / "checkout"
        package = root / "packages/pstack"
        shutil.copytree(ROOT / "packages/pstack", package)
        cache = package / "skills/charlies-workflow/scripts/__pycache__"
        cache.mkdir(exist_ok=True)
        (cache / "state.pyc").write_bytes(b"cache")
        (package / "unexpected").write_text("not for distribution")
        self.change(MODE)
        staged = self.home / "staged"
        shutil.copytree(ROOT / "workflows/charlies-mode", staged)
        stage_mode(staged, root)
        self.assertEqual((staged / "private/pstack.zip").read_bytes(),
                         (self.wrapper / "private/pstack.zip").read_bytes())
        with zipfile.ZipFile(staged / "private/pstack.zip") as archive:
            self.assertIn("LICENSE", archive.namelist())
            self.assertIn("PROVENANCE.md", archive.namelist())
            self.assertFalse(any("__pycache__" in p or p.startswith("tests/")
                                 or p == "unexpected" for p in archive.namelist()))
        license_path = package / "LICENSE"
        for condition in ("changed", "missing", "link"):
            with self.subTest(condition=condition):
                if condition == "changed":
                    license_path.write_text("different")
                elif condition == "missing":
                    license_path.unlink()
                else:
                    license_path.symlink_to(ROOT / "packages/pstack/LICENSE")
                fresh = self.home / condition
                shutil.copytree(ROOT / "workflows/charlies-mode", fresh)
                with self.assertRaises(ValueError):
                    stage_mode(fresh, root)
                self.assertFalse((fresh / "private").exists())

    def test_archive_is_verified_even_on_pickup(self):
        self.change(MODE)
        archive = self.wrapper / "private/pstack.zip"
        data = archive.read_bytes()
        archive.unlink()
        self.invoke(success=False)
        archive.write_bytes(data)
        paths = self.invoke()
        with zipfile.ZipFile(archive, "a") as altered:
            altered.writestr("../escape", b"changed")
        self.invoke(success=False)
        self.assertFalse(list(self.home.rglob("escape")))
        archive.write_bytes(data)
        controller = Path(paths["controller"])
        controller.write_text("different")
        self.invoke(success=False)
        self.assertEqual(controller.read_text(), "different")

    def test_revision_is_bound_to_verified_archive(self):
        self.change(MODE)
        with zipfile.ZipFile(self.wrapper / "private/pstack.zip") as archive:
            self.assertEqual(archive.comment.decode(), REVISION)
        from stack_mode import _prepare
        with patch("stack_mode.REVISION", "a" * 40), self.assertRaises(ValueError):
            _prepare(self.wrapper, "demo")
        self.assertFalse(self.base.exists())

    def test_private_paths_reject_links_and_extra_files(self):
        self.base.symlink_to(self.target, target_is_directory=True)
        self.change(MODE, success=False)
        self.base.unlink()
        self.change(MODE)
        self.base.symlink_to(self.target, target_is_directory=True)
        self.invoke(success=False)
        self.base.unlink()
        paths = self.invoke()
        from stack_state import mode_root
        root = mode_root(self.target, REVISION, paths["digest"])
        self.assertNotEqual(root, mode_root(self.target.parent / "elsewhere", REVISION, paths["digest"]))
        with self.assertRaises(ValueError):
            mode_root(self.target, "../bad", paths["digest"])
        unexpected = root / "extra"
        unexpected.write_text("not verified")
        self.invoke(success=False)
        unexpected.unlink()
        entry = Path(paths["entry"])
        entry.unlink()
        entry.symlink_to(ROOT / "packages/pstack/skills/charlies-workflow/SKILL.md")
        self.invoke(success=False)

    def test_private_run_cannot_become_a_public_checkout_or_link(self):
        self.change(MODE)
        run = Path(self.invoke()["journal"]).parent
        outside = self.home / "outside"
        run.rename(outside)
        run.symlink_to(outside, target_is_directory=True)
        self.invoke(success=False)
        run.unlink()
        outside.rename(run)
        subprocess.run(["git", "init", "-q", str(run)], check=True)
        self.invoke(success=False)


if __name__ == "__main__":
    unittest.main()
