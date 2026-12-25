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
from copy import deepcopy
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

    def case(self, name):
        fixture = json.loads(FIXTURE.read_text())
        return next(c for c in fixture["positive_cases"] + fixture["negative_cases"]
                    if c["id"] == name)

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
        case = self.case("benchmark-reel-bilingual")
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
        case = self.case("verified-master")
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

    def test_master_qa_is_language_specific(self):
        evaluate = self.contract()["evaluate"]
        case = self.case("verified-master")
        for changes in ({"language": "en"}, {"qa_language": "en"}, {"qa_language": None},
                        {"language": " ", "qa_language": " "}):
            with self.subTest(changes=changes):
                result = evaluate(dict(case, **changes))
                self.assertEqual(result["readiness"], "blocked")
                self.assertIn("language", result["pending"])
                self.assertFalse(result["publishable"])
        self.assertEqual(evaluate(dict(case, language="en", qa_language="en"))["readiness"],
                         "final")

    def test_benchmark_protocol_alone_is_not_proof(self):
        case = self.case("unverified-benchmark")
        case["evidence"].append("benchmark-protocol")
        result = self.contract()["evaluate"](case)
        self.assertEqual(result["readiness"], "blocked")
        self.assertEqual(result["pending"], ["benchmark-claims", "benchmark-measurements"])
        self.assertFalse(result["publishable"])

    def benchmark_master(self):
        case = self.case("unverified-benchmark")
        preview = self.case("benchmark-reel-bilingual")
        case["evidence"].append("benchmark-protocol")
        case["benchmark_claims"] = preview["benchmark_claims"]
        case["measurements"] = preview["measurements"]
        return case

    def test_benchmark_requires_independent_claim_approval(self):
        evaluate = self.contract()["evaluate"]
        case = self.benchmark_master()
        self.assertEqual(evaluate(case)["readiness"], "final")
        without_protocol = [item for item in case["evidence"] if item != "benchmark-protocol"]
        self.assertEqual(evaluate(dict(case, evidence=without_protocol))["pending"],
                         ["benchmark-protocol"])
        for change in ({"status": "blocked"}, {"status": "stale"}, {"status": None},
                       {"public_safe": "blocked"}, {"public_safe": None}):
            with self.subTest(change=change):
                invalid = deepcopy(case)
                invalid["benchmark_claims"]["B1"].update(change)
                self.assertEqual(evaluate(invalid)["pending"], ["benchmark-claims"])
        for ids in ([], ["B2"], ["B1", "B2"]):
            with self.subTest(ids=ids):
                self.assertEqual(evaluate(dict(case, claims=ids))["readiness"], "blocked")

    def test_benchmark_recomputes_claim_from_repeated_runs(self):
        evaluate = self.contract()["evaluate"]
        case = self.benchmark_master()
        for change in ({"command": " "}, {"source": None}, {"statistic": "best"},
                       {"candidate_config": case["measurements"]["B1"]["baseline_config"]},
                       {"warmups": -1}, {"baseline_ms": [135]}, {"candidate_ms": []},
                       {"candidate_ms": [0, 100, 101]}, {"baseline_ms": [True, 135, 137]},
                       {"candidate_ms": [100, 102, 103]}):
            with self.subTest(change=change):
                invalid = deepcopy(case)
                invalid["measurements"]["B1"].update(change)
                self.assertEqual(evaluate(invalid)["pending"], ["benchmark-measurements"])
        self.assertFalse(evaluate(dict(case, measurements={}))["publishable"])
        case["benchmark_claims"]["B1"]["speedup_percent"] = 36
        self.assertFalse(evaluate(case)["publishable"])
        case["measurements"]["B1"]["baseline_ms"] = [137, 134, 136]
        self.assertEqual(evaluate(case)["readiness"], "final")

    def test_master_reports_simulation_only(self):
        result = self.contract()["evaluate"](self.case("verified-master"))
        self.assertIs(result.get("simulation"), True)


if __name__ == "__main__":
    unittest.main()
