#!/usr/bin/env python3
"""Synthetic inventory and interpreted intents only. No model or harness execution."""

import contextlib
import hashlib
import io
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


def catalog_digest(entry):
    metadata = entry.copy()
    metadata.pop("source_digest", None)
    return hashlib.sha256(json.dumps(metadata, sort_keys=True).encode()).hexdigest()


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
            "harness": "codex", "skills": [], "resolved_skills": [],
        }
        self.caps = {"harness": "codex", "resolved": {}, "available": ["delegation"]}
        self.entries = {}
        for entry in INSTALLER.load_manifest(ROOT)["skills"]:
            if entry["kind"] != "workflow":
                continue
            name, rule = entry["name"], entry["routing"]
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
        self.receipt["resolved_skills"].append(name)
        self.receipt["skills"].append({
            "name": name, "installed_digest": digest, "source_digest": "c" * 64,
            "catalog_digest": catalog_digest(self.entries[name]),
            "source": self.entries[name]["source"], **self.entries[name]["dependencies"],
            "action": "created", "backup_digest": None, "backup_path": None,
        })
        write(self.proof, self.receipt)

    def refresh(self, name):
        record = next(item for item in self.receipt["skills"] if item["name"] == name)
        record["installed_digest"] = INSTALLER.tree_digest(self.target / name)
        record["catalog_digest"] = catalog_digest(self.entries[name])
        write(self.proof, self.receipt)

    def ask(self, deliverable="feature", run=None, **intent):
        request = {"intent": {"invocation": STACK, "deliverable": deliverable, **intent},
                   "capabilities": self.caps}
        if run:
            request["run"] = run
        return self.route(request)

    def test_mode_archive_must_match_catalog_even_when_receipt_matches_files(self):
        archive = self.target / MODE / "private/pstack.zip"
        archive.parent.mkdir(parents=True)
        archive.write_bytes(b"fixture")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.entries[MODE]["resources"] = ["packages/pstack"]
        self.entries[MODE]["source"]["archive_sha256"] = digest
        write(self.catalog, {"entries": self.entries})
        self.refresh(STACK)
        self.install(MODE)
        record = self.receipt["skills"][-1]
        record["archive_sha256"] = digest
        self.refresh(MODE)
        self.assertEqual(self.ask(workflow=MODE)["status"], "route")

        record["archive_sha256"] = "0" * 64
        self.refresh(MODE)
        self.assertEqual(self.ask(workflow=MODE)["status"], "blocked")

        record["archive_sha256"] = digest
        archive.write_bytes(b"different build")
        self.refresh(MODE)
        self.assertEqual(self.ask(workflow=MODE)["status"], "blocked")

        record["archive_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.refresh(MODE)
        self.assertEqual(self.ask(workflow=MODE)["status"], "blocked")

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
        self.receipt["resolved_skills"].pop()
        write(self.proof, self.receipt)
        self.assertEqual(self.ask("video")["status"], "blocked")  # manual copy
        shutil.rmtree(self.target / CONTENT)
        self.caps["resolved"].pop(CONTENT)
        self.assertTrue(self.ask("video")["install_hint"])
        self.assertEqual(self.ask()["status"], "route")
        shutil.rmtree(self.stack)
        self.receipt["skills"].pop(0)
        self.receipt["resolved_skills"].pop(0)
        write(self.proof, self.receipt)
        self.assertEqual(self.ask(invocation=DEV)["status"], "inactive")
        self.assertIn("explicit", (self.target / DEV / "SKILL.md").read_text())
        self.install(STACK)
        self.assertEqual(self.ask()["status"], "route")

    def install_engineering_and_stack(self):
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

    def test_engineering_resumes_after_ui_search(self):
        self.install_engineering_and_stack()
        run = {"id": "ui", "project": str(self.project), "scope": "local", "artifacts": {}}
        first = self.ask(run={**run, "goal": "Improve the form"})
        self.assertEqual(first["workflow"], DEV)
        scripts = self.target / "ui-ux-pro-max/scripts"
        result = subprocess.run(
            [sys.executable, "-E", str(scripts / "search.py"), "glassmorphism", "--domain", "style"],
            cwd=self.project, check=True, capture_output=True, text=True,
        )
        self.assertIn("### Result 1", result.stdout)
        resumed = self.ask(run=run)
        self.assertEqual(resumed["status"], "route", resumed)
        self.assertEqual(resumed["workflow"], DEV)
        self.assertFalse((scripts / "__pycache__").exists())

    def test_installed_router_and_engineering(self):
        self.install_engineering_and_stack()
        entries = json.loads(self.catalog.read_text())["entries"]
        for item in self.receipt["skills"]:
            self.assertEqual(item.get("catalog_digest"), catalog_digest(entries[item["name"]]))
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

    def update(self, workflow):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = INSTALLER.main(["update", "--target-dir", str(self.target), "--workflow", workflow])
        self.assertEqual(code, 0, output.getvalue())
        self.receipt = json.loads(self.proof.read_text())

    def test_manifest_only_workflow_update_requires_matching_stack_catalog(self):
        self.install_engineering_and_stack()
        manifest = INSTALLER.load_manifest(ROOT)
        entry = next(item for item in manifest["skills"] if item["name"] == DEV)
        entry["capabilities"].append("sandbox")
        with patch.object(INSTALLER, "load_manifest", return_value=manifest):
            self.update(DEV)
            self.assertEqual(self.ask()["status"], "blocked")
            self.caps["available"].append("sandbox")
            self.assertEqual(self.ask()["status"], "blocked")
            self.update(STACK)
        self.assertEqual(self.ask()["workflow"], DEV)
        self.caps["available"].remove("sandbox")
        self.assertEqual(self.ask()["missing"], ["sandbox"])

    def test_unpinned_migrated_dependency_requires_explicit_update(self):
        self.install_engineering_and_stack()
        helper = next(item for item in self.receipt["skills"] if item["name"] == "test-driven-development")
        helper.pop("catalog_digest", None)
        write(self.proof, self.receipt)
        blocked = self.ask()
        self.assertEqual(blocked["status"], "blocked")
        self.assertIn("update", blocked["reason"])
        self.update(DEV)
        self.assertEqual(self.ask()["workflow"], DEV)

    def test_inventory_must_match_records_exactly(self):
        self.install(DEV)
        for inventory in ([STACK], [DEV, STACK], [STACK, DEV, DEV], [STACK, DEV, MODE]):
            with self.subTest(inventory=inventory):
                write(self.proof, {**self.receipt, "resolved_skills": inventory})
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
        self.refresh(DEV)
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
        self.refresh(CONTENT)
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

    def test_scoped_checks_follow_artifacts_and_decisions(self):
        self.install(DEV)
        self.install(CONTENT)
        run = {"id": "demo", "project": str(self.project), "goal": "Fix and demonstrate",
               "scope": "local", "artifacts": {"head": "a" * 40},
               "decisions": {"format": "vertical", "account": "demo"},
               "evidence": {"tests": "passed"}, "approvals": {"review": True, "format": True}}
        path = Path(self.ask(next="video", run=run)["handoff"])
        resume = {key: run[key] for key in ("id", "project", "scope", "artifacts")}
        resume["artifacts"]["master"] = "b" * 64
        self.assertEqual(self.ask("video", advance=True, run=resume)["workflow"], CONTENT)
        state = json.loads(path.read_text())
        self.assertEqual(state["evidence"], run["evidence"])
        self.assertEqual(state["approvals"], run["approvals"])

        checks = {"evidence": {"tests": "passed", "qa": True},
                  "approvals": {"review": True, "format": True, "publish": True}}
        for field, key, value, evidence, approvals in (
            ("decisions", "account", "other", {"tests", "qa"}, {"review", "format"}),
            ("artifacts", "master", "c" * 64, {"tests"}, {"review", "format"}),
            ("artifacts", "head", "d" * 40, {"qa"}, {"publish", "format"}),
            ("decisions", "format", "square", {"tests"}, {"review"}),
        ):
            with self.subTest(key=key):
                self.assertEqual(self.ask("video", run={**resume, **checks})["status"], "route")
                resume.setdefault(field, {})[key] = value
                self.assertEqual(self.ask("video", run=resume)["status"], "route")
                state = json.loads(path.read_text())
                self.assertEqual(set(state["evidence"]), evidence)
                self.assertEqual(set(state["approvals"]), approvals)

    def test_custom_check_dependencies_and_removed_artifacts(self):
        self.install(DEV)
        run = {"id": "checks", "project": str(self.project), "goal": "Build",
               "scope": "local", "artifacts": {"head": "a" * 40, "report": "v1"},
               "decisions": {"platform": "web"},
               "evidence": {"build": {"depends_on": ["head", "platform"]}, "unknown": True},
               "approvals": {"report": True, "review": {"depends_on": ["platform"]}}}
        path = Path(self.ask(run=run)["handoff"])
        del run["artifacts"]["report"]
        self.assertEqual(self.ask(run=run)["status"], "route")
        state = json.loads(path.read_text())
        self.assertEqual(set(state["evidence"]), {"build"})
        self.assertEqual(set(state["approvals"]), {"review"})
        # A caller cannot drop a saved dependency then reuse the same approval.
        run["approvals"] = {"review": True}
        self.assertEqual(self.ask(run=run)["status"], "route")
        run["decisions"]["platform"] = "mobile"
        self.assertEqual(self.ask(run=run)["status"], "route")
        state = json.loads(path.read_text())
        self.assertFalse(state["evidence"])
        self.assertFalse(state["approvals"])

    def test_uncertain_outcome_survives_failed_verification_until_reconciled(self):
        self.install(MODE)
        run = {"id": "remote", "project": str(self.project), "scope": "remote",
               "goal": "Verify", "artifacts": {"head": "a" * 40}}
        path = Path(self.ask(workflow=MODE, run=run)["handoff"])
        prior = json.loads(path.read_text())
        self.caps["available"] = []
        report = {**run, "external": "uncertain", "artifacts": {}}
        self.assertEqual(self.ask(run=report)["status"], "blocked")
        self.assertEqual(json.loads(path.read_text()), {**prior, "external": "uncertain"})
        self.assertEqual(self.ask(run={**run, "external": "reconciled"})["status"], "blocked")
        self.caps["available"] = ["delegation"]
        self.assertEqual(self.ask(run=run)["status"], "blocked")
        self.assertEqual(self.ask(run={**run, "external": "none"})["status"], "blocked")
        self.assertEqual(self.ask(run={**run, "external": "reconciled"})["workflow"], MODE)
        self.assertEqual(self.ask(run=run)["workflow"], MODE)
        del prior["external"]
        write(path, prior)
        self.assertEqual(self.ask(run=run)["status"], "blocked")

    def test_first_uncertain_report_precedes_inventory_read(self):
        self.install(DEV)
        run = {"id": "first", "project": str(self.project), "scope": "remote",
               "goal": "Verify", "artifacts": {}}
        self.proof.unlink()
        self.assertEqual(self.ask(run={**run, "external": "uncertain"})["status"], "blocked")
        write(self.proof, self.receipt)
        self.assertEqual(self.ask(run=run)["status"], "blocked")
        self.assertEqual(self.ask(run={**run, "external": "reconciled"})["workflow"], DEV)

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
