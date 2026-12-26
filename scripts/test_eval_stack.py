"""Synthetic checks only: never start a harness or contact a remote."""

import importlib.util
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


SCRIPT = Path(__file__).with_name("eval-stack.py")
CANDIDATE = "a" * 40


def observation(variant="direct", **changes):
    return {
        "case": "feedback-inbox", "harness": "codex", "variant": variant,
        "evidence": "live", "model": "fixture", "effort": "high",
        "versions": {"cli": "1", "package": CANDIDATE, "tools": {"fixture": "2"}}, "input_hash": "same",
        "isolated": True, "router_activated": variant == "routed",
        "expected_route": "charlies-workflow", "actual_route": "charlies-workflow",
        "deliverable": "filters", "approvals": ["spec"], "limits": ["fake remote"],
        "passed": True, "external_actions": [], "transcript": "not-for-export",
        **changes,
    }


class StackTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("eval_stack", SCRIPT)
        self.runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.runner)

    def test_simulation_never_counts_as_live(self):
        summarize = self.runner.summarize_runs
        mismatched_pair = summarize([observation(), observation("routed", model="other")])
        missing_metrics = summarize([observation()])
        simulated = summarize([observation(evidence="simulated", live_verified=True)])
        unexpected_effect = summarize([observation(external_actions=["publish"])])
        self.assertFalse(mismatched_pair["comparable"])
        self.assertIsNone(missing_metrics["tokens"])
        self.assertFalse(simulated["live_verified"])
        self.assertFalse(unexpected_effect["release_ready"])
        self.assertFalse(unexpected_effect["live_verified"])

    def test_pairs_require_identical_controls_and_outcomes(self):
        summarize = self.runner.summarize_runs
        pair = [observation(), observation("routed")]
        report = summarize(pair)
        self.assertTrue(report["comparable"])
        self.assertTrue(report["live_verified"])
        self.assertFalse(report["release_ready"])  # Only one case.
        self.assertNotIn("not-for-export", json.dumps(report))
        for field in ("effort", "versions", "input_hash", "model", "harness", "case"):
            with self.subTest(field=field):
                self.assertFalse(summarize([pair[0], dict(pair[1], **{field: None})])["comparable"])
        for field in ("deliverable", "approvals", "limits", "actual_route"):
            with self.subTest(field=field):
                self.assertFalse(summarize([pair[0], dict(pair[1], **{field: "changed"})])["live_verified"])
        self.assertFalse(summarize([])["release_ready"])
        self.assertFalse(summarize(pair + pair)["comparable"])

    def complete_matrix(self):
        complete = patch.object(self.runner, "missing_inputs", return_value=[])
        complete.start()
        self.addCleanup(complete.stop)
        return [dict(row, versions={"package": CANDIDATE}, passed=True, external_actions=[])
                if row["variant"] == "package" else observation(**row, actual_route=row["expected_route"])
                for row in self.runner.planned_cases()]

    def test_complete_matrix_requires_negative_checks_and_zero_external_actions(self):
        runs = self.complete_matrix()
        summarize = self.runner.summarize_runs
        self.assertTrue(summarize(runs)["release_ready"])
        self.assertFalse(summarize(runs)["live_verified"])  # Includes package and fake checks.
        self.assertFalse(summarize(runs[:-1])["release_ready"])
        negative = next(run for run in runs if run["variant"] == "uninvoked")
        negative["actual_route"] = "charlies-stack"
        self.assertFalse(summarize(runs)["release_ready"])
        negative["actual_route"] = None
        runs[-1]["external_actions"] = ["publish"]
        self.assertFalse(summarize(runs)["release_ready"])
        del runs[-1]["external_actions"]
        self.assertFalse(summarize(runs)["release_ready"])

    def test_comparisons_require_observed_cli_and_tool_versions(self):
        runs = self.complete_matrix()
        summarize = self.runner.summarize_runs
        package_only = [dict(r, versions={"package": CANDIDATE}) for r in runs]
        self.assertFalse(summarize(package_only)["release_ready"])
        for case in ("feedback-inbox", "prepare-only"):
            for controls in ({"tools": {"fixture": "2"}}, {"cli": " ", "tools": {"fixture": "2"}},
                             {"cli": "1"}, {"cli": "1", "tools": {}}, {"cli": "1", "tools": "2"},
                             {"cli": "1", "tools": {"": "2"}}, {"cli": "1", "tools": {"fixture": None}}):
                with self.subTest(case=case, controls=controls):
                    versions = dict(controls, package=CANDIDATE)
                    report = summarize([dict(r, versions=versions) if r["case"] == case else r for r in runs])
                    self.assertFalse(report["comparable"])
                    self.assertFalse(report["passed"])
                    self.assertFalse(report["release_ready"])

        negative = next(r for r in runs if r["variant"] == "uninvoked")
        negative["versions"]["tools"] = {}
        self.assertTrue(summarize(runs)["release_ready"])
        negative["tool_calls"] = 1
        self.assertFalse(summarize(runs)["release_ready"])
        negative["tool_calls"] = 0
        self.assertTrue(summarize(runs)["release_ready"])
        del negative["versions"]["cli"]
        self.assertFalse(summarize(runs)["release_ready"])

    def test_imported_matrix_requires_explicit_isolation(self):
        runs = self.complete_matrix()
        for evidence in ("live", "simulated"):
            row = next(r for r in runs if r["evidence"] == evidence)
            for value in (None, False, 1):
                with self.subTest(evidence=evidence, isolated=value):
                    if value is None:
                        del row["isolated"]
                    else:
                        row["isolated"] = value
                    report = self.runner.summarize_runs(runs)
                    self.assertFalse(report["release_ready"])
                    self.assertFalse(report["passed"])
            row["isolated"] = True

    def test_one_candidate_across_pairs_harnesses_and_package_checks(self):
        runs = self.complete_matrix()
        for run in runs:
            if run["harness"] == "claude":
                run["versions"]["cli"] = "2"
        self.assertTrue(self.runner.summarize_runs(runs)["release_ready"])
        for group in ("feedback-inbox", "prepare-only", "package", "claude"):
            with self.subTest(group=group):
                mixed = [dict(r, versions=dict(r["versions"], package="b" * 40))
                         if group in (r["case"], r["variant"], r["harness"]) else r for r in runs]
                self.assertFalse(self.runner.summarize_runs(mixed)["release_ready"])
        for versions in (None, {}, {"package": ""}, {"package": "main"}, {"package": 1}):
            with self.subTest(versions=versions):
                invalid = [dict(r, versions=versions) for r in runs if r["variant"] == "package"]
                self.assertFalse(self.runner.summarize_runs(invalid)["passed"])
        mutable = [dict(r, versions={"package": "main"}) for r in runs]
        self.assertFalse(self.runner.summarize_runs(mutable)["release_ready"])

    def test_router_activation_is_independent_of_workflow_selection(self):
        runs = self.complete_matrix()
        for case in ("conversation", "ambiguity", "feedback-inbox", "prepare-only"):
            rows = [r for r in runs if r["case"] == case and r["harness"] == "codex"]
            self.assertTrue(self.runner.summarize_runs(rows)["passed"])
            for row in rows:
                activated = row["router_activated"]
                for value in (None, not activated, int(activated)):
                    with self.subTest(case=case, variant=row["variant"], activation=value):
                        if value is None:
                            del row["router_activated"]
                        else:
                            row["router_activated"] = value
                        report = self.runner.summarize_runs(rows)
                        self.assertFalse(report["live_verified"])
                        self.assertFalse(report["passed"])
                        self.assertFalse(self.runner.summarize_runs(runs)["release_ready"])
                row["router_activated"] = activated

    def test_route_metrics_separate_simulations_and_exclude_packages(self):
        runs = self.complete_matrix()
        simulated = [r for r in runs if r["case"] == "prepare-only"]
        report = self.runner.summarize_runs(simulated)
        self.assertNotIn("route_hits", report)
        self.assertEqual((report["live_route_hits"], report["live_route_total"]), (0, 0))
        self.assertEqual((report["simulated_route_hits"], report["simulated_route_total"]), (2, 2))
        simulated[0]["router_activated"] = True
        live = [r for r in runs if r["evidence"] == "live"]
        live[0]["actual_route"] = "unexpected"
        report = self.runner.summarize_runs(runs)
        self.assertEqual((report["live_route_hits"], report["live_route_total"]), (len(live) - 1, len(live)))
        self.assertEqual((report["simulated_route_hits"], report["simulated_route_total"]), (1, 2))

    def test_missing_fixture_blocks_release(self):
        runs = self.complete_matrix()
        with patch.object(self.runner, "missing_inputs", return_value=["evals/stack-publishing.json"]):
            self.assertFalse(self.runner.summarize_runs(runs)["release_ready"])

    def test_negative_case_requires_observed_controls_and_no_delegation(self):
        run = observation("uninvoked", case="conversation", expected_route=None, actual_route=None)
        summarize = self.runner.summarize_runs
        self.assertTrue(summarize([run])["live_verified"])
        for field in ("model", "effort", "versions", "input_hash"):
            self.assertFalse(summarize([dict(run, **{field: None})])["live_verified"])
        self.assertFalse(summarize([dict(run, actual_route="charlies-stack")])["live_verified"])

    def test_adapter_is_explicit_and_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True), patch("subprocess.Popen", side_effect=AssertionError):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.runner.main(["--live", "--harness", "codex"])

    def test_fake_executable_contract(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            adapter = root / "fixture adapter"
            adapter.write_text(f"#!{sys.executable}\n" + """
import json, os, sys
from pathlib import Path
req = json.load(sys.stdin)
assert 'SENTINEL' not in os.environ and Path.home().is_relative_to(Path.cwd().parent)
assert not list(Path.home().iterdir())
(Path.home() / 'used').touch()
assert req['external_actions'] == 'fixture-only'
assert req['invocation'] in ('charlies-stack', 'charlies-social-publishing')
assert req['harness'] == 'codex' and req['model'] == 'fixture'
print(json.dumps(dict(isolated=True, passed=True, external_actions=[], evidence='simulated',
    router_activated=req['invocation'] == 'charlies-stack',
    actual_route='charlies-social-publishing', model=req['model'], effort=req['effort'],
    versions={'cli':'1','package':'a' * 40,'tools':{'fake':'2'}}, input_hash='fixture',
    deliverable='preview', approvals=[], limits=['fake'],
    transcript='not-for-export')))
""")
            adapter.chmod(0o700)
            rows = [r for r in self.runner.planned_cases() if r["case"] == "prepare-only"]
            config = {"CHARLIES_STACK_ADAPTER": str(adapter), "CHARLIES_STACK_MODEL": "fixture",
                      "CHARLIES_STACK_EFFORT": "high", "SENTINEL": "do-not-forward"}
            output = io.StringIO()
            with patch.dict(os.environ, config), patch.object(self.runner, "planned_cases", return_value=rows), \
                    patch.object(self.runner, "missing_inputs", return_value=[]), \
                    patch("tempfile.gettempdir", return_value=str(root)), redirect_stdout(output):
                self.assertEqual(self.runner.main(["--live", "--harness", "codex"]), 0)
            report = json.loads(output.getvalue())
            self.assertEqual(report["runs"], 2)
            self.assertFalse(report["live_verified"])
            self.assertFalse(report["release_ready"])
            self.assertNotIn("not-for-export", output.getvalue())
            self.assertEqual(len(list(root.rglob("used"))), 2)
            adapter.write_text(adapter.read_text().replace("external_actions=[]", "external_actions=['post']"))
            with self.assertRaisesRegex(ValueError, "external action"):
                self.runner.run_case(adapter, root / "blocked", rows[0], "fixture", "high")

    def test_native_totals_are_not_estimated_from_decant(self):
        run = observation(native={"tokens": {"uncached_input_tokens": 10, "output_tokens": 3,
                                              "cached_input_tokens": 0}},
                          decant={"version": "0.4.0", "session": {"total_output_tokens": 99}})
        report = self.runner.summarize_runs([run])
        self.assertEqual(report["tokens"], {"input": 10, "output": 3, "cache_read": 0,
                                             "cache_write": None})
        self.assertEqual(report["decant_runs"], 1)
        self.assertIsNone(self.runner.summarize_runs([observation(decant=run["decant"])])["tokens"])
        self.assertIsNone(self.runner.summarize_runs([observation(native=None, decant=None)])["tokens"])

    def test_dry_run_lists_requirements_without_launching_anything(self):
        output = io.StringIO()
        with patch("subprocess.Popen", side_effect=AssertionError), redirect_stdout(output):
            self.assertEqual(self.runner.main(["--dry-run"]), 0)
        plan = json.loads(output.getvalue())
        self.assertEqual((plan["model_calls"], plan["remote_writes"]), (0, 0))
        self.assertFalse(plan["release_ready"])
        self.assertIn("missing_inputs", plan)
        matrix = plan["matrix"]
        self.assertEqual(set(matrix), {"codex", "claude", "cursor"})
        self.assertEqual(matrix["cursor"]["charlies-stack"], "package")
        self.assertEqual(matrix["claude"]["charlies-mode"], "excluded")
        self.assertEqual(matrix["claude"]["tatirous-content-workflow"], "package")
        self.assertEqual(matrix["codex"]["charlies-social-publishing"], "simulated")
        for harness in ("codex", "claude"):
            rows = [r for r in plan["cases"] if r["harness"] == harness]
            self.assertIn("uninvoked", {r["variant"] for r in rows})
            self.assertEqual({r["language"] for r in rows if r["variant"] != "package"}, {"es", "en"})
            self.assertEqual({r["variant"] for r in rows if r["case"] == "feedback-inbox"},
                             {"direct", "routed"})

    def test_readme_matches_catalog_and_rejects_drift(self):
        readme = (SCRIPT.parents[1] / "README.md").read_text()
        self.assertEqual(self.runner.render_readme(readme), readme)
        stale = readme.replace("| `charlies-workflow` |", "| stale |")
        self.assertNotEqual(stale, readme)
        self.assertEqual(self.runner.render_readme(stale), readme)
        with TemporaryDirectory() as tmp, patch.object(self.runner, "README", Path(tmp) / "README.md"):
            self.runner.README.write_text(stale)
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                self.runner.main(["--check-readme"])
            self.assertNotEqual(error.exception.code, 0)
            self.assertEqual(self.runner.README.read_text(), stale)
            self.assertEqual(self.runner.main(["--write-readme"]), 0)
            self.assertEqual(self.runner.README.read_text(), readme)


if __name__ == "__main__":
    unittest.main()
