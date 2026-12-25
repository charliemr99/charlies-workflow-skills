#!/usr/bin/env python3
"""Isolated content installs and deterministic contract regressions."""

import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "charlies-content-workflow"
UNIT = ROOT / "workflows" / NAME
FIXTURE = ROOT / "evals" / f"{NAME}-contract.json"


class ContentWorkflowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)

    def contract(self):
        checker = ROOT / "scripts/check-content-workflow-contract.py"
        self.assertTrue(checker.is_file(), "missing independent content contract")
        return runpy.run_path(str(checker))

    def test_creator_without_engineering(self):
        for harness in ("codex", "claude", "cursor"):
            with self.subTest(harness=harness):
                target = self.home / harness
                result = subprocess.run(
                    [sys.executable, str(ROOT / "scripts/skill-package.py"), "install",
                     "--skill", NAME, "--harness", harness, "--target-dir", str(target)],
                    cwd=self.home, env={**os.environ, "HOME": str(self.home)},
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                installed = {p.parent.name for p in target.glob("*/SKILL.md")}
                self.assertNotIn("charlies-workflow", installed)
                self.assertNotIn("charlies-stack", installed)
                self.assertEqual(installed, {NAME})
                unit = target / NAME
                self.assertEqual((unit / "PACKAGE_LICENSE.txt").read_bytes(),
                                 (ROOT / "LICENSE").read_bytes())
                self.assertEqual("disable-model-invocation: true" in
                                 (unit / "SKILL.md").read_text(), harness != "codex")
                contract = self.contract()
                contract["validate_unit"](unit)
                cases = contract["evaluate_fixtures"](json.loads(FIXTURE.read_text()))
                previews = cases["benchmark-reel-bilingual"]["previews"]
                self.assertEqual(set(previews), {"en", "es"})
                unverified_benchmark = cases["unverified-benchmark"]
                self.assertFalse(unverified_benchmark["publishable"])
                camera_placeholder = cases["camera-placeholder"]
                self.assertNotEqual(camera_placeholder["readiness"], "final")
                self.assertIn("captions", cases["incomplete-captions"]["pending"])
                self.assertEqual(cases["script-only"]["readiness"], "script")
                for name in ("translation", "caption-rewrite"):
                    self.assertEqual(cases[name]["readiness"], "direct")
                    self.assertFalse(cases[name]["previews"])

    def test_portable_planning(self):
        local = UNIT / "references/planning.md"
        self.assertTrue(local.is_file(), "content must ship its own planning contract")
        self.assertEqual(local.read_bytes(), (ROOT / "packages/shared/planning.md").read_bytes())

    def test_rejects_lost_gates(self):
        validate = self.contract()["validate_unit"]
        copy = self.home / NAME
        shutil.copytree(UNIT, copy)
        validate(copy)
        for resource, phrase in (
            ("SKILL.md", "explicitly invoked Stack"),
            ("agents/openai.yaml", "$charlies-content-workflow"),
            ("agents/openai.yaml", "allow_implicit_invocation: false"),
            ("references/planning.md", "plan_source_spec_sha256"),
            ("references/content-brief-and-research.md", "Capture date"),
            ("references/claims-and-evidence.md", "within 24 hours"),
            ("references/production-and-hyperframes.md", "visual approval"),
            ("references/final-av-qa-and-handoff.md", "HDR-to-SDR"),
        ):
            with self.subTest(phrase=phrase):
                path = copy / resource
                original = path.read_text()
                self.assertIn(phrase, original)
                path.write_text(original.replace(phrase, "removed"))
                with self.assertRaises(AssertionError):
                    validate(copy)
                path.write_text(original)

    def test_bilingual_preview_requires_both_voice_timings(self):
        evaluate = self.contract()["evaluate"]
        fixture = json.loads(FIXTURE.read_text())
        case = next(c for c in fixture["positive_cases"] if c["id"] == "benchmark-reel-bilingual")
        shots = case["previews"]
        shots["es"]["cut_seconds"] = shots["en"]["voice_seconds"]
        self.assertEqual(evaluate(case)["readiness"], "blocked")
        del shots["es"]
        self.assertEqual(evaluate(case)["readiness"], "blocked")

    def test_rejects_mandatory_tools(self):
        validate = self.contract()["validate_unit"]
        copy = self.home / NAME
        shutil.copytree(UNIT, copy)
        for resource, instruction in (
            ("claims-and-evidence.md", "Benchmarks are mandatory."),
            ("production-and-hyperframes.md", "Every request requires HyperFrames."),
        ):
            with self.subTest(resource=resource):
                path = copy / "references" / resource
                original = path.read_text()
                path.write_text(original + instruction)
                with self.assertRaises(AssertionError):
                    validate(copy)
                path.write_text(original)

    def test_final_requires_each_check_and_matching_hash(self):
        evaluate = self.contract()["evaluate"]
        fixture = json.loads(FIXTURE.read_text())
        case = next(c for c in fixture["positive_cases"] if c["id"] == "verified-master")
        master = evaluate(case)
        self.assertEqual(master["readiness"], "final")
        self.assertTrue({"language", "sha256", "qa", "claims", "readiness", "pending"} <= master.keys())
        for check in ("full-decode", "probe", "audio", "sync", "captions", "color",
                      "framing", "motion-text", "b-roll", "visual-approval",
                      "final-claim-reconciliation", "freshness"):
            with self.subTest(check=check):
                evidence = [item for item in case["evidence"] if item != check]
                blocked = evaluate(dict(case, evidence=evidence))
                self.assertIn(check, blocked["pending"])
                self.assertFalse(blocked["publishable"])
        for digest in ("", "invalid", "0" * 64):
            self.assertFalse(evaluate(dict(case, sha256=digest))["publishable"])


if __name__ == "__main__":
    unittest.main()
