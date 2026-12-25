"""Verify private Mode resources through both the installer and transactions."""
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

from skill_relationships import catalog, load_manifest, source_dir
from stack_state import apply_transaction, tree_digest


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
        self.target = self.home / ".agents/skills"
        self.target.mkdir(parents=True)
        self.wrapper = self.target / MODE
        self.receipt = None
        self.serial = 0

    def test_installed_mode_is_routable_without_public_internal_skill(self):
        cmd = [sys.executable, str(ROOT / "scripts/skill-package.py"), "install",
               "--target-dir", str(self.target), "--workflow", "charlies-stack", "--workflow", MODE]
        installed = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(installed.returncode, 0, installed.stderr)
        self.assertFalse((self.target / ENGINEERING).exists())
        router = self.target / "charlies-stack/scripts/routes.py"
        request = {"intent": {"invocation": "charlies-stack", "workflow": MODE},
                   "capabilities": {"harness": "codex", "available": ["delegation"],
                                    "resolved": {n: str(self.target / n) for n in (MODE, "charlies-stack")}}}
        def route():
            result = subprocess.run([sys.executable, "-IB", str(router)],
                                    input=json.dumps(request), capture_output=True, text=True)
            return json.loads(result.stdout)["status"]
        self.assertEqual(route(), "route")
        self.assertEqual(self.invoke("stack")["revision"], REVISION)
        (self.wrapper / "private/pstack.zip").write_bytes(b"modified")
        self.assertEqual(route(), "blocked")

    def change(self, name, *, remove=False):
        self.serial += 1
        live = self.target / name
        staged = self.home / str(self.serial) / name
        hashes = dict(self.receipt or {})
        if remove:
            del hashes[name]
        else:
            self.assertIn(name, set(self.entries), "no isolated Mode entry alongside engineering")
            shutil.copytree(source_dir(ROOT, self.entries[name]), staged)
            if name == MODE:
                from stack_mode import stage_mode
                stage_mode(staged, ROOT)
            hashes[name] = tree_digest(staged)
        apply_transaction(self.target, {
            "id": str(self.serial), "prior_receipt": self.receipt, "next_receipt": hashes,
            "operations": [{
                "name": name, "source": None if remove else str(staged),
                "before_hash": (self.receipt or {}).get(name), "after_hash": hashes.get(name),
                "backup": None,
            }],
        })
        self.receipt = hashes
        if not remove:
            shutil.rmtree(staged)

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
        from stack_mode import mode_root
        private = mode_root(self.target, REVISION)
        self.assertFalse(private.exists())
        public_entries = {p.parent.name for p in self.target.rglob("SKILL.md")}
        self.assertEqual(public_entries, {ENGINEERING, MODE})
        self.assertEqual(len(list(self.target.rglob("SKILL.md"))), 2)
        direct = self.invoke()
        self.assertEqual(direct["revision"], REVISION)
        self.assertEqual(self.entries[MODE]["source"]["revision"], REVISION)
        self.assertEqual(len(list(self.target.rglob("SKILL.md"))), 2)
        self.assertEqual(Path(direct["entry"]), private / "skills/charlies-workflow/SKILL.md")
        self.assertIn("Orchestrate", Path(direct["entry"]).read_text())
        self.assertFalse(private.is_relative_to(self.target))
        self.assertTrue(private.is_relative_to(self.home))
        self.assertEqual(private.stat().st_mode & 0o077, 0)
        engineering_journal = self.home / "output/workflow/demo/run-state.json"
        engineering_journal.parent.mkdir(parents=True)
        engineering_journal.write_text(json.dumps(before_engineering[1]))
        mode_journal = Path(direct["journal"])
        self.assertNotEqual(mode_journal, engineering_journal)
        self.assertEqual(mode_journal.parent, Path(direct["state"]).parent)
        self.assertFalse(mode_journal.is_relative_to(self.target))
        mode_journal.write_text("Await independent proof")
        self.pause_and_resume(direct)
        self.assertEqual(json.loads(engineering_journal.read_text()), before_engineering[1])
        self.assertEqual(tree_digest(self.wrapper), self.receipt[MODE])
        self.change(MODE, remove=True)
        self.assertEqual(before_engineering, self.engineering())
        self.change(ENGINEERING, remove=True)
        self.change(MODE)
        self.assertEqual(self.invoke("stack"), direct)
        self.change(ENGINEERING)
        self.assertEqual(before_engineering, self.engineering())
        self.change(ENGINEERING, remove=True)
        self.assertEqual(self.invoke(), direct)
        self.assertEqual(mode_journal.read_text(), "Await independent proof")
        self.assertFalse(self.state_command(direct, "status")["pause"])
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
        self.assertFalse((self.home / ".charlies-mode").exists())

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
        self.assertEqual(tree_digest(staged), tree_digest(self.wrapper))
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
        self.assertFalse((self.home / ".charlies-mode").exists())

    def test_private_paths_reject_links_and_extra_files(self):
        from stack_mode import mode_root
        self.change(MODE)
        base = self.home / ".charlies-mode"
        base.symlink_to(self.target, target_is_directory=True)
        self.invoke(success=False)
        base.unlink()
        paths = self.invoke()
        root = mode_root(self.target, REVISION)
        self.assertNotEqual(root, mode_root(self.home / "elsewhere", REVISION))
        with self.assertRaises(ValueError):
            mode_root(self.target, "../bad")
        unexpected = root / "extra"
        unexpected.write_text("not verified")
        self.invoke(success=False)
        unexpected.unlink()
        entry = Path(paths["entry"])
        entry.unlink()
        entry.symlink_to(ROOT / "packages/pstack/skills/charlies-workflow/SKILL.md")
        self.invoke(success=False)


if __name__ == "__main__":
    unittest.main()
