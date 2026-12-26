#!/usr/bin/env python3
"""Offline checks for the historical Stack inventory, not the live catalog."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from test_skill_package import load_package_module
from skill_relationships import load_manifest, resolve_bundled_closure

ROOT = Path(__file__).resolve().parents[1]
CONTENT = "charlies-content-workflow"
TATIROU = "tatirous-content-workflow"
PLAYWRIGHT = {"playwright", "playwright-interactive"}
EDITORIAL = {"viral-hooks", "viral-captions-and-ctas"}
EDITING = {
    "hyperframes", "general-video", "media-use", "motion-graphics",
    "hyperframes-core", "hyperframes-creative", "hyperframes-animation",
    "hyperframes-keyframes", "hyperframes-audio", "hyperframes-cli",
    "hyperframes-registry",
}
TRANSFER_TREES = {
    "agents": "23c74ed649baee6ab81bea11a8c59224663c2289",
    "codex": "4d11d17a5a91036abdfb26e4b16b53862675c882",
}


def transfer_tree(rows: list[dict]) -> str:
    # Git sorts directories as if their names ended with '/' (including prefixes).
    body = b"".join(
        f"40000 {row['name']}\0".encode() + bytes.fromhex(row["tree"])
        for row in sorted(rows, key=lambda row: row["name"] + "/")
    )
    return hashlib.sha1(b"tree %d\0" % len(body) + body).hexdigest()


def excluded_paths(root: Path) -> list[str]:
    forbidden = {".git", "transfer-metadata", "watch-dotgit.tar", ".DS_Store",
                 "install-skills.sh", "skill-lock-selected.json"}
    return sorted(path.relative_to(root).as_posix()
                  for folder in ("skills", "workflows", "packages")
                  for path in (root / folder).rglob("*")
                  if path.name in forbidden or path.name.startswith(".env"))


def synthetic_receipt(home: Path, legacy: list[str]) -> dict:
    """Seed invented skills and backups; keep one post-install edit for migration tests."""
    target = home / ".codex/skills"
    package = load_package_module()
    if not all(package.SKILL_NAME_PATTERN.fullmatch(name) for name in legacy):
        raise ValueError("Invalid legacy skill name")
    digest = package.tree_digest
    records = []
    resolved = resolve_bundled_closure(load_manifest(ROOT), ["charlies-workflow"])
    if set(resolved) != set(legacy):
        raise ValueError("legacy engineering dependency set changed")
    resolved.append(CONTENT)
    for index, name in enumerate(resolved):
        skill = target / name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(f"Fixture: {name}\n")
        installed = digest(skill)
        backup = None
        if index < 7:
            backup = target / ".charlies-workflow-skills/backups/fixture" / name
            backup.mkdir(parents=True)
            (backup / "SKILL.md").write_text(f"Previous: {name}\n")
        records.append({
            "name": name,
            "action": "replaced" if backup else "created",
            "source_digest": installed,
            "installed_digest": installed,
            "backup_path": backup.relative_to(target).as_posix() if backup else None,
            "backup_digest": digest(backup) if backup else None,
        })
    (target / CONTENT / "SKILL.md").write_text("Synthetic customization\n")
    return {
        "schema_version": 1, "target_dir": str(target), "scope": "custom",
        "package": "charlies-workflow-skills", "package_version": "1.2.0",
        "installed_at": "2026-08-26T01:29:24+00:00",
        "harness": "codex", "run_id": "fixture", "requested_skills": [CONTENT],
        "resolved_skills": resolved, "skills": records,
    }


class StackBaselineTests(unittest.TestCase):
    def setUp(self) -> None:
        path = ROOT / "evals/stack-baseline.json"
        self.assertTrue(path.is_file(), "missing Stack source inventory")
        self.baseline = json.loads(path.read_text(encoding="utf-8"))

    def check_row(self, row: dict) -> None:
        self.assertEqual(set(row), {
            "name", "target", "tree", "upstream", "license", "decision", "reason",
        })
        name = row["name"]
        self.assertRegex(name, r"^[a-z0-9-]+$")
        self.assertRegex(row["tree"], r"^[0-9a-f]{40}$")
        self.assertTrue(row["reason"].strip())
        self.assertNotRegex(row["reason"], r"(?i)\.git|watch-dotgit|transfer-metadata|"
                            r"install-skills|skill-lock-selected|/Users/|/home/|~/|\.DS_Store")
        if name in PLAYWRIGHT:
            expected = ("codex", "openai/skills", "Apache-2.0", "shared")
        elif name == CONTENT:
            expected = ("codex", "charliemr99/charlies-workflow-skills", "MIT", "included")
        elif name == TATIROU:
            expected = ("codex", "charliemr99/charlies-content-production-skills",
                        "NOASSERTION", "excluded")
        elif name == "watch":
            expected = ("codex", "bradautomates/claude-video", "MIT", "external_optional")
        elif name in EDITING or name in {"product-launch-video", "website-to-hyperframes"}:
            expected = ("agents", "heygen-com/hyperframes", "Apache-2.0",
                        "included" if name in EDITING else "external_optional")
        elif name == "review-animations":
            expected = ("agents", "emilkowalski/skills", "MIT", "external_optional")
        elif name.startswith("viral-"):
            expected = ("agents", "vyralcontent/content-skills", "MIT",
                        "included" if name in EDITORIAL else "external_optional")
        else:
            self.assertIn(name, {"ad-creative", "social-content", "video"})
            expected = ("agents", "coreyhaines31/marketingskills", "MIT", "external_optional")
        self.assertEqual((row["target"], row["upstream"], row["license"], row["decision"]),
                         expected, name)

    def test_inventory_accounts_for_all_sources(self) -> None:
        baseline = self.baseline
        self.assertEqual(set(baseline), {"revisions", "legacy_names", "transfer"})
        self.assertEqual(baseline["revisions"], {
            "engineering": "933954081f4fd8750b4edf79d73b435d52856ae7",
            "content_pr": "73def40a4f8154319ee8e920599af2c5bc306efb",
            "transfer": "317aa3596469e6433101f613e7ef627c76ec71c9",
            "mode": "dfb45595d31ea5ab77164703fce60982b64c6ecb",
        })
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(set(baseline["legacy_names"])), 13)
        self.assertTrue(set(baseline["legacy_names"]) <= {s["name"] for s in manifest["skills"]})
        self.assertEqual(len(baseline["transfer"]), 29)
        self.assertEqual(len({r["name"] for r in baseline["transfer"]}), 29)
        shared = set(baseline["legacy_names"]) & {r["name"] for r in baseline["transfer"]}
        self.assertEqual(sorted(shared), ["playwright", "playwright-interactive"])
        for row in baseline["transfer"]:
            with self.subTest(name=row["name"]):
                self.check_row(row)
        for target, tree in TRANSFER_TREES.items():
            rows = [r for r in baseline["transfer"] if r["target"] == target]
            self.assertEqual(len(rows), 24 if target == "agents" else 5)
            self.assertEqual(transfer_tree(rows), tree)
        for name in shared:
            for filename in ("LICENSE.txt", "NOTICE.txt"):
                self.assertTrue((ROOT / "skills" / name / filename).read_text().strip())

    def test_rejects_missing_or_incompatible_license(self) -> None:
        row = dict(self.baseline["transfer"][0])
        del row["license"]
        with self.assertRaises(AssertionError):
            self.check_row(row)
        for name in ("hyperframes", TATIROU):
            row = next(r for r in self.baseline["transfer"] if r["name"] == name)
            with self.assertRaises(AssertionError):
                self.check_row(dict(row, license="MIT", decision="included"))

    def test_rejects_transfer_metadata(self) -> None:
        self.assertEqual(excluded_paths(ROOT), [])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            unit = root / "skills/playwright"
            unit.mkdir(parents=True)
            (unit / "SKILL.md").touch()
            self.assertEqual(excluded_paths(root), [])
            (unit / "watch-dotgit.tar").touch()
            self.assertEqual(excluded_paths(root), ["skills/playwright/watch-dotgit.tar"])
        row = self.baseline["transfer"][1]
        for path in (".git/config", "transfer-metadata/watch-dotgit.tar", "install-skills.sh",
                     "payload/skill-lock-selected.json", ".DS_Store", "~/skills/example"):
            with self.subTest(path=path), self.assertRaises(AssertionError):
                self.check_row(dict(row, files=[path]))
            with self.subTest(reason=path), self.assertRaises(AssertionError):
                self.check_row(dict(row, reason=path))

    def test_fixture_rejects_paths_as_skill_names(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            with self.assertRaises(ValueError):
                synthetic_receipt(Path(home), ["nested/skill"])
            self.assertFalse(list(Path(home).iterdir()))

    def test_synthetic_legacy_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            receipt_fixture = synthetic_receipt(Path(home), self.baseline["legacy_names"])
            self.assertEqual(len(receipt_fixture["skills"]), 14)
            self.assertEqual(receipt_fixture["scope"], "custom")
            self.assertEqual(receipt_fixture["package_version"], "1.2.0")
            self.assertEqual(receipt_fixture["resolved_skills"][-2:], ["charlies-workflow", CONTENT])
            self.assertEqual(sum(r["action"] == "replaced" for r in receipt_fixture["skills"]), 7)
            target = Path(receipt_fixture["target_dir"])
            digest = load_package_module().tree_digest
            changed = []
            for row in receipt_fixture["skills"]:
                if row["action"] == "replaced":
                    self.assertEqual(digest(target / row["backup_path"]), row["backup_digest"])
                if digest(target / row["name"]) != row["installed_digest"]:
                    changed.append(row["name"])
            self.assertEqual(changed, [CONTENT])


if __name__ == "__main__":
    unittest.main()
