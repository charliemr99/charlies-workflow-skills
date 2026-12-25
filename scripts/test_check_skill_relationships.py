#!/usr/bin/env python3
"""Behavioral tests for the bundled skill relationship graph."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import ModuleType


MODULE_PATH = Path(__file__).with_name("skill_relationships.py")


def load_relationships() -> ModuleType:
    if not MODULE_PATH.is_file():
        raise AssertionError(f"Missing relationship module: {MODULE_PATH}")
    spec = importlib.util.spec_from_file_location("skill_relationships", MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def skill_entry(
    name: str,
    *,
    bundled: list[str] | None = None,
    implicit: bool = True,
) -> dict[str, object]:
    return {
        "name": name,
        "category": "test",
        "ownership": "greenbyte-authored",
        "license": "MIT",
        "adapted": False,
        "activation": {
            "role": "routed-helper" if implicit else "explicit-entry",
            "implicit": implicit,
        },
        "dependencies": {
            "bundled": bundled or [],
            "external_optional": [],
        },
        "required_resources": [],
        "source": {"type": "repository-owned"},
    }


class PackageFixture:
    def __init__(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        (self.root / "skills").mkdir()
        self.entries: list[dict[str, object]] = []

    def close(self) -> None:
        self.temporary.cleanup()

    def add_skill(
        self,
        name: str,
        *,
        body: str = "# Test Skill\n",
        bundled: list[str] | None = None,
        implicit: bool = True,
        codex_explicit: bool = False,
    ) -> None:
        skill = self.root / "skills" / name
        skill.mkdir()
        (skill / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: Test skill {name}.\nlicense: MIT\n---\n\n{body}",
            encoding="utf-8",
        )
        if codex_explicit:
            metadata = skill / "agents"
            metadata.mkdir()
            (metadata / "openai.yaml").write_text(
                "policy:\n  allow_implicit_invocation: false\n",
                encoding="utf-8",
            )
        self.entries.append(
            skill_entry(name, bundled=bundled, implicit=implicit)
        )

    def add_catalog(self) -> None:
        self.add_skill("helper")
        self.add_skill("sample", bundled=["helper"], implicit=False, codex_explicit=True)
        (self.root / "workflows").mkdir()
        (self.root / "skills/sample").rename(self.root / "workflows/sample")
        private = self.root / "packages/internal"
        private.mkdir(parents=True)
        (private / "SKILL.md").write_text("Private only\n", encoding="utf-8")
        for entry in self.entries:
            workflow = entry["name"] == "sample"
            entry.update(
                kind="workflow" if workflow else "helper",
                package_path="workflows/sample" if workflow else "skills/helper",
                harnesses=["codex", "claude", "cursor"],
                capabilities=[],
                resources=["packages/internal"] if workflow else [],
                routing={},
            )
            entry["dependencies"]["external_required"] = []
        self.write_manifest(version=2)

    def write_manifest(self, version: int = 1) -> None:
        document = {
            "schema_version": version,
            "name": "test-package",
            "package_version": "1.0.0",
            "skills": self.entries,
        }
        (self.root / "manifest.json").write_text(
            json.dumps(document, indent=2) + "\n",
            encoding="utf-8",
        )


class SkillRelationshipTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = PackageFixture()

    def tearDown(self) -> None:
        self.fixture.close()

    def test_router_catalog_requires_complete_explicit_workflows(self) -> None:
        relationships = load_relationships()
        manifest = relationships.load_manifest()
        for entry in manifest["skills"]:
            if entry["kind"] != "workflow":
                continue
            for change in (
                {"activation": {"role": "explicit-entry", "implicit": True}},
                {"routing": {}},
                {"routing": dict(entry["routing"], outputs=[])},
                {"routing": dict(entry["routing"], inputs="any")},
                {"routing": dict(entry["routing"], deliverables=[None])},
            ):
                with self.subTest(name=entry["name"], change=change):
                    changed = [dict(item, **change) if item is entry else item
                               for item in manifest["skills"]]
                    with self.assertRaises(AssertionError):
                        relationships.catalog(dict(manifest, skills=changed))

    def test_catalog_keeps_sources_and_installs_distinct(self) -> None:
        relationships = load_relationships()
        self.fixture.add_catalog()
        root = self.fixture.root
        self.fixture.entries[1]["source"]["path"] = "upstream/unrelated"
        self.fixture.entries[1]["required_resources"] = ["agents/openai.yaml"]
        self.fixture.entries[1]["dependencies"]["external_required"] = [
            {"name": "external", "version": "1.2.3"}
        ]
        self.fixture.write_manifest(version=2)
        relationships.validate_activation_policies(root)
        relationships.validate_all(root)
        manifest = relationships.load_manifest(root)
        entry = manifest["skills"][1]
        self.assertEqual(relationships.source_dir(root, entry), root / "workflows/sample")
        self.assertEqual(
            relationships.resolve_bundled_closure(manifest, ["sample"]),
            ["helper", "sample"],
        )
        index = relationships.catalog(manifest)
        self.assertNotIn("internal", index["entries"])
        self.assertEqual(
            index, {"entries": {"helper": manifest["skills"][0], "sample": entry}}
        )

    def test_catalog_rejects_invalid_public_entries_and_references(self) -> None:
        relationships = load_relationships()
        self.fixture.add_catalog()
        helper, workflow = self.fixture.entries
        for changes, message in [
            ({"name": "helper"}, "duplicate"),
            ({"kind": "internal"}, "kind"),
            ({"package_path": "packages/internal"}, "package_path"),
            ({"package_path": "workflows/../skills/sample"}, "package_path"),
            ({"resources": ["skills/helper"]}, "resource"),
            ({"resources": ["packages/missing"]}, "resource"),
            ({"harnesses": ["other"]}, "harnesses"),
            ({"capabilities": "bad"}, "capabilities"),
            ({"routing": []}, "routing"),
        ]:
            with self.subTest(changes=changes):
                self.fixture.entries = [helper, {**workflow, **changes}]
                self.fixture.write_manifest(version=2)
                with self.assertRaisesRegex(AssertionError, message):
                    relationships.validate_manifest_graph(self.fixture.root)
        self.fixture.entries = [helper, workflow]
        for key, values, message in [
            ("external_required", [{"name": "external"}], "external_required"),
            ("bundled", ["internal"], "missing bundled dependency"),
            ("bundled", ["sample"], "dependency cycle"),
        ]:
            with self.subTest(values=values):
                helper["dependencies"][key] = values
                self.fixture.write_manifest(version=2)
                with self.assertRaisesRegex(AssertionError, message):
                    relationships.validate_manifest_graph(self.fixture.root)
                helper["dependencies"][key] = []

    def test_workflow_links_and_source_symlinks_cannot_escape(self) -> None:
        relationships = load_relationships()
        self.fixture.add_catalog()
        root = self.fixture.root
        workflow = root / "workflows/sample"
        link = workflow / "guide.md"
        link.write_text("[private](../../packages/internal/SKILL.md)", encoding="utf-8")
        with self.assertRaisesRegex(AssertionError, "escapes skill root"):
            relationships.validate_markdown_links(root)
        for path in (workflow / "alias", root / "packages/internal/alias"):
            with self.subTest(path=path):
                path.symlink_to(root / "skills/helper")
                with self.assertRaisesRegex(AssertionError, "symlink"):
                    relationships.validate_manifest_graph(root)
                path.unlink()
        workflow.rename(root / "outside")
        workflow.symlink_to(root / "outside")
        with self.assertRaisesRegex(AssertionError, "symlink"):
            relationships.source_dir(root, self.fixture.entries[1])

    def test_public_tree_cannot_expose_a_nested_private_unit(self) -> None:
        relationships = load_relationships()
        self.fixture.add_catalog()
        nested = self.fixture.root / "workflows/sample/internal"
        nested.mkdir()
        (nested / "SKILL.md").write_text("Private\n", encoding="utf-8")
        with self.assertRaisesRegex(AssertionError, "nested SKILL.md"):
            relationships.validate_manifest_graph(self.fixture.root)

    def test_no_silent_policy_downgrade(self):
        self.fixture.add_catalog()
        relationships = load_relationships()
        manifest = relationships.load_manifest(self.fixture.root)
        manifest.pop("schema_version")
        with self.assertRaisesRegex(AssertionError, "schema_version"):
            relationships.catalog(manifest)
        manifest["schema_version"] = 1
        with self.assertRaisesRegex(AssertionError, "v2"):
            relationships.catalog(manifest)

    def test_catalog_normalizes_legacy_entries_without_mutating_manifest(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha")
        self.fixture.write_manifest()
        manifest = relationships.load_manifest(self.fixture.root)
        entry = relationships.catalog(manifest)["entries"]["alpha"]
        self.assertEqual(entry["package_path"], "skills/alpha")
        self.assertEqual(entry["kind"], "helper")
        self.assertEqual(entry["dependencies"]["external_required"], [])
        self.assertNotIn("external_required", manifest["skills"][0]["dependencies"])

    def test_manifest_must_match_skill_directories(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha")
        (self.fixture.root / "skills" / "orphan").mkdir()
        (self.fixture.root / "skills" / "orphan" / "SKILL.md").write_text(
            "---\nname: orphan\ndescription: Orphan.\n---\n",
            encoding="utf-8",
        )
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "manifest.*directories"):
            relationships.validate_manifest_graph(self.fixture.root)

    def test_orphan_directory_without_skill_file_is_rejected(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha")
        (self.fixture.root / "skills" / "orphan").mkdir()
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "missing SKILL.md"):
            relationships.validate_manifest_graph(self.fixture.root)

    def test_missing_bundled_dependency_is_rejected(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha", bundled=["missing"])
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "missing bundled dependency"):
            relationships.validate_manifest_graph(self.fixture.root)

    def test_dependency_cycle_is_rejected(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha", bundled=["beta"])
        self.fixture.add_skill("beta", bundled=["alpha"])
        self.fixture.write_manifest()

        manifest = relationships.load_manifest(self.fixture.root)
        with self.assertRaisesRegex(AssertionError, "dependency cycle"):
            relationships.resolve_bundled_closure(manifest, ["alpha"])

    def test_missing_relative_markdown_link_is_rejected(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha", body="[Missing](references/nope.md)\n")
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "missing link target"):
            relationships.validate_markdown_links(self.fixture.root)

    def test_missing_package_markdown_link_is_rejected(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha")
        self.fixture.write_manifest()
        (self.fixture.root / "README.md").write_text(
            "[Missing package doc](docs/missing.md)\n", encoding="utf-8"
        )

        with self.assertRaisesRegex(AssertionError, "missing link target"):
            relationships.validate_markdown_links(self.fixture.root)

    def test_missing_reference_style_link_is_rejected(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill(
            "alpha",
            body="Read [the guide][guide].\n\n[guide]: references/missing.md\n",
        )
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "missing link target"):
            relationships.validate_markdown_links(self.fixture.root)

    def test_relative_link_may_not_escape_skill_root(self) -> None:
        relationships = load_relationships()
        (self.fixture.root / "outside.md").write_text("outside\n", encoding="utf-8")
        self.fixture.add_skill("alpha", body="[Outside](../../outside.md)\n")
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "escapes skill root"):
            relationships.validate_markdown_links(self.fixture.root)

    def test_external_links_are_allowed(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill(
            "alpha",
            body="[Web](https://example.com) [Mail](mailto:test@example.com)\n",
        )
        self.fixture.write_manifest()

        relationships.validate_markdown_links(self.fixture.root)

    def test_explicit_activation_requires_codex_policy(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha", implicit=False)
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "explicit activation.*openai.yaml"):
            relationships.validate_activation_policies(self.fixture.root)

    def test_explicit_entry_cannot_allow_implicit_activation(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha", implicit=True)
        self.fixture.entries[0]["activation"]["role"] = "explicit-entry"
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "explicit-entry.*implicit false"):
            relationships.validate_manifest_graph(self.fixture.root)

    def test_routed_helper_cannot_disable_implicit_activation(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha", implicit=False, codex_explicit=True)
        self.fixture.entries[0]["activation"]["role"] = "routed-helper"
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "routed-helper.*implicit true"):
            relationships.validate_manifest_graph(self.fixture.root)

    def test_closure_is_stable_and_dependency_first(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha", bundled=["charlie", "beta"])
        self.fixture.add_skill("beta")
        self.fixture.add_skill("charlie", bundled=["beta"])
        self.fixture.write_manifest()

        manifest = relationships.load_manifest(self.fixture.root)

        self.assertEqual(
            relationships.resolve_bundled_closure(manifest, ["alpha"]),
            ["beta", "charlie", "alpha"],
        )

    def test_machine_local_source_path_is_rejected(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha")
        self.fixture.entries[0]["source"] = {
            "type": "repository-owned",
            "path": "/Users/example/.codex/skills/alpha",
        }
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "machine-local source path"):
            relationships.validate_manifest_graph(self.fixture.root)

    def test_missing_declared_resource_is_rejected(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha")
        self.fixture.entries[0]["required_resources"] = ["scripts/search.py"]
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "required resource"):
            relationships.validate_manifest_graph(self.fixture.root)

    def test_third_party_cannot_claim_repository_owned_source(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha")
        self.fixture.entries[0]["ownership"] = "third-party"
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "repository-owned.*ownership"):
            relationships.validate_manifest_graph(self.fixture.root)

    def test_upstream_source_requires_a_provenance_locator(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha")
        self.fixture.entries[0]["ownership"] = "third-party"
        self.fixture.entries[0]["source"] = {"type": "upstream"}
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "upstream source.*repository or package"):
            relationships.validate_manifest_graph(self.fixture.root)

    def test_upstream_repository_requires_an_immutable_commit(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha")
        self.fixture.entries[0]["ownership"] = "third-party"
        self.fixture.entries[0]["source"] = {
            "type": "upstream",
            "repository": "example/upstream",
        }
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "immutable commit"):
            relationships.validate_manifest_graph(self.fixture.root)

    def test_adapted_ownership_requires_adapted_source_taxonomy(self) -> None:
        relationships = load_relationships()
        self.fixture.add_skill("alpha")
        self.fixture.entries[0]["ownership"] = "third-party-adapted"
        self.fixture.entries[0]["adapted"] = True
        self.fixture.entries[0]["source"] = {
            "type": "upstream",
            "repository": "example/upstream",
            "commit": "a" * 40,
        }
        self.fixture.write_manifest()

        with self.assertRaisesRegex(AssertionError, "ownership.*source type"):
            relationships.validate_manifest_graph(self.fixture.root)


if __name__ == "__main__":
    unittest.main()
