#!/usr/bin/env python3
"""Synthetic inventory and interpreted intents only. No model or harness execution."""

import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_skill_package import load_package_module

ROOT = Path(__file__).resolve().parents[1]
STACK = "charlies-stack"
DEV = "charlies-workflow"
MODE = "charlies-mode"
CONTENT = "charlies-content-workflow"
STUDIO = "tatirous-content-workflow"
SOCIAL = "charlies-social-publishing"
SOURCE = ROOT / "workflows" / STACK
INSTALLER = load_package_module()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


class StackRoutes(unittest.TestCase):
    def setUp(self):
        self.assertTrue((SOURCE / "scripts/routes.py").is_file(),
                        "Stack has no installed selection policy")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.target = self.root / "local skills"
        self.project = self.root / "project"
        self.project.mkdir()
        home = self.root / "home"
        home.mkdir()
        self.enterContext(patch.dict(os.environ, HOME=str(home)))
        self.stack = self.target / STACK
        self.script = self.stack / "scripts/routes.py"
        self.catalog = self.stack / "references/catalog.json"
        self.proof = self.target / ".charlies-workflow-skills/receipt.json"
        self.receipt = {
            "schema_version": 2, "package": "charlies-workflow-skills",
            "package_version": "1.1.0", "target_dir": str(self.target),
            "harness": "codex", "skills": [],
        }
        self.caps = {"harness": "codex", "resolved": {}, "available": ["delegation"]}
        self.entries = {}
        rules = json.loads((SOURCE / "references/routing.json").read_text())
        for name, rule in rules.items():
            self.entries[name] = {
                "name": name, "kind": "workflow", "routing": rule,
                "source": {"type": "repository-owned"}, "source_digest": "c" * 64,
                "activation": {"role": "explicit-entry", "implicit": False},
                "harnesses": ["codex"] if name in (MODE, SOCIAL) else ["codex", "claude", "cursor"],
                "capabilities": ["delegation"] if name == MODE else [],
                "dependencies": {"bundled": [], "external_required": [], "external_optional": []},
                "resources": [], "required_resources": [],
            }
        self.install(STACK)
        self.route = runpy.run_path(str(self.script))["route"]

    def install(self, name):
        path = self.target / name
        if name in (STACK, DEV):
            shutil.copytree(SOURCE if name == STACK else ROOT / "skills" / DEV, path)
        else:
            (path / "agents").mkdir(parents=True)
            (path / "SKILL.md").write_text(f"---\nname: {name}\n---\nSynthetic\n")
            (path / "agents/openai.yaml").write_text("policy:\n  allow_implicit_invocation: false\n")
        if name == STACK:
            write(self.catalog, {"entries": self.entries})
        self.caps["resolved"][name] = str(path)
        digest = INSTALLER.tree_digest(path)
        self.receipt["skills"].append({
            "name": name, "installed_digest": digest, "source_digest": "c" * 64,
            "source": self.entries[name]["source"], **self.entries[name]["dependencies"],
            "action": "created", "backup_digest": None, "backup_path": None,
        })
        write(self.proof, self.receipt)

    def refresh(self, name):
        record = next(item for item in self.receipt["skills"] if item["name"] == name)
        record["installed_digest"] = INSTALLER.tree_digest(self.target / name)
        write(self.proof, self.receipt)

    def ask(self, deliverable="feature", run=None, **intent):
        request = {"intent": {"invocation": STACK, "deliverable": deliverable, **intent},
                   "capabilities": self.caps}
        if run:
            request["run"] = run
        return self.route(request)

    def test_routes_respect_explicit_scope(self):
        cases = json.loads((ROOT / "evals/stack-routes.json").read_text())["cases"]
        for name in (DEV, MODE, CONTENT, STUDIO, SOCIAL):
            self.install(name)
        for language in ("es", "en"):
            samples = [case for case in cases if case["language"] == language]
            self.assertEqual(len(samples), 8)
            for case in samples:
                with self.subTest(goal=case["goal"]):
                    result = self.ask(**case["intent"])
                    for key in ("workflow", "status"):
                        self.assertEqual(result[key], case["expected"][key])
                    self.assertEqual(len(result["reason"].splitlines()), 1)
                    self.assertEqual(result.get("next"), case["intent"].get("next"))
                    if result["workflow"] == DEV:
                        self.assertIn(case["expected"]["exit"], result["reason"])
                    if case["intent"].get("benchmark"):
                        self.assertIn("reproducible measurements; no PR", result["reason"])
        self.assertEqual(self.ask()["workflow"], DEV)
        self.assertEqual(self.ask("caption")["status"], "direct")
        self.assertEqual(self.ask(invocation=None)["status"], "inactive")
        self.assertEqual(self.ask(workflow=MODE, exclude=[MODE])["status"], "clarify")
        self.assertEqual(self.ask(exclude=[DEV])["status"], "clarify")
        self.assertEqual(self.ask("video", next="publish", exclude=[SOCIAL])["status"], "clarify")
        self.assertEqual(self.ask(workflow=STACK)["status"], "blocked")
        for issue in ("deliverable", "cost", "external"):
            ambiguous = self.ask(ambiguity=issue)
            self.assertEqual(ambiguous["status"], "clarify")
            self.assertEqual(ambiguous["reason"].count("?"), 1)
        self.caps["prefer_mode"] = True
        self.assertEqual(self.ask()["workflow"], MODE)
        self.assertEqual(self.ask(workflow=DEV)["workflow"], DEV)
        self.assertEqual(self.ask(exclude=[MODE])["workflow"], DEV)
        self.assertEqual(self.ask("video")["workflow"], CONTENT)
        self.caps["available"] = []
        self.assertIn("delegation", self.ask(workflow=MODE)["missing"])
        self.caps["resolved"][DEV] = str(self.root / DEV)
        self.assertEqual(self.ask(workflow=DEV)["status"], "blocked")

    def test_live_inventory_and_isolated_cli(self):
        missing = self.ask("video")
        self.assertEqual(missing["status"], "blocked")
        self.assertIn("--workflow charlies-content-workflow", missing["install_hint"])
        self.assertIn(str(self.target), missing["install_hint"])
        self.install(DEV)
        request = {"intent": {"invocation": STACK, "deliverable": "feature"},
                   "capabilities": self.caps}
        result = subprocess.run(
            [sys.executable, "-IB", str(self.script)], cwd=self.project, check=True,
            input=json.dumps(request), capture_output=True, text=True,
        )
        self.assertEqual(json.loads(result.stdout)["workflow"], DEV)
        self.install(CONTENT)
        self.assertEqual(self.ask("video")["status"], "route")
        self.receipt["skills"].pop()
        write(self.proof, self.receipt)
        self.assertEqual(self.ask("video")["status"], "blocked")  # manual copy
        shutil.rmtree(self.target / CONTENT)
        self.caps["resolved"].pop(CONTENT)
        self.assertTrue(self.ask("video")["install_hint"])
        self.assertEqual(self.ask()["status"], "route")
        shutil.rmtree(self.stack)
        self.receipt["skills"].pop(0)
        write(self.proof, self.receipt)
        self.assertEqual(self.ask(invocation=DEV)["status"], "inactive")
        self.assertIn("explicit", (self.target / DEV / "SKILL.md").read_text())
        self.install(STACK)
        self.assertEqual(self.ask()["status"], "route")

    def test_installed_router_and_engineering(self):
        shutil.rmtree(self.stack)
        self.proof.unlink()
        subprocess.run(
            [sys.executable, str(ROOT / "scripts/skill-package.py"), "install",
             "--target-dir", str(self.target), "--workflow", DEV, "--workflow", STACK],
            cwd=self.project, check=True, capture_output=True,
        )
        self.receipt = json.loads(self.proof.read_text())
        self.assertTrue(self.catalog.is_file())
        self.caps["resolved"][DEV] = str(self.target / DEV)
        self.assertEqual(self.ask()["status"], "route")
        record = next(item for item in self.receipt["skills"] if item["name"] == DEV)
        for key, bad in (("source_digest", "f" * 64), ("source", {"type": "other"}),
                         ("bundled", [])):
            with self.subTest(key=key):
                original, record[key] = record[key], bad
                write(self.proof, self.receipt)
                self.assertEqual(self.ask()["status"], "blocked")
                record[key] = original
        write(self.proof, self.receipt)
        (self.target / "test-driven-development/testing-anti-patterns.md").unlink()
        self.assertEqual(self.ask()["status"], "blocked")

    def test_malformed_capabilities_and_unverified_master_fail_closed(self):
        self.install(MODE)
        self.install(CONTENT)
        self.install(SOCIAL)
        self.caps["available"] = {"delegation": False}
        self.assertEqual(self.ask(workflow=MODE)["status"], "blocked")
        self.caps["available"] = []
        run = {"id": "video", "project": str(self.project), "goal": "Produce then publish",
               "scope": "video", "artifacts": {}}
        self.assertEqual(self.ask("video", next="publish", run=run)["status"], "route")
        self.assertEqual(self.ask("publish", advance=True, run=run)["status"], "blocked")
        run["artifacts"] = {"master": "a" * 64}
        self.assertEqual(self.ask("publish", advance=True, run=run)["status"], "route")

    def test_receipt_location_identity_and_adapter(self):
        self.install(DEV)
        for field, value in (("schema_version", 1), ("target_dir", str(self.root)),
                             ("package", "other"), ("harness", "cursor")):
            write(self.proof, {**self.receipt, field: value})
            self.assertEqual(self.ask()["status"], "blocked", field)
        write(self.proof, {**self.receipt, "skills": self.receipt["skills"] * 2})
        self.assertEqual(self.ask()["status"], "blocked")
        self.proof.unlink()
        self.assertEqual(self.ask()["status"], "blocked")
        self.receipt["harness"] = self.caps["harness"] = "claude"
        write(self.proof, self.receipt)
        self.assertEqual(self.ask()["status"], "blocked")
        for name in (STACK, DEV):
            INSTALLER.adapt_explicit_skill(self.target / name, "claude", False)
            self.refresh(name)
        self.assertEqual(self.ask()["status"], "route")
        self.install(MODE)
        self.assertEqual(self.ask(workflow=MODE)["status"], "blocked")
        self.caps["resolved"].pop(DEV)
        self.assertEqual(self.ask()["status"], "blocked")

    def test_tree_identity_rechecked_for_router_workflow_and_dependencies(self):
        self.install(DEV)
        self.entries[DEV]["dependencies"]["bundled"] = ["support"]
        self.receipt["skills"][-1]["bundled"] = ["support"]
        self.entries["support"] = {**self.entries[CONTENT], "name": "support", "kind": "helper"}
        write(self.catalog, {"entries": self.entries})
        self.assertEqual(self.ask()["status"], "blocked")
        self.refresh(STACK)
        self.assertEqual(self.ask()["status"], "blocked")
        self.install("support")
        self.assertEqual(self.ask()["status"], "route")
        helper = self.target / "support/SKILL.md"
        helper.chmod(0o755)
        self.assertEqual(self.ask()["status"], "blocked")
        self.refresh("support")
        guide = self.target / DEV / "references/helper-loading.md"
        guide.write_text("modified")
        self.assertEqual(self.ask()["status"], "blocked")
        guide.unlink()
        guide.symlink_to(helper)
        self.refresh(DEV)
        self.assertEqual(self.ask()["status"], "blocked")

    def test_private_resources_required_and_optional_capabilities(self):
        self.install(CONTENT)
        key = "packages/common"
        self.entries[CONTENT].update(resources=[key], capabilities=["editor"])
        self.entries[CONTENT]["routing"]["optional_capabilities"] = ["transcription"]
        self.entries[CONTENT]["dependencies"]["external_required"] = [{"name": "tool", "version": "1"}]
        self.receipt["skills"][-1].update(self.entries[CONTENT]["dependencies"])
        write(self.catalog, {"entries": self.entries})
        self.refresh(STACK)
        resource = self.proof.parent / "resources" / key
        write(resource / "guide.json", {})
        self.receipt["resources"] = {key: {"path": str(resource),
                                            "installed_digest": INSTALLER.tree_digest(resource)}}
        write(self.proof, self.receipt)
        self.assertIn("editor", self.ask("video")["missing"])
        self.caps.update(available=["editor"], external={"tool": "2"})
        self.assertEqual(self.ask("video")["status"], "blocked")
        self.caps["external"]["tool"] = "1"
        result = self.ask("video")
        self.assertEqual(result["status"], "route")
        self.assertEqual(result["missing"], ["transcription"])
        write(resource / "guide.json", {"modified": True})
        self.assertEqual(self.ask("video")["status"], "blocked")

    def test_engineering_to_demo_resume_and_head_change(self):
        self.install(DEV)
        self.install(CONTENT)
        self.install(MODE)
        run = {"id": "demo", "project": str(self.project), "goal": "Fix and demonstrate",
               "scope": "local only", "artifacts": {"head": "a" * 40},
               "decisions": {"format": "vertical"}, "evidence": {"tests": "passed"},
               "approvals": {"review": True}, "pending": ["demo QA"]}
        result = self.ask(next="video", run=run)
        self.assertEqual(result["workflow"], DEV)
        path = Path(result["handoff"])
        self.assertTrue(path.is_relative_to(Path.home()))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        state = json.loads(path.read_text())
        self.assertEqual(state["version"], "1.1.0")
        self.assertEqual(state["owner"], DEV)
        self.assertEqual(state["reason"], result["reason"])
        self.caps["prefer_mode"] = True
        resume = {key: run[key] for key in ("id", "project", "artifacts", "scope")}
        self.assertEqual(self.ask(run=resume)["workflow"], DEV)
        self.assertEqual(self.ask("video", run=resume, advance=True)["workflow"], CONTENT)
        state = json.loads(path.read_text())
        self.assertEqual(state["owner"], CONTENT)
        self.assertEqual(state["decisions"], run["decisions"])
        self.assertEqual(state["evidence"], run["evidence"])
        self.assertEqual(state["pending"], run["pending"])
        self.assertEqual(self.ask(run=resume, advance=True)["status"], "blocked")
        resume["artifacts"] = {"head": "b" * 40}
        self.assertEqual(self.ask("video", run=resume)["workflow"], CONTENT)
        state = json.loads(path.read_text())
        self.assertFalse(state["evidence"])
        self.assertFalse(state["approvals"])
        self.assertEqual(state["decisions"], run["decisions"])
        self.assertEqual(self.ask("video", run={**resume, "scope": "deploy"})["status"], "clarify")

    def test_ignored_output_and_master_invalidation(self):
        self.install(CONTENT)
        self.install(SOCIAL)
        subprocess.run(["git", "init", "-q"], cwd=self.project, check=True)
        (self.project / ".gitignore").write_text("output/charlies-stack/\n")
        run = {"id": "social", "project": str(self.project), "goal": "Produce then publish",
               "scope": "video", "artifacts": {"master": "a" * 64}}
        result = self.ask("video", next="publish", run=run)
        path = Path(result["handoff"])
        self.assertEqual(path, self.project / "output/charlies-stack/social/handoff.json")
        self.assertEqual(self.ask("publish", advance=True, run=run)["workflow"], SOCIAL)
        self.ask("publish", run={**run, "evidence": {"qa": True}, "approvals": {"publish": True}})
        self.assertTrue(json.loads(path.read_text())["approvals"])
        run["artifacts"] = {"master": "b" * 64}
        self.assertEqual(self.ask("publish", run=run)["status"], "route")
        state = json.loads(path.read_text())
        self.assertFalse(state["approvals"])
        self.assertFalse(state["evidence"])
        self.assertEqual(self.ask("publish", run={**run, "external": "uncertain"})["status"], "blocked")
        self.assertEqual(self.ask("publish", run=run)["status"], "blocked")
        self.assertEqual(self.ask("publish", run={**run, "id": "../escape"})["status"], "blocked")

    def test_resume_keeps_exclusions_and_drops_superseded_approval(self):
        for name in (DEV, MODE, CONTENT):
            self.install(name)
        run = {"id": "two", "project": str(self.project), "goal": "Video and feature",
               "scope": "local", "artifacts": {}, "decisions": {"format": "vertical"},
               "approvals": {"format": "vertical"}}
        result = self.ask("video", next="feature", exclude=[MODE], run=run)
        path = Path(result["handoff"])
        self.caps["prefer_mode"] = True
        run["decisions"] = {"format": "square"}
        self.assertEqual(self.ask("feature", advance=True, run=run)["workflow"], DEV)
        self.assertFalse(json.loads(path.read_text())["approvals"])


if __name__ == "__main__":
    unittest.main()
