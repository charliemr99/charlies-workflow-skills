#!/usr/bin/env python3
"""Offline publishing gates, with synthetic masters and an in-memory adapter."""

import copy
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
NAME = "charlies-social-publishing"
ENTRY = ROOT / "workflows" / NAME
SCRIPT = "scripts/publishing.py"


class SimulatedAdapter:
    def __init__(self):
        self.calls = []
        self.publish_calls = []
        self.remote = {}

    def apply(self, effect):
        if not effect:
            return None
        self.calls.append(effect["action"])
        key = effect["review"]
        if effect["action"] == "simulate-publish":
            self.publish_calls.append(effect)
            self.remote[key] = {"review": key, "batch": effect["batch"], "post_ids": ["demo-1"]}
            raise TimeoutError("lost response")
        if effect["action"] != "simulate-lookup":
            raise AssertionError("unexpected adapter action")
        return self.remote.get(key)


class PublishingTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.file = self.home / "demo.mp4"
        self.file.write_bytes(b"synthetic fixture only")
        self.digest = hashlib.sha256(self.file.read_bytes()).hexdigest()
        self.route = {"platform": "demo", "account": "sample", "language": "en"}
        self.row = dict(self.route, sha256=self.digest, copy="Example text",
                        schedule="2099-01-02T12:00:00+00:00", timezone="UTC")
        self.request = {
            "harness": "codex", "file": str(self.file),
            "master": {"language": "en", "sha256": self.digest, "readiness": "final",
                       "pending": [], "qa": ["fixture-qa"], "claims": []},
            "qa": {"sha256": self.digest, "language": "en", "passed": True,
                   "evidence": ["fixture-qa"]},
            "claim_ledger": {},
            "batch": [self.row], "accounts": [self.route], "destinations": [self.route],
        }

    def reducer(self):
        script = ENTRY / SCRIPT
        self.assertTrue(script.is_file(), "missing reviewed-master confirmation gate")
        return runpy.run_path(str(script))["step"]

    def test_reconfirm_on_change_and_reconcile_after_timeout(self):
        step = self.reducer()
        contract = json.loads((ROOT / "evals/stack-publishing.json").read_text())
        self.assertEqual(contract["workflow"], NAME)
        self.assertEqual(contract["harness"], self.request["harness"])
        self.assertIs(contract["simulation"], True)
        self.assertCountEqual(contract["batch_fields"], self.row)
        example = json.loads((ENTRY / "assets/accounts.example.json").read_text())
        self.request["accounts"] = example["accounts"]
        self.assertIn(self.route, self.request["accounts"])
        preparation_only = SimulatedAdapter()
        preparation = step(self.request)
        preparation_only.apply(preparation["effect"])
        prepared = preparation["state"]
        self.assertEqual(prepared["status"], "prepared")
        self.assertEqual(prepared["batch"], [self.row])
        self.assertEqual(preparation_only.calls, [])
        approval = prepared["review"]
        for field, value in dict(account="alternate", platform="other", language="es",
                                 sha256=hashlib.sha256(b"replacement").hexdigest(),
                                 copy="Edited", schedule="2099-01-02T13:00:00+00:00",
                                 timezone="Etc/UTC").items():
            with self.subTest(field=field):
                request = copy.deepcopy(self.request)
                request["batch"][0][field] = value
                if field in self.route:
                    request["accounts"][0][field] = value
                    request["destinations"][0][field] = value
                if field == "language":
                    request["master"]["language"] = value
                    request["qa"]["language"] = value
                if field == "sha256":
                    self.file.write_bytes(b"replacement")
                    request["master"]["sha256"] = request["qa"]["sha256"] = value
                result = step(request, prepared, confirm=approval)
                self.file.write_bytes(b"synthetic fixture only")
                changed = result["state"]
                self.assertEqual(changed["status"], "awaiting-confirmation")
                self.assertNotEqual(changed["review"], approval)
                self.assertIsNone(result["effect"])
                if field == "copy":
                    edited = result
                    self.assertIsNone(step(request, changed, confirm=approval)["effect"])
                    renewed = step(request, changed, confirm=changed["review"])
                    self.assertEqual(renewed["effect"]["batch"], request["batch"])

        retried = SimulatedAdapter()
        attempt = step(self.request, prepared, confirm=approval)
        unknown = json.loads(json.dumps(attempt["state"]))
        self.assertEqual(unknown["status"], "unknown")
        with self.assertRaises(TimeoutError):
            retried.apply(attempt["effect"])
        retry = step(self.request, unknown, confirm=approval)
        observed = retried.apply(retry["effect"])
        resolved = step(self.request, retry["state"], observation=observed)
        reconciled = resolved["state"]
        self.assertEqual(reconciled["status"], "verified")
        self.assertEqual(len(retried.publish_calls), 1)
        self.assertEqual(retried.calls, ["simulate-publish", "simulate-lookup"])
        self.assertIsNone(step(self.request, reconciled, confirm=approval)["effect"])
        cases = {
            "prepare": preparation, "changed-copy": edited,
            "missing-destination": step(dict(self.request, destinations=[])),
            "confirm": attempt, "lost-response": retry, "matched-lookup": resolved,
        }
        self.assertEqual(contract["cases"], [
            {"event": event, "status": value["state"]["status"],
             "effect": (value["effect"] or {}).get("action")}
            for event, value in cases.items()
        ])

    def test_final_claims_must_still_be_supported_at_delivery(self):
        step = self.reducer()
        self.request["master"]["claims"] = ["sample"]
        claim = {"status": "verified", "sources": ["fixture"], "wording": self.row["copy"],
                 "valid_until": "2099-01-03T00:00:00+00:00"}
        self.request["claim_ledger"]["sample"] = claim
        prepared = step(self.request)["state"]
        self.assertEqual(prepared["status"], "prepared")
        for change in ({"status": "pending"}, {"sources": []},
                       {"valid_until": "2099-01-02T11:59:59+00:00"}):
            self.request["claim_ledger"]["sample"] = {**claim, **change}
            result = step(self.request, prepared, confirm=prepared["review"])
            self.assertEqual(result["state"]["status"], "blocked")
            self.assertIsNone(result["effect"])

    def test_handoff_is_not_authority_and_expiry_rotates_review(self):
        step = self.reducer()
        handoff = self.request["handoff"] = {
            "owner": NAME, "deliverable": "publish", "artifacts": {"master": self.digest},
            "version": "1.1.0", "goal": "Demo", "scope": "Simulation", "exclude": [],
            "decisions": {}, "pending": [], "external": "none", "approvals": {"publish": True},
        }
        with patch("time.time", return_value=1800000000):
            prepared = step(self.request)["state"]
            self.assertEqual(prepared["status"], "prepared")
            handoff["approvals"]["publish"] = prepared["review"]
            for invalid in (None, True, "yes"):
                self.assertIsNone(step(self.request, prepared, confirm=invalid)["effect"])
        with patch("time.time", return_value=1800001000):
            expired = step(self.request, prepared, confirm=prepared["review"])
            self.assertIsNone(expired["effect"])
            self.assertNotEqual(expired["state"]["review"], prepared["review"])
        for change in ({"owner": "other"}, {"external": "uncertain"}, {"pending": None},
                       {"artifacts": {"master": "0" * 64}}, {"exclude": [NAME]}):
            request = dict(self.request, handoff={**handoff, **change})
            self.assertEqual(step(request)["state"]["status"], "blocked")
        del handoff["pending"]
        self.assertEqual(step(self.request)["state"]["status"], "blocked")

    def test_block_unverified_inputs_and_invalidate_stale_qa(self):
        step = self.reducer()
        prepared = step(self.request)["state"]
        for invalid in (
            {"destinations": []}, {"accounts": [self.route, self.route]},
            {"harness": "cursor"}, {"handoff": None}, {"batch": []},
            {"batch": [self.row, self.row]}, {"batch": [dict(self.row, timezone="Invalid")]},
            {"batch": [dict(self.row, schedule="2099-01-02T12:00:00-02:00")]},
            {"master": dict(self.request["master"], claims=["unverified"])},
            {"qa": dict(self.request["qa"], passed=False)},
            {"qa": dict(self.request["qa"], language="es")},
            {"qa": dict(self.request["qa"], sha256="0" * 64)},
            {"master": dict(self.request["master"], pending=["review"])},
            {"master": dict(self.request["master"], readiness="draft")},
            {"master": dict(self.request["master"], qa={"passed": True})},
        ):
            with self.subTest(invalid=invalid):
                result = step({**self.request, **invalid}, prepared, confirm=prepared["review"])
                self.assertEqual(result["state"]["status"], "blocked")
                self.assertIsNone(result["effect"])
        self.file.write_bytes(b"replaced after QA")
        stale = step(self.request, prepared, confirm=prepared["review"])
        self.assertIsNone(stale["effect"])
        self.assertEqual(stale["state"]["status"], "blocked")
        self.assertIn("QA", stale["state"]["reason"])
        self.assertNotIn("review", stale["state"])

    def test_unknown_never_sends_or_accepts_partial_proof(self):
        step = self.reducer()
        second = dict(self.route, account="alternate")
        self.request.update(accounts=[self.route, second], destinations=[self.route, second],
                            batch=[self.row, {**self.row, **second}])
        prepared = step(self.request)["state"]
        key = prepared["review"]
        unknown = step(self.request, prepared, confirm=key)["state"]
        self.file.unlink()
        for observation in (None, True, {"review": key, "batch": [self.row], "post_ids": ["id"]},
                            {"review": key, "batch": prepared["batch"], "post_ids": ["id"]},
                            {"review": "old", "batch": prepared["batch"], "post_ids": ["a", "b"]}):
            result = step(self.request, unknown, confirm=key, observation=observation)
            self.assertEqual(result["state"]["status"], "unknown")
            self.assertEqual(result["effect"]["action"], "simulate-lookup")

    def test_corrupt_attempt_cannot_reopen_confirmation(self):
        step = self.reducer()
        adapter = SimulatedAdapter()
        prepared = step(self.request)["state"]
        review = prepared["review"]
        attempt = step(self.request, prepared, confirm=review)
        with self.assertRaises(TimeoutError):
            adapter.apply(attempt["effect"])
        unknown = json.loads(json.dumps(attempt["state"]))
        self.assertEqual(unknown["review"], review)
        verified = step(self.request, unknown, observation=adapter.remote[review])["state"]
        for change in (dict(unknown, status="prepared"),
                       dict(unknown, status="awaiting-confirmation"),
                       dict(unknown, status="blocked"),
                       dict(verified, post_ids=["replacement"]),
                       dict(unknown, batch=[])):
            with self.subTest(status=change["status"]):
                blocked = step(self.request, change, confirm=review)
                self.assertIsNone(blocked["effect"])
                self.assertEqual(blocked["state"]["status"], "blocked")
                self.assertIn("reconcile", blocked["state"]["reason"])
                self.assertEqual(step(self.request, blocked["state"], confirm=review), blocked)

    def test_journal_is_isolated_and_incomplete_results_are_not_proof(self):
        step = self.reducer()
        prepared = step(self.request)["state"]
        attempt = step(self.request, prepared, confirm=prepared["review"])
        attempt["effect"]["batch"][0]["copy"] = "mutated"
        self.assertEqual(attempt["state"]["batch"], [self.row])
        for state in ({}, {"status": "verified"}, dict(prepared, status="verified"),
                      dict(attempt["state"], batch=[])):
            result = step(self.request, state)
            self.assertEqual(result["state"]["status"], "blocked")
            self.assertIsNone(result["effect"])

    def test_installed_content_handoff_is_not_publication_consent(self):
        target = (self.home / "target").resolve()
        project = self.home / "project"
        project.mkdir()
        env = dict(os.environ, HOME=str(self.home))
        names = ["charlies-stack", "charlies-content-workflow", NAME]
        subprocess.run([sys.executable, str(ROOT / "scripts/skill-package.py"), "install",
                        "--target-dir", str(target), "--harness", "codex",
                        *(arg for name in names for arg in ("--workflow", name))],
                       env=env, cwd=project, check=True, capture_output=True)
        run = {"id": "demo", "project": str(project), "goal": "Video and distribution",
               "scope": "simulate", "artifacts": {}}
        caps = {"harness": "codex", "available": [],
                "resolved": {name: str(target / name) for name in names}}

        def route(intent):
            request = {"intent": dict(intent, invocation="charlies-stack"),
                       "capabilities": caps, "run": run}
            response = subprocess.run(
                [sys.executable, "-IB", str(target / "charlies-stack/scripts/routes.py")],
                env=env, cwd=project, input=json.dumps(request), capture_output=True,
                text=True, check=True)
            return json.loads(response.stdout)

        self.assertEqual(route({"deliverable": "video", "next": "publish"})["workflow"], names[1])
        run["artifacts"]["master"] = self.digest
        result = route({"deliverable": "publish", "advance": True})
        self.assertEqual(result["workflow"], NAME)
        self.request["handoff"] = json.loads(Path(result["handoff"]).read_text())
        step = runpy.run_path(str(target / NAME / SCRIPT))["step"]
        prepared = step(self.request)
        self.assertEqual(prepared["state"]["status"], "prepared")
        self.assertIsNone(prepared["effect"])
        review = prepared["state"]["review"]
        run["pending"] = ["Destination approval withdrawn"]
        resumed = route({"deliverable": "publish"})
        self.request["handoff"] = json.loads(Path(resumed["handoff"]).read_text())
        self.assertEqual(self.request["handoff"]["pending"], run["pending"])
        withdrawn = step(self.request, prepared["state"], confirm=review)
        self.assertIsNone(withdrawn["effect"])
        self.assertEqual(withdrawn["state"]["status"], "blocked")
        self.assertEqual(step(self.request)["state"]["status"], "blocked")

        run["pending"] = []
        resumed = route({"deliverable": "publish"})
        self.request["handoff"] = json.loads(Path(resumed["handoff"]).read_text())
        renewed = step(self.request, withdrawn["state"], confirm=review)
        self.assertIsNone(renewed["effect"])
        self.assertEqual(renewed["state"]["status"], "awaiting-confirmation")
        self.assertNotEqual(renewed["state"]["review"], review)
        self.file.write_bytes(b"replacement")
        retry = step(self.request, renewed["state"], confirm=renewed["state"]["review"])
        self.assertEqual(retry["state"]["status"], "blocked")
        self.assertIsNone(retry["effect"])
        self.file.write_bytes(b"synthetic fixture only")
        ready = step(self.request, retry["state"])["state"]
        confirmed = step(self.request, ready, confirm=ready["review"])
        self.assertEqual(confirmed["effect"]["action"], "simulate-publish")

    def test_direct_install_and_isolated_cli(self):
        target = self.home / "target"
        env = dict(os.environ, HOME=str(self.home))
        subprocess.run([sys.executable, str(ROOT / "scripts/skill-package.py"), "install",
                        "--skill", NAME, "--target-dir", str(target), "--harness", "codex"],
                       env=env, cwd=self.home, check=True, capture_output=True)
        self.assertEqual(list(target.glob("*/SKILL.md")), [target / NAME / "SKILL.md"])
        def cli(payload, *args):
            result = subprocess.run([sys.executable, "-IB", str(target / NAME / SCRIPT), *args],
                                    env=env, cwd=self.home, input=json.dumps(payload),
                                    text=True, capture_output=True, check=True)
            return json.loads(result.stdout)
        prepared = cli({"request": self.request})["state"]
        self.assertEqual(prepared["batch"], [self.row])
        payload = {"request": self.request, "state": prepared}
        self.assertIsNone(cli(dict(payload, confirm=prepared["review"]))["effect"])
        approved = cli(payload, "--confirm-simulation", prepared["review"])
        self.assertEqual(approved["state"]["status"], "unknown")
        self.assertEqual(approved["effect"]["action"], "simulate-publish")


if __name__ == "__main__":
    unittest.main()
