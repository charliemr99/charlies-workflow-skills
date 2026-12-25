"""Offline protocol tests; every test owns a disposable Git repository."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "skills/charlies-workflow/scripts/run_state.py"


class RunStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        env = patch.dict(os.environ, HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1",
                         GIT_CONFIG_GLOBAL=os.devnull)
        env.start()
        self.addCleanup(env.stop)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture Author")
        self.git("config", "user.email", "fixture@example.invalid")
        (self.repo / ".gitignore").write_text(".state/\n")
        (self.repo / "source").write_text("initial\n")
        self.commit()
        self.state = self.root / "run.json"
        self.spec = self.root / "spec.md"
        self.plan = self.root / "plan.md"
        self.evidence = self.root / "receipt.md"
        for path in (self.spec, self.plan, self.evidence):
            path.write_text("approved fixture\n")
        self.initial = {
            "repo": str(self.repo), "goal": "Implement fixture", "author": "author",
            "model": "selected-model", "effort": "high", "spec": str(self.spec),
            "plan": str(self.plan), "approval_evidence": str(self.evidence),
            "required_checks": ["unit", "acceptance"],
            "grants": [{"action": "publish", "target": "fixture/allowed-target"}],
            "blocked_targets": ["fixture/held-target"],
            "terminal_destination": "review candidate",
            "standing_restrictions": ["Hold fixture/held-target", "No live external actions"],
        }
        self.counter = 0

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], text=True).strip()

    def commit(self):
        self.git("add", ".")
        self.git("-c", "core.hooksPath=" + os.devnull, "commit", "--no-gpg-sign", "-qm", "fixture")

    def head(self):
        return self.git("rev-parse", "HEAD")

    def command(self, command, data=None, success=True, state=None):
        args = self.args(command, data, state)
        result = subprocess.run(args, capture_output=True, text=True)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        error = json.loads(result.stderr)
        self.assertFalse(error["ok"])
        return error

    def args(self, command, data=None, state=None):
        args = [sys.executable, str(SCRIPT), "--state", str(state or self.state), command]
        if data is not None:
            self.counter += 1
            payload = self.root / ("input-%d.json" % self.counter)
            payload.write_text(json.dumps(data))
            args += ["--input", str(payload)]
        return args

    def initialize(self):
        self.command("init", self.initial)
        return self.command("candidate")

    def begin_payload(self, **changes):
        payload = {"request_id": "req-1", "role": "worker", "actor": "worker",
                   "model": "selected-model", "effort": "high", "head": self.head(),
                   "generation": json.loads(self.state.read_text())["generation"]}
        payload.update(changes)
        return payload

    def completion(self, attempt, **changes):
        payload = {"attempt_id": attempt["attempt_id"], "generation": attempt["generation"],
                   "head": attempt["head"], "result": "success", "evidence": str(self.evidence)}
        payload.update(changes)
        return payload

    def check(self, name="unit", verdict="pass"):
        return self.command("check", self.check_payload(name, verdict))

    def check_payload(self, name="unit", verdict="pass"):
        state = json.loads(self.state.read_text())
        return {"name": name, "head": self.head(), "verdict": verdict, "evidence": str(self.evidence),
                "generation": state["generation"], "proof_revision": state["proof_revision"]}

    def review_payload(self, actor="reviewer", verdict="ship"):
        state = json.loads(self.state.read_text())
        return {"actor": actor, "head": self.head(), "verdict": verdict, "evidence": str(self.evidence),
                "generation": state["generation"], "proof_revision": state["proof_revision"]}

    def review(self, actor="reviewer", success=True):
        return self.command("review", self.review_payload(actor), success=success)

    def resume_payload(self, pause=None):
        self.counter += 1
        path = self.root / ("resume-%d.md" % self.counter)
        path.write_text("Explicitly resume the observed pause only\n")
        pause = pause or json.loads(self.state.read_text())["pause"]
        return {"evidence": str(path), "pause_id": pause["pause_id"]}

    def ready(self):
        self.initialize()
        self.check()
        self.check("acceptance")
        self.review()

    def gate(self, target="fixture/allowed-target", success=True):
        return self.command("gate", {"action": "publish", "target": target}, success=success)

    def test_normal_worker_verifier_and_gate(self):
        self.initialize()
        worker = self.command("begin", self.begin_payload())
        self.command("complete", self.completion(worker))
        verifier = self.command("begin", self.begin_payload(request_id="verify", role="verifier", actor="verifier"))
        self.command("complete", self.completion(verifier))
        self.gate(success=False)
        self.check()
        self.check("acceptance")
        self.review()
        self.assertTrue(self.gate()["allowed"])
        state = self.command("status")
        self.assertEqual(state["attempts"]["req-1"]["request"]["role"], "worker")
        self.assertEqual(state["attempts"]["verify"]["request"]["role"], "verifier")

    def test_old_review_rejected_after_pause_resume(self):
        self.ready()
        old_check = self.check_payload()
        old_review = self.review_payload()
        self.command("pause", {"reason": "A new hold invalidates review"})
        self.command("resume", self.resume_payload())
        self.command("check", old_check, success=False)
        self.command("review", old_review, success=False)
        self.gate(success=False)
        self.check()
        self.check("acceptance")
        self.command("review", old_review, success=False)
        self.review()
        self.gate()

    def test_old_receipts_rejected_after_same_head_worker(self):
        self.ready()
        old_checks = [self.check_payload(name) for name in self.initial["required_checks"]]
        old_review = self.review_payload()
        attempt = self.command("begin", self.begin_payload())
        self.command("complete", self.completion(attempt))
        for receipt in old_checks:
            self.command("check", receipt, success=False)
        self.command("review", old_review, success=False)
        self.gate(success=False)
        self.check()
        self.check("acceptance")
        self.command("review", old_review, success=False)
        self.review()
        self.gate()

    def test_old_receipts_rejected_after_head_round_trip(self):
        self.ready()
        old_head = self.head()
        old_check = self.check_payload()
        old_review = self.review_payload()
        (self.repo / "source").write_text("candidate B\n")
        self.commit()
        self.command("candidate")
        self.git("checkout", "--quiet", "--detach", old_head)
        self.command("candidate")
        self.command("check", old_check, success=False)
        self.check()
        self.check("acceptance")
        self.command("review", old_review, success=False)
        self.review()
        self.gate()

    def test_delayed_resume_cannot_clear_newer_pause(self):
        self.ready()
        pause = self.command("pause", {"reason": "P1"})
        delayed = self.resume_payload(pause)
        self.command("pause", {"reason": "P2"})
        self.command("resume", delayed, success=False)
        self.assertEqual(self.command("status")["pause"]["reason"], "P2")
        self.command("resume", self.resume_payload())

    def test_review_is_bound_to_changed_check_set(self):
        self.ready()
        old_review = self.review_payload()
        self.check(verdict="fail")
        self.check(verdict="pass")
        self.command("review", old_review, success=False)
        self.review()
        self.gate()

    def test_delayed_pass_cannot_overwrite_newer_failed_check(self):
        self.initialize()
        old_pass = self.check_payload()
        self.command("check", old_pass)
        self.check(verdict="fail")
        self.command("check", old_pass, success=False)
        self.assertEqual(self.command("status")["checks"]["unit"]["verdict"], "fail")

    def test_delayed_ship_cannot_overwrite_newer_iterate(self):
        self.ready()
        old_ship = self.command("status")["review"]
        self.command("review", self.review_payload(verdict="iterate"))
        self.command("review", old_ship, success=False)
        self.assertEqual(self.command("status")["review"]["verdict"], "iterate")
        self.gate(success=False)

    def test_pause_identity_before_initial_candidate(self):
        self.command("init", self.initial)
        first = self.command("pause", {"reason": "Same reason, distinct instruction"})
        delayed = self.resume_payload(first)
        second = self.command("pause", {"reason": "Same reason, distinct instruction"})
        self.assertNotEqual(first["pause_id"], second["pause_id"])
        self.assertEqual(second["generation"], 0)
        self.command("resume", delayed, success=False)
        self.command("candidate", success=False)
        self.command("resume", self.resume_payload(second))
        self.assertFalse(self.command("status")["candidate_ready"])
        self.assertEqual(self.command("candidate")["generation"], 1)

    def test_dispatch_generation_replay_and_verifier_invalidation(self):
        self.initialize()
        old_verifier_request = self.begin_payload(request_id="verify", role="verifier", actor="verifier")
        verifier = self.command("begin", old_verifier_request)
        worker_request = self.begin_payload()
        worker = self.command("begin", worker_request)
        self.assertEqual(worker["generation"], worker_request["generation"] + 1)
        self.assertEqual(self.command("begin", worker_request), worker)
        self.assertEqual(self.command("candidate")["generation"], worker["generation"])
        self.command("complete", self.completion(verifier), success=False)
        self.command("begin", old_verifier_request, success=False)
        self.command("begin", dict(old_verifier_request, request_id="delayed-new-id"), success=False)
        self.command("complete", self.completion(worker))
        completed = self.command("begin", worker_request)
        self.assertEqual(completed["attempt_id"], worker["attempt_id"])
        self.assertEqual(self.command("status")["generation"], worker["generation"])
        newer = self.command("begin", self.begin_payload(request_id="verify-new", role="verifier", actor="verifier"))
        self.command("pause", {"reason": "Stop the fresh verifier"})
        self.command("resume", self.resume_payload())
        self.command("complete", self.completion(newer), success=False)
        self.assertEqual(self.command("status")["attempts"]["verify-new"]["status"], "invalidated")

    def test_checks_cas_and_exact_receipt_replay(self):
        self.initialize()
        first = self.check_payload()
        concurrent = self.check_payload("acceptance")
        receipt = self.command("check", first)
        self.command("check", concurrent, success=False)
        self.check("acceptance")
        review = self.review_payload()
        self.command("review", review)
        before = self.state.read_bytes()
        self.assertEqual(self.command("check", first), receipt)
        self.command("review", review)
        self.assertEqual(self.state.read_bytes(), before)
        self.gate()

    def test_freshness_fields_are_required(self):
        self.initialize()
        for command, payload, keys in (
            ("begin", self.begin_payload(), ("generation",)),
            ("check", self.check_payload(), ("generation", "proof_revision")),
            ("review", self.review_payload(), ("generation", "proof_revision")),
        ):
            for key in keys:
                malformed = dict(payload)
                del malformed[key]
                self.command(command, malformed, success=False)
        self.command("pause", {"reason": "Requires exact resume target"})
        payload = self.resume_payload()
        del payload["pause_id"]
        self.command("resume", payload, success=False)

    def test_init_requires_approval_artifacts_and_never_overwrites(self):
        for changes in ({"approval_evidence": ""}, {"spec": str(self.root / "absent")},
                        {"required_checks": []}, {"model": ""}, {"terminal_destination": ""}):
            self.command("init", dict(self.initial, **changes), success=False)
        self.initialize()
        before = self.state.read_bytes()
        self.command("init", self.initial, success=False)
        self.assertEqual(self.state.read_bytes(), before)

    def test_duplicate_requests_and_completions(self):
        self.initialize()
        request = self.begin_payload()
        attempt = self.command("begin", request)
        self.assertEqual(attempt, self.command("begin", request))
        self.command("begin", dict(request, actor="another"), success=False)
        self.command("begin", self.begin_payload(request_id="other"), success=False)
        receipt = self.completion(attempt)
        completed = self.command("complete", receipt)
        self.assertEqual(completed, self.command("complete", receipt))
        self.command("complete", dict(receipt, result="failure"), success=False)

    def test_wrong_model_effort_and_missing_evidence(self):
        self.initialize()
        for changes in ({"model": "other"}, {"effort": "low"}, {"head": "0" * 40}):
            self.command("begin", self.begin_payload(**changes), success=False)
        attempt = self.command("begin", self.begin_payload())
        self.command("complete", self.completion(attempt, evidence=""), success=False)
        self.command("check", dict(self.check_payload(), evidence=str(self.root / "missing")), success=False)

    def test_self_review_failed_and_pending_checks(self):
        self.initialize()
        attempt = self.command("begin", self.begin_payload())
        self.command("complete", self.completion(attempt))
        self.check("acceptance")
        for verdict in ("fail", "pending"):
            self.check(verdict=verdict)
            self.review(success=False)
        self.check()
        self.review(actor="worker", success=False)
        self.review(actor="author", success=False)
        self.review()
        self.gate()
        self.check(verdict="fail")
        self.gate(success=False)

    def test_dirty_stale_head_and_candidate_invalidation(self):
        self.ready()
        attempt = self.command("begin", self.begin_payload())
        (self.repo / "untracked").write_text("dirty")
        self.command("candidate", success=False)
        self.gate(success=False)
        (self.repo / "untracked").unlink()
        (self.repo / "source").write_text("changed\n")
        self.command("candidate", success=False)
        self.commit()
        self.command("complete", self.completion(attempt), success=False)
        self.gate(success=False)
        candidate = self.command("candidate")
        self.assertEqual(candidate["generation"], attempt["generation"] + 1)
        self.command("complete", self.completion(attempt), success=False)
        self.gate(success=False)
        state = self.command("status")
        self.assertEqual(state["checks"], {})
        self.assertIsNone(state["review"])
        self.assertEqual(state["attempts"]["req-1"]["status"], "invalidated")

    def test_historical_worker_cannot_review_committed_candidate(self):
        self.initialize()
        attempt = self.command("begin", self.begin_payload())
        historical_report = self.root / "worker-report-before-rebinding.md"
        historical_report.write_text("Worker produced a commit from attempt %s at HEAD %s\n" %
                                     (attempt["attempt_id"], attempt["head"]))
        report_bytes = historical_report.read_bytes()
        (self.repo / "source").write_text("worker committed this change\n")
        self.commit()
        old_completion = self.completion(attempt, evidence=str(historical_report))
        self.command("complete", old_completion, success=False)
        self.command("candidate")
        self.command("complete", old_completion, success=False)
        state = self.command("status")
        historical = state["attempts"]["req-1"]
        self.assertEqual(historical["status"], "invalidated")
        self.assertEqual(historical["request"]["actor"], "worker")
        self.assertEqual(historical["generation"], attempt["generation"])
        self.assertIsNone(historical["completion"])
        self.assertEqual(state["generation"], attempt["generation"] + 1)
        self.check()
        self.check("acceptance")
        self.review(actor="worker", success=False)
        self.review(actor="independent-reviewer")
        self.gate()

        # Record a real follow-up at B under the same worker identity. The old
        # report remains external evidence, never a successful stale completion.
        followup = self.command("begin", self.begin_payload(request_id="reconcile-at-new-head"))
        reconciliation = self.root / "candidate-reconciliation.md"
        reconciliation.write_text("Worker inspected HEAD %s. Prior report: %s; prior attempt: %s\n" %
                                  (self.head(), historical_report, attempt["attempt_id"]))
        self.command("complete", self.completion(followup, evidence=str(reconciliation)))
        self.assertEqual(historical_report.read_bytes(), report_bytes)
        self.assertIsNone(self.command("status")["attempts"]["req-1"]["completion"])
        self.check()
        self.check("acceptance")
        self.review(actor="worker", success=False)
        self.review(actor="independent-reviewer")
        self.gate()

    def test_stale_spec_or_plan_requires_reapproval(self):
        self.ready()
        for artifact in (self.spec, self.plan):
            before = artifact.read_bytes()
            artifact.write_text("changed approval\n")
            error = self.command("candidate", success=False)
            self.assertEqual(error["code"], "needs-reapproval")
            self.gate(success=False)
            artifact.write_bytes(before)

    def test_pause_restart_late_report_and_resume_grants(self):
        self.ready()
        attempt = self.command("begin", self.begin_payload())
        self.command("pause", {"reason": "Explicit user hold"})
        state = self.command("status")
        pause_id = state["pause"]["pause_id"]
        self.assertEqual(state["pause"]["reason"], "Explicit user hold")
        self.command("complete", self.completion(attempt), success=False)
        self.command("begin", self.begin_payload(request_id="new"), success=False)
        self.gate(success=False)
        self.command("resume", {"pause_id": pause_id, "evidence": ""}, success=False)
        self.command("resume", {"pause_id": pause_id, "evidence": str(self.evidence), "grants": []}, success=False)
        self.command("resume", {"pause_id": pause_id, "evidence": str(self.evidence)}, success=False)
        resume = self.root / "resume-approval.md"
        resume.write_text("User explicitly approved resuming this paused run\n")
        self.command("resume", {"pause_id": pause_id, "evidence": str(resume)})
        self.command("complete", self.completion(attempt), success=False)
        self.assertEqual(self.command("status")["grants"], self.initial["grants"])
        self.gate("fixture/held-target", success=False)
        self.gate("ungranted", success=False)
        second = self.command("pause", {"reason": "Second hold"})
        self.command("resume", {"pause_id": second["pause_id"], "evidence": str(resume)}, success=False)

    def test_gate_is_read_only_and_iterate_never_ships(self):
        self.ready()
        before = self.state.read_bytes()
        self.assertFalse(self.gate()["executed"])
        self.assertEqual(self.state.read_bytes(), before)
        self.command("review", self.review_payload(verdict="iterate"))
        self.gate(success=False)

    def test_candidate_required_and_receipt_attribution(self):
        self.command("init", self.initial)
        self.command("begin", self.begin_payload(), success=False)
        self.command("candidate")
        attempt = self.command("begin", self.begin_payload())
        self.command("complete", self.completion(attempt, generation=attempt["generation"] + 1), success=False)
        self.command("complete", self.completion(attempt, attempt_id="not-this-attempt"), success=False)
        self.command("complete", self.completion(attempt))
        self.check()
        self.check("acceptance")
        self.review()
        self.evidence.unlink()
        self.gate(success=False)

    def test_hold_wins_even_over_grant_and_default_no_grants(self):
        self.initial["grants"].append({"action": "publish", "target": "fixture/held-target"})
        self.ready()
        self.gate("fixture/held-target", success=False)
        self.state = self.root / "default.json"
        del self.initial["grants"]
        self.ready()
        self.gate(success=False)

    def test_malformed_state_fails_closed(self):
        self.ready()
        original = self.state.read_text()
        for content in ("{", "{}", "null", original.replace('"schema": 2', '"schema": 99'),
                        original.replace('"schema": 2', '"schema": 1')):
            self.state.write_text(content)
            self.command("status", success=False)
            self.gate(success=False)
        broken = json.loads(original)
        broken["checks"]["unit"]["generation"] = 999
        self.state.write_text(json.dumps(broken))
        self.gate(success=False)

    def test_state_and_lock_symlinks_and_unignored_repo_state(self):
        actual = self.root / "actual.json"
        self.state.symlink_to(actual)
        self.command("init", self.initial, success=False)
        self.state.unlink()
        lock = Path(str(self.state) + ".lock")
        lock.symlink_to(self.root / "actual.lock")
        self.command("init", self.initial, success=False)
        lock.unlink()
        self.command("init", self.initial, state=self.repo / "run.json", success=False)
        self.assertFalse((self.repo / "run.json").exists())
        state_dir = self.repo / ".state"
        state_dir.mkdir()
        self.state = state_dir / "run.json"
        self.ready()
        self.gate()

    def test_concurrent_writers_serialize(self):
        self.initialize()
        processes = [subprocess.Popen(self.args("begin", self.begin_payload(request_id="r%d" % i)),
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                     for i in range(6)]
        outcomes = [process.communicate(timeout=15) for process in processes]
        self.assertEqual(sum(process.returncode == 0 for process in processes), 1, outcomes)
        state = self.command("status")
        self.assertEqual(len(state["attempts"]), 1)

    def test_interrupted_atomic_write_keeps_previous_state(self):
        self.ready()
        before = self.state.read_bytes()
        # Inject only inside this subprocess by replacing the imported os.replace.
        code = ("import importlib.util, os; "
                "s=importlib.util.spec_from_file_location('run_state', %r); "
                "m=importlib.util.module_from_spec(s); s.loader.exec_module(m); "
                "m.os.replace=lambda *a: os._exit(73); "
                "m.main(%r)") % (str(SCRIPT), self.args("pause", {"reason": "interrupted"})[2:])
        process = subprocess.run([sys.executable, "-IB", "-c", code], capture_output=True, text=True)
        self.assertEqual(process.returncode, 73, process.stderr)
        self.assertEqual(self.state.read_bytes(), before)
        self.gate()


if __name__ == "__main__":
    unittest.main()
