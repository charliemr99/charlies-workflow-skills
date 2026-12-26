#!/usr/bin/env python3
"""Regression tests for workflow contract validation helpers."""

from __future__ import annotations

import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

from skill_relationships import catalog, load_manifest, source_dir


MODULE_PATH = Path(__file__).with_name("check-workflow-contract.py")
ROOT = MODULE_PATH.parents[1]
SPEC = importlib.util.spec_from_file_location("check_workflow_contract", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"Unable to load {MODULE_PATH}")
CONTRACT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CONTRACT)
ENTRIES = catalog(load_manifest(ROOT))["entries"]


def unit(name: str) -> Path:
    return source_dir(ROOT, ENTRIES[name])


class RequireExplicitOnlyTests(unittest.TestCase):
    def assert_rejected(self, content: str) -> None:
        with tempfile.TemporaryDirectory() as directory:
            metadata = Path(directory) / "openai.yaml"
            metadata.write_text(content, encoding="utf-8")
            with self.assertRaisesRegex(
                AssertionError,
                "invalid or empty YAML structure|implicit invocation must remain disabled",
            ):
                CONTRACT.require_explicit_only(metadata)

    def test_rejects_empty_yaml_with_assertion(self) -> None:
        self.assert_rejected("")

    def test_rejects_null_policy_with_assertion(self) -> None:
        self.assert_rejected("policy:\n")

    def test_accepts_explicit_only_policy(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            metadata = Path(directory) / "openai.yaml"
            metadata.write_text(
                "policy:\n  allow_implicit_invocation: false\n",
                encoding="utf-8",
            )
            CONTRACT.require_explicit_only(metadata)


class RequireTextTests(unittest.TestCase):
    def test_accepts_wrapped_prose(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "action.md"
            path.write_text("Pre-review Artifact\nSafety Gate", encoding="utf-8")
            CONTRACT.require_text(path, ["Pre-review Artifact Safety Gate"])

    def test_rejects_missing_words(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "action.md"
            path.write_text("Pre-review Gate", encoding="utf-8")
            with self.assertRaisesRegex(AssertionError, "missing"):
                CONTRACT.require_text(path, ["Pre-review Artifact Safety Gate"])


class RequireOrderedTextTests(unittest.TestCase):
    def test_accepts_required_lifecycle_order(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "action.md"
            path.write_text(
                "promote decisions\nreview candidate\nship verdict\npublish\ndelete artifacts\n",
                encoding="utf-8",
            )
            CONTRACT.require_ordered_text(
                path,
                [
                    "promote decisions",
                    "review candidate",
                    "ship verdict",
                    "publish",
                    "delete artifacts",
                ],
            )

    def test_rejects_cleanup_before_review(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "action.md"
            path.write_text(
                "delete artifacts\nreview candidate\nship verdict\npublish\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(AssertionError, "out of order"):
                CONTRACT.require_ordered_text(
                    path,
                    ["review candidate", "ship verdict", "delete artifacts", "publish"],
                )

    def test_rejects_reusing_an_overlapping_phrase(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "action.md"
            path.write_text("review candidate\nship verdict\n", encoding="utf-8")
            with self.assertRaisesRegex(AssertionError, "out of order"):
                CONTRACT.require_ordered_text(
                    path,
                    ["review candidate", "candidate"],
                )


class AuthoredFileCoverageTests(unittest.TestCase):
    def test_contract_scans_repo_owned_validation_files(self) -> None:
        source = MODULE_PATH.read_text(encoding="utf-8")
        for path_expression in [
            'ROOT / "scripts" / "check-workflow-contract.py"',
            'ROOT / "scripts" / "test_check_workflow_contract.py"',
            'ROOT / "scripts" / "check-lifecycle-proof.py"',
            'ROOT / "scripts" / "test_check_lifecycle_proof.py"',
            'ROOT / "scripts" / "eval-workflow.py"',
            'ROOT / "scripts" / "test_eval_workflow.py"',
            'ROOT / "scripts" / "eval-full-lifecycle.py"',
            'ROOT / "scripts" / "test_eval_full_lifecycle.py"',
            'ROOT / "scripts" / "skill_relationships.py"',
            'ROOT / "scripts" / "check-skill-relationships.py"',
            'ROOT / "scripts" / "test_check_skill_relationships.py"',
            'ROOT / "scripts" / "skill-package.py"',
            'ROOT / "scripts" / "test_skill_package.py"',
            'ROOT / "scripts" / "install.sh"',
            'ROOT / "scripts" / "uninstall.sh"',
            'ROOT / "scripts" / "validate.sh"',
            'ROOT / ".github" / "workflows" / "validate.yml"',
            'ROOT / "scripts" / "vendor" / "openai-skill-creator" / "NOTICE.md"',
            'ROOT / "evals" / "deterministic-lifecycle.json"',
            'ROOT / "evals" / "charlies-workflow-full-lifecycle.json"',
            'ROOT / "evals" / "oracles" / "feedback-inbox.mjs"',
            'ROOT / "docs" / "compatibility.md"',
            'ROOT / "docs" / "e2e-validation.md"',
            'ROOT / "LICENSE"',
        ]:
            self.assertIn(path_expression, source)


class PackageCoherenceTests(unittest.TestCase):
    def test_ci_actions_are_pinned_to_full_commit_shas(self) -> None:
        workflow = (
            ROOT / ".github" / "workflows" / "validate.yml"
        ).read_text(encoding="utf-8")
        revisions = re.findall(r"uses:\s+[^@\s]+@([^\s#]+)", workflow)
        self.assertTrue(revisions)
        self.assertTrue(
            all(re.fullmatch(r"[0-9a-f]{40}", revision) for revision in revisions)
        )

    def test_docs_and_validation_expose_portability_and_reversibility(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        compatibility_path = ROOT / "docs" / "compatibility.md"
        self.assertTrue(compatibility_path.is_file())
        compatibility = compatibility_path.read_text(encoding="utf-8")
        normalized_compatibility = " ".join(compatibility.split())
        validation = (ROOT / "scripts" / "validate.sh").read_text(encoding="utf-8")
        workflow = (
            ROOT / ".github" / "workflows" / "validate.yml"
        ).read_text(encoding="utf-8")
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")

        for phrase in [
            "Codex-first, portable by the Agent Skills format",
            "deterministic contract proof",
            "project install",
            "user install",
            "selective install",
            "receipt",
            "uninstall",
        ]:
            self.assertIn(phrase, readme)
        for phrase in [
            "Real Codex and Claude Code lifecycle runs have been measured",
            "Cursor remains pending",
            "Hallmark network and third-party asset boundary",
        ]:
            self.assertIn(phrase, normalized_compatibility)
        self.assertIn("Charlie-authored skill bodies are MIT", license_text)

        for command in [
            "test_check_skill_relationships.py",
            "test_skill_package.py",
            "test_check_lifecycle_proof.py",
            "test_eval_full_lifecycle.py",
            "check-skill-relationships.py",
            "check-lifecycle-proof.py",
            "skills-ref==0.1.1",
            "agentskills validate",
        ]:
            self.assertIn(command, validation)
        for command in [
            "scripts/install.sh",
            "scripts/uninstall.sh",
            "--scope project",
            "--scope user",
        ]:
            self.assertIn(command, workflow)

    def test_charlie_routes_helpers_through_a_portable_loading_contract(self) -> None:
        helper_loading = (
            unit("charlies-workflow")
            / "references"
            / "helper-loading.md"
        )
        self.assertTrue(helper_loading.is_file())
        self.assertIn(
            "bundled sibling",
            helper_loading.read_text(encoding="utf-8"),
        )
        content = helper_loading.read_text(encoding="utf-8")
        self.assertLess(
            content.index("bundled sibling"),
            content.index("Native harness lookup"),
        )
        self.assertIn("contract preserves Charlie's ownership", content)

    def test_public_bundle_omits_competing_executing_plans_helper(self) -> None:
        self.assertNotIn("executing-plans", ENTRIES)

    def test_adapted_helpers_do_not_bypass_charlie_artifact_ownership(self) -> None:
        brainstorming = (
            unit("brainstorming") / "SKILL.md"
        ).read_text(encoding="utf-8")
        writing_plans = (
            unit("writing-plans") / "SKILL.md"
        ).read_text(encoding="utf-8")
        subagents = (
            unit("subagent-driven-development") / "SKILL.md"
        ).read_text(encoding="utf-8")

        self.assertNotIn("docs/superpowers/specs", brainstorming)
        self.assertNotIn("Spec written and committed", brainstorming)
        self.assertNotIn("docs/superpowers/plans", writing_plans)
        self.assertNotIn("superpowers:executing-plans", writing_plans)
        self.assertNotIn("requesting-code-review", subagents)
        self.assertNotIn("finishing-a-development-branch", subagents)

    def test_manifest_declares_relationship_and_activation_metadata(self) -> None:
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest.get("schema_version"), 2)
        self.assertEqual(unit("charlies-workflow"), ROOT / "skills/charlies-workflow")
        self.assertEqual(ENTRIES["charlies-workflow"]["kind"], "workflow")
        self.assertRegex(manifest.get("package_version", ""), r"^\d+\.\d+\.\d+$")
        for skill in manifest["skills"]:
            with self.subTest(skill=skill.get("name")):
                self.assertIn("license", skill)
                self.assertIn("adapted", skill)
                self.assertIn("activation", skill)
                self.assertIsInstance(skill["activation"].get("implicit"), bool)
                self.assertIn("dependencies", skill)
                self.assertIn("bundled", skill["dependencies"])
                self.assertIn("external_optional", skill["dependencies"])
                self.assertIn("external_required", skill["dependencies"])
                self.assertIn("source", skill)

    def test_manifest_records_exact_adaptation_provenance(self) -> None:
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        actual = {skill["name"]: skill["adapted"] for skill in manifest["skills"]}
        expected = {
            "charlies-workflow": False,
            "hallmark": True,
            "emil-design-eng": False,
            "ui-ux-pro-max": True,
            "doc-it": True,
            "pr-title-and-description": False,
            "playwright": True,
            "playwright-interactive": True,
            "brainstorming": True,
            "writing-plans": True,
            "test-driven-development": False,
            "using-git-worktrees": False,
            "subagent-driven-development": True,
        }
        for name, adapted in expected.items():
            with self.subTest(name=name):
                self.assertIs(actual[name], adapted)
                self.assertEqual(ENTRIES[name]["harnesses"], ["codex", "claude", "cursor"])
                if name != "charlies-workflow":
                    self.assertEqual(ENTRIES[name]["kind"], "helper")

    def test_source_frontmatter_stays_within_both_validator_schemas(self) -> None:
        for name in ENTRIES:
            skill_file = unit(name) / "SKILL.md"
            with self.subTest(skill=skill_file.parent.name):
                frontmatter = skill_file.read_text(encoding="utf-8").split(
                    "---", 2
                )[1]
                self.assertNotIn("compatibility:", frontmatter)

    def test_vendored_ui_resources_use_repository_line_endings(self) -> None:
        skill_root = unit("ui-ux-pro-max")
        resources = [
            *sorted((skill_root / "data").rglob("*")),
            *sorted((skill_root / "scripts").rglob("*")),
        ]
        for resource in resources:
            if not resource.is_file():
                continue
            with self.subTest(resource=resource.relative_to(skill_root)):
                content = resource.read_bytes()
                self.assertNotIn(b"\r\n", content)
                text = content.decode("utf-8")
                self.assertTrue(
                    all(line == line.rstrip(" \t") for line in text.splitlines())
                )


if __name__ == "__main__":
    unittest.main()
