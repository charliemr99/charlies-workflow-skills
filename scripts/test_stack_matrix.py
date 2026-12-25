#!/usr/bin/env python3
"""Real package, temporary destinations and simulated harness resolution only."""

import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import tempfile
import unittest
from unittest.mock import patch

from skill_relationships import catalog, load_manifest
from stack_doctor import inspect_target
from stack_state import tree_digest
from test_skill_package import RECEIPT, ROOT, load_package_module
from test_stack_baseline import CONTENT, EDITING, EDITORIAL, TATIROU

PACKAGE = load_package_module()
STACK = "charlies-stack"
DEV = "charlies-workflow"
MODE = "charlies-mode"
SOCIAL = "charlies-social-publishing"
PROFILES = {
    "developer": DEV, "advanced-developer": MODE, "creator": CONTENT,
    "filmmaker": TATIROU, "social": SOCIAL,
}
LEGACY = set(json.loads((ROOT / "evals/stack-baseline.json").read_text())["legacy_names"])
RUNTIMES = {"hyperframes", "node", "chrome", "ffmpeg", "ffprobe"}


def trees(target):
    return {p.name: tree_digest(p) for p in target.iterdir() if not p.name.startswith(".")}


def receipt(target):
    return json.loads((target / RECEIPT).read_text())


class StackMatrix(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="stack matrix ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "isolated home"
        self.home.mkdir()
        self.enterContext(contextlib.chdir(self.root))
        self.enterContext(patch.dict(os.environ, HOME=str(self.home), PATH=str(self.root / "empty")))

    def cli(self, command, destination, *selectors, error=None):
        output = io.StringIO()
        args = [command, *destination, *selectors]
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = PACKAGE.main(args)
        self.assertEqual(status, int(error is not None), (args, output.getvalue()))
        if error:
            self.assertIn(error, output.getvalue())
        return output.getvalue()

    def check_install(self, target, harness, expected):
        proof = receipt(target)
        self.assertEqual(proof["schema_version"], 2)
        self.assertCountEqual(proof["resolved_skills"], expected)
        self.assertCountEqual([r["name"] for r in proof["skills"]], expected)
        self.assertEqual(trees(target), {r["name"]: r["installed_digest"] for r in proof["skills"]})
        report = inspect_target(target, harness)
        self.assertEqual(report["conflicts"], [])
        self.assertEqual(report["resolution"]["blocked"], [])
        self.assertFalse(any(report["tools"].values()))
        self.assertEqual(report["execution"], "unverified")
        for record in proof["skills"]:
            if record["kind"] == "workflow":
                header = (target / record["name"] / "SKILL.md").read_text().split("---", 2)[1]
                self.assertEqual("disable-model-invocation:" in header, harness != "codex")

    def route(self, target, harness, available=(), **intent):
        route = runpy.run_path(str(target / STACK / "scripts/routes.py"))["route"]
        return route({
            "intent": {"invocation": STACK, **intent},
            "capabilities": {
                "harness": harness, "available": sorted(available),
                "resolved": {n: str(target / n) for n in receipt(target)["resolved_skills"]},
            },
        })

    def test_install_matrix_without_global_dependencies(self):
        profiles = {p.stem: json.loads(p.read_text()) for p in (ROOT / "profiles").glob("*.json")}
        self.assertEqual(len(profiles), 6)
        for name, entry in PROFILES.items():
            self.assertEqual(profiles[name]["name"], name)
            self.assertCountEqual(profiles[name]["workflows"], [STACK, entry])
            self.assertCountEqual(profiles[name]["skills"], EDITORIAL if name == "creator" else [])
        self.assertCountEqual(profiles["full"]["workflows"], [STACK, *PROFILES.values()])
        self.assertCountEqual(profiles["full"]["skills"], EDITORIAL)

        # A content-only snapshot makes selective updates observable without
        # editing installed files, forging digests or copying the entire repo.
        prior = self.root / "prior release"
        content = Path("workflows") / CONTENT
        shutil.copytree(ROOT / content, prior / content)
        for document in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
            shutil.copy2(ROOT / document, prior / document)
        manifest = load_manifest(ROOT)
        manifest["package_version"] = "0.9.0"
        manifest["skills"] = [catalog(manifest)["entries"][CONTENT]]
        (prior / "manifest.json").write_text(json.dumps(manifest))
        with (prior / content / "SKILL.md").open("a") as skill:
            skill.write("\nPrevious release fixture.\n")

        for harness in ("codex", "claude", "cursor"):
            with self.subTest(harness=harness):
                self.check_orders(harness, prior)
                self.check_profiles(harness)

    def check_orders(self, harness, prior):
        relative = ".claude/skills" if harness == "claude" else ".agents/skills"
        project = self.root / f"{harness} project"
        project.mkdir()
        for scope, target, first, second in (
            ("project", project / relative, STACK, CONTENT),
            ("user", self.home / relative, CONTENT, STACK),
        ):
            args = ["--harness", harness, "--scope", scope]
            if scope == "project":
                args.extend(["--project-dir", str(project)])
            self.cli("install", args, "--workflow", first)
            self.check_install(target, harness, {first})
            if first == STACK:
                missing = self.route(target, harness, workflow=CONTENT)
                self.assertEqual(missing["status"], "blocked")
                self.assertIn(CONTENT, missing["install_hint"])
                with patch.object(PACKAGE, "ROOT", prior):
                    self.cli("install", args, "--workflow", second)
                self.assertEqual(self.route(target, harness, workflow=CONTENT)["status"], "blocked")
                previous = trees(target)
                self.cli("update", args, "--workflow", CONTENT)
                forward = trees(target)
                self.assertNotEqual(previous[CONTENT], forward[CONTENT])
                self.assertEqual(previous[STACK], forward[STACK])
            else:
                self.cli("install", args, "--workflow", second)
                self.assertEqual(trees(target), forward)
            self.assertEqual(self.route(target, harness, workflow=CONTENT)["workflow"], CONTENT)
            before = (target / RECEIPT).read_bytes()
            self.assertIn("no changes", self.cli("update", args, "--workflow", CONTENT))
            self.assertEqual((target / RECEIPT).read_bytes(), before)
            self.cli("uninstall", args, "--workflow", STACK)
            self.assertEqual(trees(target), {CONTENT: forward[CONTENT]})
            self.assertEqual(receipt(target)["requested_skills"], [CONTENT])
            self.cli("uninstall", args, "--all")
            self.assertFalse((target / RECEIPT).exists())
            self.assertEqual(trees(target), {})

    def test_each_profile_in_isolation(self):
        closures = {
            "developer": LEGACY | {STACK},
            "advanced-developer": {STACK, MODE},
            "creator": EDITORIAL | {STACK, CONTENT},
            "filmmaker": EDITING | {STACK, TATIROU},
            "social": {STACK, SOCIAL},
        }
        for harness in ("codex", "claude", "cursor"):
            supported = {name: units for name, units in closures.items()
                         if harness == "codex" or not units.intersection({MODE, SOCIAL})}
            supported["full"] = set().union(*supported.values())
            for name, expected in supported.items():
                with self.subTest(harness=harness, profile=name):
                    target = self.root / harness / name
                    args = ["--harness", harness, "--target-dir", str(target), "--profile", name]
                    self.assertFalse(target.exists())
                    self.cli("install", args)
                    self.check_install(target, harness, expected)
                    self.cli("uninstall", args)
                    self.assertFalse((target / RECEIPT).exists())
                    self.assertEqual(trees(target), {})

    def test_package_only_warnings(self):
        matrix = json.loads((ROOT / "evals/stack-harness.json").read_text())["matrix"]
        workflows = {e["name"]: e for e in load_manifest(ROOT)["skills"] if e["kind"] == "workflow"}
        for harness, coverage in matrix.items():
            self.assertEqual(set(workflows), set(coverage))
            for name, entry in workflows.items():
                self.assertEqual(harness in entry["harnesses"], coverage[name] != "excluded")
                self.assertEqual(harness in entry.get("package_only", []), coverage[name] == "package")
        for harness, selectors, expected in (
            ("claude", ["--profile", "full"], {TATIROU}),
            ("cursor", ["--profile", "full"], {STACK, DEV, CONTENT, TATIROU}),
            ("claude", ["--workflow", TATIROU], {TATIROU}),
            ("cursor", ["--profile", "creator", "--skill", CONTENT], {STACK, CONTENT}),
            ("claude", ["--profile", "creator"], set()),
            ("codex", ["--profile", "full"], set()),
        ):
            target = self.root / harness / " ".join(selectors)
            args = ["--harness", harness, "--target-dir", str(target), *selectors]
            for flags in (["--dry-run"], []):
                with self.subTest(harness=harness, selectors=selectors, flags=flags):
                    output = self.cli("install", args, *flags)
                    warnings = [line for line in output.splitlines() if line.startswith("warning:")]
                    self.assertEqual(len(warnings), int(bool(expected)))
                    if expected:
                        prefix = f"warning: experimental package-only workflows on {harness}: "
                        self.assertTrue(warnings[0].startswith(prefix), warnings)
                        self.assertCountEqual(warnings[0][len(prefix):].split(", "), expected)

    def check_profiles(self, harness):
        target = self.root / f"{harness} custom"
        args = ["--harness", harness, "--target-dir", str(target)]
        excluded = set() if harness == "codex" else {MODE, SOCIAL}
        selected = []
        for name, entry in PROFILES.items():
            if entry in excluded:
                self.cli("install", args, "--profile", name, error="incompatible")
                self.cli("install", args, "--workflow", entry, error="incompatible")
                self.assertFalse(target.exists())
            else:
                selected.extend(["--profile", name])

        preview = self.cli("install", args, "--profile", "full", "--dry-run")
        self.assertFalse(target.exists())
        if excluded:
            self.assertIn("excluded: ", preview)
            self.assertEqual(set(preview.split("excluded: ")[1].splitlines()[0].split(", ")), excluded)
        else:
            self.assertNotIn("excluded:", preview)
        self.cli("install", args, "--profile", "full")
        expected = (LEGACY | EDITING | EDITORIAL | {STACK, CONTENT, TATIROU, MODE, SOCIAL}) - excluded
        self.check_install(target, harness, expected)
        default = self.route(target, harness, {"delegation"}, deliverable="feature")
        self.assertEqual(default["workflow"], DEV)
        blocked = self.route(target, harness, workflow=TATIROU)
        self.assertEqual(blocked["status"], "blocked")
        self.assertCountEqual(blocked["missing"], RUNTIMES)
        for entry in (MODE, SOCIAL, TATIROU):
            decision = self.route(target, harness, RUNTIMES | {"delegation"}, workflow=entry)
            self.assertEqual(decision["status"], "blocked" if entry in excluded else "route", decision)

        self.cli("install", args, *selected, "--workflow", CONTENT)
        self.cli("uninstall", args, "--profile", "full")
        self.check_install(target, harness, expected)
        self.cli("uninstall", args, *selected)
        self.check_install(target, harness, {CONTENT})
        self.cli("uninstall", args, "--all")
        self.assertEqual(trees(target), {})

    def test_independent_entries_and_legacy_default(self):
        closures = {DEV: LEGACY, TATIROU: EDITING | {TATIROU}}
        for entry in (STACK, *PROFILES.values()):
            with self.subTest(entry=entry):
                target = self.root / entry
                self.cli("install", ["--target-dir", str(target)], "--workflow", entry)
                self.check_install(target, "codex", closures.get(entry, {entry}))
        target = self.root / "legacy default"
        output = self.cli("install", ["--target-dir", str(target)])
        self.assertIn("historical 13", output)
        self.check_install(target, "codex", LEGACY)

    def test_profile_needs_explicit_helper_replacement(self):
        target = self.root / "custom skills"
        args = ["--target-dir", str(target)]
        helper = target / "viral-hooks"
        helper.mkdir(parents=True)
        (helper / "SKILL.md").write_text("Manual copy")
        original = trees(target)
        self.cli("install", args, "--profile", "creator", "--force", error="--skill viral-hooks")
        self.assertEqual(trees(target), original)
        self.assertFalse((target / RECEIPT).exists())
        self.cli("install", args, "--profile", "creator", "--skill", helper.name, "--force")
        self.cli("uninstall", args, "--profile", "creator")
        self.check_install(target, "codex", {helper.name})
        self.cli("uninstall", args, "--skill", helper.name)
        self.assertEqual(trees(target), original)

    def test_legacy_content_migration_and_restoration(self):
        target = self.home / ".codex/skills"
        args = ["--harness", "codex", "--target-dir", str(target)]
        fixture = json.loads((ROOT / "evals/fixtures/stack/receipt-v1.json").read_text())
        fixture["target_dir"] = str(target)
        entries = catalog(load_manifest(ROOT))["entries"]
        manifest = json.loads((ROOT / "evals/fixtures/stack/manifest-v1-content.json").read_text())
        fixture["package_version"] = manifest["package_version"]
        self.assertEqual(catalog(manifest)["entries"][CONTENT]["dependencies"]["bundled"], [DEV])
        originals = {}
        for record in fixture["skills"]:
            name = record["name"]
            source = ROOT / entries[name]["package_path"]
            shutil.copytree(source, target / name)
            (target / name / "PACKAGE_MANIFEST.json").write_text(json.dumps(manifest))
            record["source_digest"] = tree_digest(source)
            record["installed_digest"] = tree_digest(target / name)
            if record["backup_path"]:
                backup = target / record["backup_path"]
                backup.mkdir(parents=True)
                (backup / "SKILL.md").write_text("Original " + name)
                originals[name] = record["backup_digest"] = tree_digest(backup)
        self.assertEqual(len(originals), 7)
        (target / RECEIPT).write_text(json.dumps(fixture))
        installed = trees(target)
        self.assertEqual(installed.keys(), LEGACY | {CONTENT})

        skill = target / CONTENT / "SKILL.md"
        clean = skill.read_bytes()
        skill.write_bytes(clean + b"\nSynthetic customization\n")
        before = tree_digest(target)
        self.assertEqual(inspect_target(target, "codex")["drift"], [CONTENT])
        self.cli("install", args, "--migrate", error="modified")
        self.assertEqual(tree_digest(target), before)
        skill.write_bytes(clean)
        before = tree_digest(target)
        self.cli("install", args, "--migrate", "--dry-run")
        self.assertEqual(tree_digest(target), before)
        self.cli("install", args, "--migrate")
        migrated = receipt(target)
        self.assertEqual(migrated["requested_skills"], [CONTENT])
        self.assertCountEqual(migrated["preserved_legacy"], LEGACY)
        old = {r["name"]: r for r in migrated["skills"]}
        self.assertEqual(old[CONTENT]["bundled"], [])
        for name in LEGACY:
            self.assertNotIn(CONTENT, old[name]["consumers"])
        self.assertEqual(trees(target), installed)
        self.assertEqual({r["name"]: r["backup_digest"] for r in migrated["skills"]
                          if r["backup_path"]}, originals)
        self.cli("update", args, "--workflow", CONTENT)
        updated = {r["name"]: r for r in receipt(target)["skills"]}
        self.assertEqual(updated[CONTENT]["bundled"], [])
        self.assertNotIn(CONTENT, updated[DEV]["consumers"])
        self.assertEqual(updated[CONTENT]["package_version"], load_manifest(ROOT)["package_version"])
        for name in LEGACY:
            self.assertEqual(updated[name]["package_version"], fixture["package_version"])
        self.assertNotEqual(tree_digest(target / CONTENT), installed.pop(CONTENT))
        self.cli("uninstall", args, "--workflow", CONTENT)
        self.assertEqual(trees(target), installed)
        self.check_install(target, "codex", LEGACY)
        self.cli("uninstall", args, "--all")
        self.assertEqual(trees(target), originals)
        self.assertFalse((target / RECEIPT).exists())


if __name__ == "__main__":
    unittest.main()
