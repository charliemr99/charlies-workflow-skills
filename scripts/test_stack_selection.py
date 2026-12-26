"""Exercise incremental selection against a tiny, synthetic package."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_skill_package import RECEIPT, load_package_module


class SelectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.target = self.root / "target"
        self.package = load_package_module()
        self.enterContext(mock.patch.dict(os.environ, HOME=str(self.root)))
        self.enterContext(mock.patch.multiple(
            self.package, ROOT=self.root, SKILLS_ROOT=self.root / "skills"
        ))
        for document in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
            (self.root / document).write_text("fixture")
        self.manifest = {"schema_version": 2, "name": "fixture", "package_version": "1.0.0", "skills": []}
        for name in ("direct", "second", "shared"):
            workflow = name != "shared"
            self.manifest["skills"].append({
                "name": name,
                "kind": "workflow" if workflow else "helper",
                "package_path": f"skills/{name}",
                "harnesses": ["codex", "cursor"],
                "activation": {"implicit": not workflow, "role": "explicit-entry" if workflow else "routed-helper"},
                "dependencies": {"bundled": ["shared"] if workflow else [], "external_required": [], "external_optional": []},
                "capabilities": [], "resources": [], "routing": {}, "required_resources": [],
                "category": "fixture", "license": "MIT", "ownership": "greenbyte-authored",
                "adapted": False, "source": {"type": "repository-owned"},
            })
            source = self.root / "skills" / name
            source.mkdir(parents=True)
            if workflow:
                (source / "agents").mkdir()
                (source / "agents/openai.yaml").write_text("policy:\n  allow_implicit_invocation: false\n")
            (source / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
        (self.root / "profiles").mkdir()
        self.profile("one", ["direct"], ["shared"])
        self.profile("two", ["second"], ["shared"])

    def profile(self, name, workflows, skills):
        (self.root / "profiles" / f"{name}.json").write_text(json.dumps(
            {"name": name, "workflows": workflows, "skills": skills}
        ))

    def run_command(self, command, *arguments, success=True):
        (self.root / "manifest.json").write_text(json.dumps(self.manifest))
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = self.package.main([command, "--target-dir", str(self.target), *arguments])
        self.assertEqual(code == 0, success, output.getvalue())
        return output.getvalue()

    def receipt(self):
        return json.loads((self.target / RECEIPT).read_text())

    def test_profile_removal_preserves_direct_and_shared(self):
        self.run_command("install", "--skill", "direct")
        self.run_command("install", "--profile", "one")
        self.run_command("install", "--profile", "two")
        self.profile("one", ["second"], [])
        self.profile("two", ["direct"], [])
        self.run_command("uninstall", "--profile", "one")
        after = self.receipt()
        self.assertEqual(set(after["resolved_skills"]), {"direct", "second", "shared"})
        self.assertEqual(after["requested_skills"], ["direct"])
        self.assertEqual(after["profiles"]["two"]["workflows"], ["second"])
        self.assertNotIn("one", after["profiles"])

        from stack_selection import plan_change

        request = {"command": "install", "skills": ["direct"], "harness": "codex"}
        unchanged = plan_change(self.manifest, after, request)
        self.assertEqual(unchanged["operations"], [])
        self.manifest["package_version"] = "2.0.0"
        request["command"] = "update"
        incompatible = plan_change(self.manifest, after, request)
        self.assertTrue(incompatible["conflicts"])
        request["skills"].append("second")
        update = plan_change(self.manifest, after, request)
        self.assertFalse(update["conflicts"])
        self.assertEqual(set(update["affected_consumers"]), {"direct", "second"})

    def test_incremental_install_and_repeated_selection(self):
        self.run_command("install", "--skill", "direct")
        self.run_command("install", "--skill", "second")
        before = self.receipt()
        self.run_command("install", "--workflow", "second")
        self.assertEqual(before, self.receipt())
        self.assertEqual(set(before["requested_skills"]), {"direct", "second"})

    def test_joint_update_previews_all_consumers_and_keeps_original(self):
        shared = self.target / "shared"
        shared.mkdir(parents=True)
        (shared / "original").write_text("original")
        self.run_command("install", "--workflow", "direct", "--workflow", "second",
                         "--skill", "shared", "--force")
        before = self.receipt()
        (self.root / "skills/shared/change").write_text("new")
        preview = self.run_command("update", "--workflow", "direct", "--dry-run", success=False)
        for name in ("shared", "direct", "second"):
            self.assertIn(name, preview)
        self.run_command("update", "--workflow", "direct", success=False)
        args = ("update", "--workflow", "second", "--workflow", "direct")
        self.run_command(*args, "--dry-run")
        self.assertEqual(self.receipt(), before)
        self.assertFalse((shared / "change").exists())
        self.run_command(*args)
        self.assertEqual((shared / "change").read_text(), "new")
        self.run_command("uninstall", "--workflow", "direct")
        self.assertTrue((shared / "change").exists())
        self.run_command("uninstall", "--all")
        self.assertEqual((shared / "original").read_text(), "original")

    def test_force_only_covers_explicit_units(self):
        for name in ("shared", "second"):
            manual = self.target / name
            manual.mkdir(parents=True)
            (manual / "original").write_text("mine")
        before = self.package.tree_digest(self.target)
        args = ("--workflow", "direct", "--profile", "two", "--skill", "shared", "--force")
        error = self.run_command("install", *args, success=False)
        self.assertIn("--skill second", error)
        self.assertEqual(self.package.tree_digest(self.target), before)
        self.run_command("install", *args, "--skill", "second")
        self.run_command("uninstall", "--all")
        for name in ("shared", "second"):
            self.assertEqual((self.target / name / "original").read_text(), "mine")

    def test_update_and_removal_reject_modified_files_and_corrupt_backup(self):
        original = self.target / "direct"
        original.mkdir(parents=True)
        self.run_command("install", "--skill", "direct", "--force")
        before = self.receipt()
        local = original / "local"
        local.write_text("keep")
        self.run_command("update", "--skill", "direct", success=False)
        self.run_command("uninstall", "--all", success=False)
        self.assertEqual(local.read_text(), "keep")
        local.unlink()
        backup = next(e["backup_path"] for e in before["skills"] if e["name"] == "direct")
        (self.target / backup / "extra").write_text("unexpected")
        self.run_command("uninstall", "--all", success=False)
        self.assertEqual(self.receipt(), before)
        self.assertTrue((self.target / "shared").is_dir())

    def test_workflow_harness_and_profile_exclusions(self):
        self.run_command("install", "--workflow", "shared", success=False)
        self.manifest["skills"][1]["harnesses"] = ["cursor"]
        self.run_command("install", "--profile", "two", success=False)
        self.assertFalse(self.target.exists())
        self.profile("full", ["direct", "second"], [])
        result = self.run_command("install", "--profile", "full")
        self.assertIn("excluded", result)
        self.assertIn("second", result)
        self.assertFalse((self.target / "second").exists())
        before = self.receipt()
        self.run_command("install", "--harness", "cursor", "--skill", "second",
                         "--force", success=False)
        self.assertEqual(before, self.receipt())

    def test_external_dependency_requires_exact_local_identity_and_version(self):
        self.manifest["skills"][2]["dependencies"]["external_required"] = [
            {"name": "external", "version": "1.2.3"}
        ]
        args = ("install", "--workflow", "direct")
        error = self.run_command(*args, "--dry-run", success=False)
        self.assertIn("external", error)
        self.assertIn("1.2.3", error)
        self.assertFalse(self.target.exists())
        external = self.target / "external"
        external.mkdir(parents=True)
        (external / "SKILL.md").write_text("---\nname: external\n---\n")
        metadata = external / "metadata.json"
        for name, version in (("external", "1.0.0"), ("wrong", "1.2.3")):
            metadata.write_text(json.dumps({"name": name, "version": version}))
            self.run_command(*args, success=False)
            self.assertFalse((self.target / RECEIPT).exists())
        metadata.write_text(json.dumps({"name": "external", "version": "1.2.3"}))
        with mock.patch.object(self.package, "_check_external",
                               wraps=self.package._check_external) as check:
            self.run_command(*args)
        check.assert_any_call(self.target, self.manifest["skills"][2])
        self.assertNotIn("external", self.receipt()["resolved_skills"])
        self.assertEqual(self.receipt()["package"], self.manifest["name"])

    def test_other_codex_root_does_not_supply_or_shadow_selection(self):
        other = self.root / ".codex/skills/direct"
        other.mkdir(parents=True)
        (other / "SKILL.md").write_text("manual")
        self.run_command("install", "--skill", "direct", "--force", success=False)
        self.assertFalse(self.target.exists())
        self.assertEqual((other / "SKILL.md").read_text(), "manual")

    def test_preserved_legacy_is_an_independent_root(self):
        self.run_command("install", "--workflow", "direct")
        receipt = self.receipt()
        receipt["preserved_legacy"] = ["shared"]
        (self.target / RECEIPT).write_text(json.dumps(receipt))
        self.run_command("uninstall", "--workflow", "direct")
        self.assertEqual(self.receipt()["resolved_skills"], ["shared"])
        self.run_command("uninstall", "--skill", "shared")
        self.assertFalse((self.target / RECEIPT).exists())

    def test_update_rollback_and_recovery_use_same_destination(self):
        self.run_command("install", "--skill", "direct")
        before = self.receipt()
        (self.root / "skills/direct/feature").write_text("new")
        self.run_command("update", "--workflow", "direct")
        transaction = self.receipt()["run_id"]
        self.run_command("update", "--rollback", transaction)
        self.assertEqual(before, self.receipt())
        self.assertFalse((self.target / "direct/feature").exists())
        self.run_command("update", "--recover", "not-the-transaction", success=False)
        self.assertEqual(before, self.receipt())

    def test_recover_interrupted_replacement_after_staging_is_gone(self):
        self.run_command("install", "--skill", "direct")
        before = self.receipt()
        (self.root / "skills/direct/feature").write_text("new")
        real_replace = os.replace

        def interrupt(source, destination):
            if Path(destination) == self.target / "direct":
                raise OSError("interrupted during replacement")
            return real_replace(source, destination)

        with mock.patch("os.replace", side_effect=interrupt):
            output = self.run_command("update", "--skill", "direct", success=False)
        self.assertIn("interrupted during replacement", output)
        transaction = output.split("transaction: ")[1].splitlines()[0]
        self.assertFalse((self.target / "direct").exists())
        interrupted = self.package.tree_digest(self.target)
        error = self.run_command("update", "--harness", "cursor", "--recover", transaction,
                                 success=False)
        self.assertIn("harness", error)
        self.assertEqual(self.package.tree_digest(self.target), interrupted)
        self.run_command("update", "--recover", transaction)
        self.assertEqual(before, self.receipt())
        self.assertTrue((self.target / "direct/SKILL.md").is_file())
        self.assertFalse((self.target / "direct/feature").exists())

    def test_profile_update_pins_unrelated_graph_across_releases(self):
        self.run_command("install", "--profile", "one", "--skill", "second")
        prior = self.receipt()
        self.profile("one", ["direct"], [])
        self.manifest["package_version"] = "2.0.0"
        for entry in self.manifest["skills"][:2]:
            entry["dependencies"]["bundled"] = []
        self.run_command("update", "--profile", "one")
        units = {item["name"]: item for item in self.receipt()["skills"]}
        self.assertEqual(units["direct"]["package_version"], "2.0.0")
        self.assertEqual(units["shared"]["consumers"], ["second"])
        self.assertEqual(units["shared"]["package_version"], "1.0.0")
        self.assertEqual(units["second"], next(
            item for item in prior["skills"] if item["name"] == "second"
        ))
        self.run_command("uninstall", "--profile", "one")
        self.assertEqual(self.receipt()["resolved_skills"], ["shared", "second"])

    def test_doctor_reports_each_installed_release_separately_from_catalog(self):
        import stack_doctor

        direct, second, _ = self.manifest["skills"]
        direct["dependencies"]["bundled"] = []
        second["capabilities"] = ["original"]
        self.run_command("install", "--workflow", "direct", "--workflow", "second")
        self.manifest["package_version"] = "2.0.0"
        direct.update(license="updated", capabilities=["new"])
        second.update(license="updated", ownership="third-party", capabilities=["new"])
        self.run_command("update", "--workflow", "direct")
        with mock.patch.object(stack_doctor, "load_manifest", return_value=self.manifest):
            report = stack_doctor.inspect_target(self.target, "codex")
            self.assertEqual(report["conflicts"], [])
            current = report["skills"]["direct"]
            pinned = report["skills"]["second"]
            self.assertEqual(current["package_version"], "2.0.0")
            self.assertEqual(current["license"], "updated")
            self.assertEqual(pinned["package_version"], "1.0.0")
            self.assertEqual(pinned["license"], "MIT")
            self.assertEqual(pinned["ownership"], "greenbyte-authored")
            self.assertEqual(pinned["capabilities"], ["original"])
            self.assertEqual(pinned["catalog"]["capabilities"], ["new"])
            (self.target / "second/PACKAGE_MANIFEST.json").write_text(json.dumps(self.manifest))
            drifted = stack_doctor.inspect_target(self.target, "codex")
            self.assertIn("second", drifted["drift"])
            self.assertIsNone(drifted["skills"]["second"]["license"])

    def test_refuse_foreign_receipt_or_unknown_adapter(self):
        self.run_command("install", "--skill", "direct")
        receipt = self.receipt()
        for field in ("package", "harness"):
            with self.subTest(field=field):
                foreign = {**receipt, field: "foreign"}
                (self.target / RECEIPT).write_text(json.dumps(foreign))
                self.run_command("uninstall", "--all", success=False)
                self.assertEqual(foreign, self.receipt())
                self.assertTrue((self.target / "direct").is_dir())

    def test_required_external_cannot_be_overwritten_by_another_selection(self):
        self.manifest["skills"][0]["dependencies"]["external_required"] = [
            {"name": "second", "version": "1.0.0"}
        ]
        external = self.target / "second"
        external.mkdir(parents=True)
        (external / "SKILL.md").write_text("manual")
        (external / "metadata.json").write_text(json.dumps(
            {"name": "second", "version": "1.0.0"}
        ))
        self.run_command("install", "--skill", "direct", "--skill", "second",
                         "--force", success=False)
        self.assertEqual((external / "SKILL.md").read_text(), "manual")


if __name__ == "__main__":
    unittest.main()
