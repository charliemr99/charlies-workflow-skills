"""Synthetic legacy installations. Never inspect the developer's skill roots."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from skill_relationships import catalog, load_manifest
import stack_doctor as doctor
from test_skill_package import RECEIPT, ROOT, load_package_module


CONTENT = "charlies-content-workflow"
FIXTURE = ROOT / "evals/fixtures/stack/receipt-v1.json"
PACKAGE = load_package_module()


class DoctorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        env = mock.patch.dict(os.environ, HOME=str(self.home), PYTHON=sys.executable)
        env.start()
        self.addCleanup(env.stop)
        self.target = self.home / ".codex/skills"
        self.path = self.target / RECEIPT
        self.path.parent.mkdir(parents=True)
        self.receipt = json.loads(FIXTURE.read_text())
        self.manifest = load_manifest()
        self.manifest["skills"] = [
            entry for entry in self.manifest["skills"]
            if entry["name"] in self.receipt["resolved_skills"] and entry["name"] != CONTENT
        ]
        self.manifest["skills"].append({
            "name": CONTENT, "kind": "workflow", "package_path": f"workflows/{CONTENT}",
            "dependencies": {"bundled": [], "external_required": [], "external_optional": []},
            "harnesses": ["codex", "claude", "cursor"],
            "capabilities": [], "resources": [], "routing": {},
            "activation": {"role": "explicit-entry", "implicit": False},
        })
        self.receipt["target_dir"] = str(self.target)
        self.originals = {}
        for entry in self.receipt["skills"]:
            name = entry["name"]
            installed = self.target / name
            installed.mkdir()
            (installed / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
            (installed / "agents").mkdir()
            (installed / "agents/openai.yaml").write_text(
                "policy:\n  allow_implicit_invocation: false\n"
            )
            entry["source_digest"] = PACKAGE.tree_digest(installed / "SKILL.md")
            entry["installed_digest"] = PACKAGE.tree_digest(installed)
            if entry["action"] == "replaced":
                backup = self.target / entry["backup_path"]
                backup.mkdir(parents=True)
                (backup / "SKILL.md").write_text("original " + name)
                entry["backup_digest"] = PACKAGE.tree_digest(backup)
                self.originals[name] = entry["backup_digest"]
        self.path.write_text(json.dumps(self.receipt))

    def test_cli_migrates_only_a_verified_receipt_and_rolls_back(self):
        args = ["--target-dir", str(self.target)]
        before = self.path.read_bytes()
        with mock.patch.object(PACKAGE, "load_manifest", return_value=self.manifest):
            self.assertEqual(PACKAGE.main(["install", *args, "--migrate", "--dry-run"]), 0)
            self.assertEqual(self.path.read_bytes(), before)
            self.assertEqual(PACKAGE.main(["install", *args, "--migrate", "--harness", "claude"]), 1)
            self.assertEqual(PACKAGE.main(["install", *args, "--migrate", "--force"]), 1)
            self.assertEqual(self.path.read_bytes(), before)
            self.assertEqual(PACKAGE.main(["install", *args, "--migrate"]), 0)
            self.assertEqual(json.loads(self.path.read_text())["schema_version"], 2)
            journal = json.loads(self.path.with_name("transaction.json").read_text())
            self.assertEqual(PACKAGE.main(["update", *args, "--rollback", journal["id"]]), 0)
            self.assertEqual(self.path.read_bytes(), before)

    def test_uninstall_cannot_invalidate_interrupted_migration(self):
        args = ["--target-dir", str(self.target)]
        original = self.path.read_bytes()
        with mock.patch.object(PACKAGE.stack_state, "_receipt", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(OSError, "interrupted"):
                doctor.apply_migration(self.target, self.manifest)
        journal = json.loads(self.path.with_name("transaction.json").read_text())
        self.assertEqual(journal["status"], "committing")
        self.assertEqual(self.path.read_bytes(), original)
        before = PACKAGE.tree_digest(self.target)
        self.assertEqual(PACKAGE.main(["uninstall", *args]), 1)
        self.assertEqual(PACKAGE.tree_digest(self.target), before)
        self.assertEqual(PACKAGE.main(["update", *args, "--recover", journal["id"]]), 0)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(PACKAGE.main(["uninstall", *args]), 0)

    def test_migrated_hallmark_repeat_install_is_a_noop(self):
        target = self.home / "isolated"
        (self.target / "hallmark").rename(self.home / "fixture-hallmark")
        args = ["install", "--target-dir", str(target)]
        select = [*args, "--skill", "hallmark"]
        self.assertEqual(PACKAGE.main(select), 0)
        path = target / RECEIPT
        receipt = json.loads(path.read_text())
        expected = receipt["skills"][0]
        receipt.update(schema_version=1, skills=[{
            key: expected[key] for key in ("name", "action", "source_digest", "installed_digest",
                                           "backup_path", "backup_digest")
        }])
        path.write_text(json.dumps(receipt))
        self.assertEqual(PACKAGE.main([*args, "--migrate"]), 0)
        before = PACKAGE.tree_digest(target)
        self.assertEqual(PACKAGE.main(select), 0)
        self.assertEqual(PACKAGE.tree_digest(target), before)
        self.assertEqual(json.loads(path.read_text())["skills"][0], expected)

    def test_historical_content_is_independent_of_engineering_updates(self):
        from stack_selection import HISTORICAL, plan_change

        # The content_pr revision in stack-baseline.json shipped the engineering edge.
        data = FIXTURE.with_name("manifest-v1-content.json").read_bytes()
        historical = json.loads(data)
        content = catalog(historical)["entries"][CONTENT]
        self.assertEqual(content["dependencies"]["bundled"], ["charlies-workflow"])
        self.receipt["package_version"] = historical["package_version"]
        for record in self.receipt["skills"]:
            root = self.target / record["name"]
            (root / "PACKAGE_MANIFEST.json").write_bytes(data)
            record["installed_digest"] = PACKAGE.tree_digest(root)
        self.path.write_text(json.dumps(self.receipt))

        manifest = load_manifest()
        plan = doctor.plan_migration(self.target, manifest)
        self.assertEqual(plan["conflicts"], [])
        migrated = plan["next_receipt"]
        self.assertEqual(migrated["requested_skills"], [CONTENT])
        self.assertEqual(migrated["preserved_legacy"], sorted(HISTORICAL))
        update = plan_change(manifest, migrated, {
            "command": "update", "skills": HISTORICAL, "harness": "codex",
        })
        self.assertEqual(update["conflicts"], [])
        self.assertEqual({op["name"] for op in update["operations"]}, set(HISTORICAL))
        units = {unit["name"]: unit for unit in migrated["skills"]}
        self.assertEqual(units[CONTENT]["bundled"], [])
        self.assertTrue(all(CONTENT not in units[name]["consumers"] for name in HISTORICAL))
        self.assertEqual(units[CONTENT]["source"], content["source"])
        self.assertEqual(units[CONTENT]["catalog_digest"],
                         hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest())
        after = next(u for u in update["next_receipt"]["skills"] if u["name"] == CONTENT)
        self.assertEqual(after, units[CONTENT])

    def test_legacy_content_without_baseline_uses_original_inventory(self):
        from stack_selection import HISTORICAL

        with mock.patch.object(doctor, "ROOT", self.home):
            plan = doctor.plan_migration(self.target, load_manifest())
        self.assertEqual(plan["conflicts"], [])
        self.assertEqual(plan["next_receipt"]["preserved_legacy"], sorted(HISTORICAL))
        historical = load_manifest()
        historical["skills"] = [e for e in historical["skills"] if e["name"] in HISTORICAL]
        with mock.patch.object(doctor, "ROOT", self.home), mock.patch.dict(
                sys.modules, {"stack_selection": None}), mock.patch.object(
                doctor, "load_manifest", return_value=historical):
            self.assertEqual(doctor._historical_names(), set(HISTORICAL))

    def test_legacy_content_retains_all_originals(self):
        skill = self.target / CONTENT / "SKILL.md"
        clean = skill.read_bytes()
        skill.write_text("local customization")
        before_diagnosis = PACKAGE.tree_digest(self.home)
        report = doctor.inspect_target(self.target, "codex")
        divergent = doctor.plan_migration(self.target, self.manifest)
        self.assertTrue(divergent["conflicts"])
        self.assertIn(CONTENT, report["drift"])
        self.assertFalse(doctor.apply_migration(self.target, self.manifest)["applied"])
        after_diagnosis = PACKAGE.tree_digest(self.home)
        self.assertEqual(before_diagnosis, after_diagnosis)

        skill.write_bytes(clean)
        before = PACKAGE.tree_digest(self.home)
        plan = doctor.plan_migration(self.target, self.manifest)
        self.assertEqual(plan["conflicts"], [])
        self.assertEqual(before, PACKAGE.tree_digest(self.home))
        next_receipt = plan["next_receipt"]
        self.assertEqual(len(next_receipt["preserved_legacy"]), 13)
        self.assertEqual(next_receipt["requested_skills"], [CONTENT])
        self.assertEqual(set(next_receipt["preserved_legacy"]) | {CONTENT},
                         set(self.receipt["resolved_skills"]))
        self.assertEqual(next_receipt["profiles"], {})
        self.assertEqual(next_receipt["schema_version"], 2)
        migrated = {entry["name"]: entry for entry in next_receipt["skills"]}
        for old in self.receipt["skills"]:
            record = migrated[old["name"]]
            self.assertEqual({key: record[key] for key in old}, old)
            self.assertEqual(record["package_version"], self.receipt["package_version"])
            self.assertNotIn("catalog_digest", record)
        self.assertEqual(migrated[CONTENT]["kind"], "workflow")
        self.assertEqual(migrated[CONTENT]["bundled"], [])
        self.assertIn("charlies-workflow", migrated["brainstorming"]["consumers"])
        self.assertNotIn(CONTENT, migrated["charlies-workflow"]["consumers"])
        if (ROOT / "scripts/stack_selection.py").exists() or "stack_selection" in sys.modules:
            from stack_selection import plan_change

            removal = plan_change(self.manifest, next_receipt, {
                "command": "uninstall", "workflows": [CONTENT], "harness": "codex",
            })
            self.assertEqual(removal["conflicts"], [])
            self.assertEqual(set(removal["next_receipt"]["resolved_skills"]),
                             set(next_receipt["preserved_legacy"]))

        def commit(target, changes):
            self.assertEqual(target, self.target)
            self.assertEqual(set(changes), {"id", "operations", "prior_receipt", "next_receipt"})
            self.assertTrue(changes["id"])
            self.assertEqual(changes["operations"], [])
            self.assertEqual(changes["prior_receipt"], self.receipt)
            self.assertEqual(changes["next_receipt"], next_receipt)
            self.path.write_text(json.dumps(changes["next_receipt"]))

        # Exercise the real transaction when integrated with the state module.
        try:
            import stack_state
        except ModuleNotFoundError as error:
            if error.name != "stack_state":
                raise
            stack_state = SimpleNamespace(tree_digest=PACKAGE.tree_digest, apply_transaction=commit)
        with mock.patch.dict(sys.modules, stack_state=stack_state):
            result = doctor.apply_migration(self.target, self.manifest)
        self.assertTrue(result["applied"])
        self.assertEqual(json.loads(self.path.read_text()), next_receipt)

        args = [str(ROOT / "scripts/uninstall.sh"), "--target-dir", str(self.target)]
        if "--all" in subprocess.check_output([*args, "--help"], text=True):
            args.append("--all")
        subprocess.run(args, check=True, capture_output=True, text=True)
        restored_originals = {
            name: PACKAGE.tree_digest(self.target / name)
            for name in self.originals if (self.target / name).exists()
        }
        self.assertEqual(len(restored_originals), 7)
        self.assertEqual(restored_originals, self.originals)
        self.assertFalse(skill.exists())

    def assert_blocked(self):
        before = PACKAGE.tree_digest(self.home)
        self.assertTrue(doctor.plan_migration(self.target, self.manifest)["conflicts"])
        result = doctor.apply_migration(self.target, self.manifest)
        self.assertTrue(result["conflicts"])
        self.assertIsNone(result["next_receipt"])
        self.assertFalse(result["applied"])
        self.assertEqual(PACKAGE.tree_digest(self.home), before)

    def test_invalid_or_partial_receipts_never_write(self):
        for change in (
            lambda r: r.update(target_dir="other"),
            lambda r: r.update(schema_version=2),
            lambda r: r.update(uninstall_status="uninstall-in-progress"),
            lambda r: r["skills"].pop(),
            lambda r: r["resolved_skills"].pop(),
            lambda r: r["skills"][0].update(name="../outside"),
            lambda r: r["skills"][0].update(source_digest="bad"),
            lambda r: r["skills"][0].update(installed_digest="0" * 64),
            lambda r: r["skills"][0].update(backup_path="../outside"),
            lambda r: r["skills"][0].update(backup_digest=None),
            lambda r: r["skills"][0].update(backup_digest="0" * 64),
            lambda r: r.update(requested_skills=[]),
            lambda r: r["skills"][-1].pop("backup_path"),
        ):
            with self.subTest(change=change.__code__.co_firstlineno):
                broken = deepcopy(self.receipt)
                change(broken)
                self.path.write_text(json.dumps(broken))
                self.assert_blocked()
        self.path.write_text("{")
        self.assert_blocked()

    def test_missing_and_redirected_backup(self):
        backup = self.target / self.receipt["skills"][0]["backup_path"]
        elsewhere = self.home / "elsewhere"
        backup.parent.rename(elsewhere)
        self.assert_blocked()
        backup.parent.symlink_to(elsewhere, target_is_directory=True)
        self.assert_blocked()

    def test_backup_must_be_restorable_by_the_v2_installer(self):
        entry = self.receipt["skills"][0]
        backup = self.target / entry["backup_path"]
        backup.rename(self.home / "original")
        backup.write_text("not a directory")
        entry["backup_digest"] = PACKAGE.tree_digest(backup)
        self.path.write_text(json.dumps(self.receipt))
        self.assert_blocked()

    def test_created_record_cannot_abandon_an_existing_original(self):
        self.receipt["skills"][0].update(action="created", backup_path=None, backup_digest=None)
        self.path.write_text(json.dumps(self.receipt))
        self.assert_blocked()

    def test_receipt_and_skill_links_do_not_grant_ownership(self):
        saved = self.home / "receipt"
        self.path.rename(saved)
        self.path.symlink_to(saved)
        self.assert_blocked()
        self.path.unlink()
        saved.rename(self.path)
        skill = self.target / CONTENT
        elsewhere = self.home / "external"
        skill.rename(elsewhere)
        skill.symlink_to(elsewhere, target_is_directory=True)
        self.assert_blocked()

    def test_migration_rejects_a_different_package(self):
        self.manifest["name"] = "unrelated"
        self.assert_blocked()

    def test_other_harness_explicit_frontmatter(self):
        for harness in ("claude", "cursor"):
            with self.subTest(harness=harness):
                self.receipt["harness"] = harness
                for entry in self.receipt["skills"]:
                    root = self.target / entry["name"]
                    (root / "SKILL.md").write_text("---\ndisable-model-invocation: true\n---\n")
                    entry["installed_digest"] = PACKAGE.tree_digest(root)
                self.path.write_text(json.dumps(self.receipt))
                self.assertEqual(doctor.plan_migration(self.target, self.manifest)["conflicts"], [])
                skill = self.target / CONTENT
                (skill / "SKILL.md").write_text("---\n---\ndisable-model-invocation: true")
                self.receipt["skills"][-1]["installed_digest"] = PACKAGE.tree_digest(skill)
                self.path.write_text(json.dumps(self.receipt))
                self.assert_blocked()

    def test_catalog_must_cover_the_whole_receipt(self):
        self.manifest["skills"].pop()
        self.assert_blocked()

    def test_incomplete_legacy_content_even_with_matching_record_lists(self):
        self.receipt["skills"] = self.receipt["skills"][-1:]
        self.receipt["resolved_skills"] = [CONTENT]
        self.path.write_text(json.dumps(self.receipt))
        self.assert_blocked()

    def test_manual_copy_outside_selection_is_untouched(self):
        manual = self.target / "charlies-mode"
        manual.mkdir()
        (manual / "SKILL.md").write_text("unmanaged")
        self.assertIn(manual.name, doctor.inspect_target(self.target, "codex")["manual"])
        migration = doctor.plan_migration(self.target, self.manifest)
        self.assertEqual(migration["conflicts"], [])
        self.assertNotIn(manual.name, migration["next_receipt"]["resolved_skills"])

    def test_hash_verified_single_skill_v1_is_not_expanded(self):
        entry = next(r for r in self.receipt["skills"] if r["name"] == "hallmark")
        self.receipt.update(requested_skills=["hallmark"], resolved_skills=["hallmark"],
                            skills=[entry])
        self.path.write_text(json.dumps(self.receipt))
        result = doctor.plan_migration(self.target, self.manifest)
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(result["next_receipt"]["preserved_legacy"], [])
        self.assertEqual(result["next_receipt"]["requested_skills"], ["hallmark"])

    def test_migration_uses_only_matching_installed_provenance(self):
        record = next(r for r in self.receipt["skills"] if r["name"] == "hallmark")
        record.update(source={"type": "legacy"}, external_required=[{"name": "old", "version": "1"}],
                      catalog_digest="0" * 64)
        root = self.target / "hallmark"
        path = root / "PACKAGE_MANIFEST.json"
        manifest = load_manifest()
        manifest["package_version"] = self.receipt["package_version"]
        installed = next(e for e in manifest["skills"] if e["name"] == "hallmark")
        installed["source"] = {"type": "upstream", "path": "original"}
        installed["source_digest"] = "1" * 64
        installed["dependencies"]["external_required"] = [{"name": "tool", "version": "2"}]
        path.write_text(json.dumps(manifest))

        def migrated():
            record["installed_digest"] = PACKAGE.tree_digest(root)
            self.path.write_text(json.dumps(self.receipt))
            plan = doctor.plan_migration(self.target, self.manifest)
            self.assertEqual(plan["conflicts"], [])
            units = {r["name"]: r for r in plan["next_receipt"]["skills"]}
            self.assertNotIn("catalog_digest", units["brainstorming"])
            return units["hallmark"]

        unit = migrated()
        self.assertEqual(unit["source"], installed["source"])
        self.assertEqual(unit["external_required"], installed["dependencies"]["external_required"])
        metadata = {key: value for key, value in installed.items() if key != "source_digest"}
        self.assertEqual(unit["catalog_digest"],
                         hashlib.sha256(json.dumps(metadata, sort_keys=True).encode()).hexdigest())
        original = self.home / "original.json"
        path.rename(original)
        path.symlink_to(original)
        unit = migrated()
        self.assertEqual(unit["source"], record["source"])
        self.assertNotIn("catalog_digest", unit)
        path.unlink()
        manifest["package_version"] = "9.9.9"
        path.write_text(json.dumps(manifest))
        unit = migrated()
        self.assertEqual(unit["source"], record["source"])
        self.assertEqual(unit["external_required"], record["external_required"])
        self.assertNotIn("catalog_digest", unit)
        manifest["package_version"] = self.receipt["package_version"]
        del installed["dependencies"]["bundled"]
        path.write_text(json.dumps(manifest))
        self.assertEqual(migrated()["source"], record["source"])

    def test_manual_and_mode_are_never_adopted(self):
        self.path.unlink()
        mode = self.home / ".codex/charlies-stack/installation-receipt.json"
        mode.parent.mkdir()
        mode.write_text("not for reading")
        before = PACKAGE.tree_digest(self.home)
        report = doctor.inspect_target(self.target, "codex")
        self.assertTrue(report["mode_receipt"])
        self.assertIn(CONTENT, report["manual"])
        self.assertFalse(report["installation"]["managed"])
        self.assertNotIn("not for reading", json.dumps(report))
        self.assertEqual(before, PACKAGE.tree_digest(self.home))
        self.assert_blocked()

    def test_shadow_and_wrong_adapter_block_resolution(self):
        other = self.home / ".agents/skills" / CONTENT
        other.mkdir(parents=True)
        (other / "SKILL.md").write_text("manual")
        report = doctor.inspect_target(self.target, "codex")
        self.assertIn(CONTENT, report["duplicates"])
        self.assertIn(CONTENT, report["resolution"]["blocked"])
        self.assert_blocked()
        mismatch = doctor.inspect_target(self.target, "cursor")
        self.assertFalse(mismatch["adapter"]["compatible"])
        self.assertTrue(mismatch["conflicts"])

    def test_adapter_requires_explicit_metadata_even_when_hash_matches(self):
        entry = self.receipt["skills"][-1]
        root = self.target / CONTENT
        (root / "agents/openai.yaml").write_text("policy:\n  allow_implicit_invocation: true\n")
        entry["installed_digest"] = PACKAGE.tree_digest(root)
        self.path.write_text(json.dumps(self.receipt))
        self.assert_blocked()

    def test_doctor_cli_destinations_are_read_only(self):
        cli = str(ROOT / "scripts/doctor.sh")
        project = self.home / "project"
        for args, relative in (
            (["--scope", "project", "--project-dir", str(project), "--harness", "claude"],
             "project/.claude/skills"),
            (["--scope", "user", "--harness", "cursor"], ".agents/skills"),
            (["--target-dir", str(self.target)], ".codex/skills"),
        ):
            with self.subTest(args=args):
                before = PACKAGE.tree_digest(self.home)
                result = subprocess.run([cli, *args, "--json"], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["target_dir"], str(self.home / relative))
                self.assertIn("tools", report)
                self.assertEqual(report["discovery"], "unverified")
                self.assertEqual(report["execution"], "unverified")
                self.assertEqual(before, PACKAGE.tree_digest(self.home))
        self.assertNotEqual(subprocess.run([cli], capture_output=True).returncode, 0)

    def test_doctor_reports_package_evidence_and_legacy_root(self):
        record = next(r for r in self.receipt["skills"] if r["name"] == "charlies-workflow")
        record.update(license="recorded", source={"type": "legacy"}, capabilities=["legacy"])
        self.path.write_text(json.dumps(self.receipt))
        report = doctor.inspect_target(self.target, "codex")
        self.assertEqual(report["conflicts"], [])
        self.assertTrue(report["installation"]["managed"])
        self.assertEqual(report["installation"]["package_version"], "1.1.0")
        self.assertEqual(report["installation"]["catalog_version"], "2.0.0")
        unit = report["skills"]["charlies-workflow"]
        self.assertEqual(unit["license"], "recorded")
        self.assertEqual(unit["capabilities"], ["legacy"])
        self.assertEqual(unit["catalog"]["license"], "MIT")
        self.assertIsNone(report["skills"]["hallmark"]["license"])
        migrated = doctor.plan_migration(self.target, self.manifest)["next_receipt"]
        workflow = next(r for r in migrated["skills"] if r["name"] == "charlies-workflow")
        self.assertEqual(workflow["source"], record["source"])
        self.assertTrue(report["adapter"]["compatible"])
        self.assertIn("ffmpeg", report["tools"])
        user = doctor.inspect_target(self.home / ".agents/skills", "codex")
        self.assertTrue(user["legacy_receipt"])
        self.assertFalse(user["installation"]["managed"])


if __name__ == "__main__":
    unittest.main()
