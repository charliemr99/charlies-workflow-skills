#!/usr/bin/env python3
"""Local documentary workflow state. See pstack/docs/run-state.md.

This is metadata integrity, not a security boundary or proof of external work.
Only fixed, read-only Git commands are executed. No external action is performed.
"""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import uuid


class Rejected(Exception):
    def __init__(self, message, code="rejected"):
        super().__init__(message)
        self.code = code


def require(condition, message, code="rejected"):
    if not condition:
        raise Rejected(message, code)


def text(value):
    require(isinstance(value, str) and bool(value.strip()), "Expected nonempty string")


def fields(value, required, optional=()):
    require(isinstance(value, dict), "Expected JSON object")
    require(set(required) <= set(value) <= set(required) | set(optional),
            "Missing or unknown fields; required: " + ", ".join(required))


def strings(value, nonempty=False):
    require(isinstance(value, list), "Expected string list")
    for item in value:
        text(item)
    require(len(set(value)) == len(value), "Duplicate list entries")
    require(not nonempty or bool(value), "List must not be empty")


def integer(value, minimum=0):
    require(type(value) is int and value >= minimum, "Invalid generation")


def digest(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value), "Invalid SHA-256")


def head_value(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", value), "Invalid HEAD")


def absolute(value):
    text(value)
    path = Path(value)
    require(path.is_absolute() and str(path) == value and ".." not in path.parts,
            "Paths must be normalized and absolute")
    return path


def no_symlinks(path):
    for part in (path,) + tuple(path.parents):
        require(not part.is_symlink(), "Symlink paths are forbidden: " + str(part))


def file_bytes(value):
    path = absolute(value)
    no_symlinks(path)
    fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "Expected regular file")
        return stream.read()


def evidence(value):
    require(bool(file_bytes(value).strip()), "Evidence must be a nonempty regular file")


def git(repo, *args, allow_failure=False):
    # Ignore environment overrides that could silently select a different checkout.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["LC_ALL"] = "C"
    result = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", str(repo), *args],
                            env=env, capture_output=True, text=True)
    require(allow_failure or result.returncode == 0, "Git inspection failed: " + result.stderr.strip())
    return result


def repo_path(value):
    path = absolute(value)
    require(path.is_dir() and path.resolve() == path, "Repository must be an absolute real directory")
    root = git(path, "rev-parse", "--show-toplevel").stdout.strip()
    require(Path(root).resolve() == path, "Repository must be the working-tree root")
    return path


def actual_head(state, clean=False):
    repo = repo_path(state["repo"])
    head = git(repo, "rev-parse", "--verify", "HEAD").stdout.strip()
    head_value(head)
    if clean:
        dirty = git(repo, "status", "--porcelain=v1", "--untracked-files=all",
                    "--ignore-submodules=none").stdout
        require(not dirty, "Checkout has tracked or untracked changes")
    return head


def safe_state_path(path):
    """Require an existing parent and Git-ignored paths inside any checkout."""
    no_symlinks(path)
    require(path.parent.is_dir(), "State parent directory must already exist")
    if path.exists():
        require(path.is_file(), "State/lock must be a regular file")
    # Never use Git administrative storage, even when check-ignore considers it ignored.
    require(".git" not in path.parts, "State cannot live in Git administrative storage")
    root = git(path.parent, "rev-parse", "--show-toplevel", allow_failure=True)
    if root.returncode == 0:
        ignored = git(root.stdout.strip(), "check-ignore", "--quiet", "--", str(path), allow_failure=True)
        require(ignored.returncode == 0, "In-repository state/lock/temp paths must be Git-ignored")
    else:
        require("not a git repository" in root.stderr.lower(), "Cannot determine state repository boundary")


@contextmanager
def locked(path, shared=False):
    lock = Path(str(path) + ".lock")
    safe_state_path(path)
    safe_state_path(lock)
    fd = os.open(str(lock), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        require(stat.S_ISREG(os.fstat(fd).st_mode), "Lock must be a regular file")
        fcntl.flock(fd, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        safe_state_path(path)
        require(os.stat(str(lock), follow_symlinks=False).st_ino == os.fstat(fd).st_ino,
                "Lock file changed while acquiring lock")
        yield
    finally:
        os.close(fd)


def pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, "Duplicate JSON key: " + key)
        result[key] = value
    return result


def read_json(path):
    return json.loads(file_bytes(str(path)), object_pairs_hook=pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(Rejected("Invalid JSON constant")))


def atomic_write(path, state):
    validate(state)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            safe_state_path(Path(temporary))
            json.dump(state, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        no_symlinks(path)
        os.replace(temporary, str(path))
        directory = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


REQUEST = ("request_id", "role", "actor", "model", "effort", "head", "generation")
COMPLETION = ("attempt_id", "generation", "head", "result", "evidence")
CHECK = ("name", "head", "generation", "proof_revision", "verdict", "evidence")
REVIEW = ("actor", "head", "generation", "proof_revision", "verdict", "evidence")
INIT = ("repo", "goal", "author", "model", "effort", "spec", "plan", "approval_evidence",
        "required_checks", "terminal_destination", "standing_restrictions")


def request_shape(value):
    fields(value, REQUEST)
    for key in ("request_id", "role", "actor", "model", "effort", "head"):
        text(value[key])
    integer(value["generation"], 1)
    require(value["role"] in ("worker", "verifier"), "Invalid role")
    head_value(value["head"])


def completion_shape(value):
    fields(value, COMPLETION)
    for key in ("attempt_id", "result", "evidence"):
        text(value[key])
    require(value["result"] in ("success", "failure"), "Invalid completion result")
    integer(value["generation"], 1)
    head_value(value["head"])
    absolute(value["evidence"])


def receipt_shape(value, review=False):
    fields(value, REVIEW if review else CHECK)
    for key in (("actor" if review else "name"), "head", "verdict", "evidence"):
        text(value[key])
    require(value["verdict"] in (("ship", "iterate") if review else ("pass", "fail", "pending")),
            "Invalid verdict")
    head_value(value["head"])
    absolute(value["evidence"])
    integer(value["generation"], 1)
    integer(value["proof_revision"])


def grants_shape(grants):
    require(isinstance(grants, list), "Expected explicit grant list")
    for grant in grants:
        fields(grant, ("action", "target"))
        text(grant["action"])
        text(grant["target"])
    require(len({(g["action"], g["target"]) for g in grants}) == len(grants), "Duplicate grant")


def validate(state):
    fields(state, ("schema", "repo", "goal", "author", "model", "effort", "approval",
                   "required_checks", "grants", "blocked_targets", "terminal_destination",
                   "standing_restrictions", "head", "generation", "candidate_ready", "attempts",
                   "checks", "proof_revision", "review", "pause", "pause_history", "resume_evidence"))
    require(type(state["schema"]) is int and state["schema"] == 2, "Unsupported state schema; explicit new run required")
    for key in ("goal", "author", "model", "effort", "terminal_destination"):
        text(state[key])
    absolute(state["repo"])
    head_value(state["head"])
    integer(state["generation"])
    require(type(state["candidate_ready"]) is bool, "Invalid candidate flag")
    require(state["candidate_ready"] == (state["generation"] > 0), "Invalid candidate generation")
    strings(state["required_checks"], nonempty=True)
    strings(state["blocked_targets"])
    strings(state["standing_restrictions"])
    grants_shape(state["grants"])
    approval = state["approval"]
    fields(approval, ("spec", "spec_sha256", "plan", "plan_sha256", "plan_spec_sha256", "evidence"))
    for key in ("spec", "plan", "evidence"):
        absolute(approval[key])
    for key in ("spec_sha256", "plan_sha256", "plan_spec_sha256"):
        digest(approval[key])
    require(approval["spec_sha256"] == approval["plan_spec_sha256"], "Plan is not bound to spec")
    require(isinstance(state["attempts"], dict), "Invalid attempts")
    ids = set()
    active_workers = 0
    for request_id, attempt in state["attempts"].items():
        fields(attempt, ("attempt_id", "generation", "head", "request", "status", "completion"))
        text(attempt["attempt_id"])
        require(attempt["attempt_id"] not in ids, "Duplicate attempt ID")
        ids.add(attempt["attempt_id"])
        request_shape(attempt["request"])
        require(request_id == attempt["request"]["request_id"], "Request ID mismatch")
        integer(attempt["generation"], 1)
        increment = int(attempt["request"]["role"] == "worker")
        require(attempt["generation"] == attempt["request"]["generation"] + increment,
                "Attempt does not match its dispatch generation")
        require(attempt["generation"] <= state["generation"], "Attempt generation is in the future")
        head_value(attempt["head"])
        require(attempt["head"] == attempt["request"]["head"], "Attempt HEAD mismatch")
        require(attempt["request"]["model"] == state["model"] and
                attempt["request"]["effort"] == state["effort"], "Attempt model/effort mismatch")
        require(attempt["status"] in ("active", "completed", "invalidated"), "Invalid attempt status")
        if attempt["status"] != "invalidated":
            require(attempt["generation"] == state["generation"] and attempt["head"] == state["head"],
                    "Live attempt belongs to another candidate")
        if attempt["status"] == "active":
            require(attempt["completion"] is None, "Active attempt has completion")
            active_workers += int(attempt["request"]["role"] == "worker")
        if attempt["completion"] is not None:
            completion_shape(attempt["completion"])
            for key in ("attempt_id", "head", "generation"):
                require(attempt["completion"][key] == attempt[key], "Completion attribution mismatch")
        require(attempt["status"] != "completed" or attempt["completion"] is not None,
                "Completed attempt missing receipt")
    require(active_workers <= 1, "Conflicting active writers")
    integer(state["proof_revision"])
    require(isinstance(state["checks"], dict), "Invalid checks")
    for name, receipt in state["checks"].items():
        receipt_shape(receipt)
        require(receipt.get("generation") == state["generation"] and receipt["head"] == state["head"],
                "Stale check receipt")
        require(name == receipt["name"] and name in state["required_checks"], "Unknown check receipt")
        require(receipt["proof_revision"] < state["proof_revision"], "Invalid check revision")
    if state["review"] is not None:
        receipt_shape(state["review"], review=True)
        require(state["review"].get("generation") == state["generation"] and
                state["review"]["head"] == state["head"], "Stale review")
        require(state["review"]["actor"] not in authors(state), "Author cannot review own work")
        require(state["review"]["proof_revision"] + 1 == state["proof_revision"], "Review has stale proof set")
    require(isinstance(state["pause_history"], list), "Invalid pause history")
    pause_ids = set()
    for pause in state["pause_history"]:
        fields(pause, ("reason", "pause_id"))
        text(pause["reason"])
        text(pause["pause_id"])
        require(pause["pause_id"] not in pause_ids, "Duplicate pause identity")
        pause_ids.add(pause["pause_id"])
    if state["pause"] is not None:
        require(bool(state["pause_history"]) and state["pause"] == state["pause_history"][-1],
                "Current pause does not match latest hold")
        require(not any(a["status"] == "active" for a in state["attempts"].values()), "Paused active attempt")
    require(isinstance(state["resume_evidence"], list), "Invalid resume history")
    strings(state["resume_evidence"])
    for path in state["resume_evidence"]:
        absolute(path)
        require(path != approval["evidence"], "Resume must have its own explicit evidence")


def authors(state):
    # Rebinding a candidate invalidates receipts, never the producer's authorship.
    return {state["author"]} | {
        attempt["request"]["actor"] for attempt in state["attempts"].values()
        if attempt["request"]["role"] == "worker"}


def approval_current(state):
    approval = state["approval"]
    for artifact in ("spec", "plan"):
        try:
            current = hashlib.sha256(file_bytes(approval[artifact])).hexdigest()
        except (OSError, Rejected) as error:
            raise Rejected("Approved artifact unavailable; needs reapproval: " + str(error), "needs-reapproval")
        require(current == approval[artifact + "_sha256"],
                "Approved " + artifact + " changed; needs reapproval", "needs-reapproval")
    evidence(approval["evidence"])


def current(state, expected=None, clean=False):
    require(state["pause"] is None, "Run is paused; explicit resume evidence required")
    require(state["candidate_ready"], "Bind a candidate first")
    approval_current(state)
    head = actual_head(state, clean=clean)
    require(head == state["head"], "Actual HEAD changed; bind a new candidate")
    require(expected is None or expected == head, "Stale requested HEAD")


def checks_pass(state):
    for name in state["required_checks"]:
        receipt = state["checks"].get(name)
        require(receipt is not None and receipt["verdict"] == "pass", "Required check not passing: " + name)
        evidence(receipt["evidence"])


def advance_generation(state):
    """Invalidate proof and attempts, retaining historical producers and reports."""
    state["generation"] += 1
    state["checks"] = {}
    state["review"] = None
    for attempt in state["attempts"].values():
        attempt["status"] = "invalidated"


def initialize(data):
    fields(data, INIT, ("grants", "blocked_targets"))
    repo_path(data["repo"])
    for key in ("goal", "author", "model", "effort", "terminal_destination"):
        text(data[key])
    strings(data["required_checks"], nonempty=True)
    strings(data["standing_restrictions"])
    evidence(data["approval_evidence"])
    spec = file_bytes(data["spec"])
    plan = file_bytes(data["plan"])
    require(bool(spec.strip()) and bool(plan.strip()), "Approved artifacts must not be empty")
    spec_hash = hashlib.sha256(spec).hexdigest()
    state = {key: data[key] for key in ("repo", "goal", "author", "model", "effort", "required_checks",
                                      "terminal_destination", "standing_restrictions")}
    state.update({"schema": 2, "approval": {
        "spec": data["spec"], "spec_sha256": spec_hash,
        "plan": data["plan"], "plan_sha256": hashlib.sha256(plan).hexdigest(),
        "plan_spec_sha256": spec_hash, "evidence": data["approval_evidence"]},
        "grants": data.get("grants", []), "blocked_targets": data.get("blocked_targets", []),
        "generation": 0, "candidate_ready": False, "attempts": {}, "checks": {}, "proof_revision": 0, "review": None,
        "pause": None, "pause_history": [], "resume_evidence": []})
    state["head"] = actual_head(state)
    validate(state)
    return state


def transition(state, command, data):
    if command == "status":
        fields(data, ())
        return state
    if command == "candidate":
        fields(data, ())
        require(state["pause"] is None, "Run is paused")
        approval_current(state)
        head = actual_head(state, clean=True)
        if head != state["head"] or not state["candidate_ready"]:
            state["head"] = head
            state["candidate_ready"] = True
            advance_generation(state)
        return {"head": state["head"], "generation": state["generation"]}
    if command == "pause":
        fields(data, ("reason",))
        text(data["reason"])
        pause = dict(data, pause_id=str(uuid.uuid4()))
        state["pause"] = pause
        state["pause_history"].append(pause)
        if state["candidate_ready"]:
            advance_generation(state)
        return dict(pause, paused=True, generation=state["generation"])
    if command == "resume":
        fields(data, ("evidence", "pause_id"))
        require(state["pause"] is not None, "Run is not paused")
        text(data["pause_id"])
        require(data["pause_id"] == state["pause"]["pause_id"], "Stale resume: pause identity changed")
        evidence(data["evidence"])
        require(data["evidence"] != state["approval"]["evidence"] and
                data["evidence"] not in state["resume_evidence"],
                "Resume requires a new explicit evidence file, not initial or previous approval")
        state["resume_evidence"].append(data["evidence"])
        state["pause"] = None
        return {"paused": False}
    if command == "begin":
        request_shape(data)
        current(state, data["head"])
        require(data["model"] == state["model"] and data["effort"] == state["effort"], "Exact model/effort mismatch")
        existing = state["attempts"].get(data["request_id"])
        if existing is not None:
            require(existing["request"] == data, "Request ID reused with different input")
            require(existing["status"] != "invalidated" and existing["generation"] == state["generation"],
                    "Request was invalidated; use a new request ID")
            return existing
        require(data["generation"] == state["generation"], "Stale dispatch generation")
        if data["role"] == "worker":
            require(not any(a["status"] == "active" and a["request"]["role"] == "worker"
                            for a in state["attempts"].values()), "Conflicting active writer")
            advance_generation(state)
        attempt = {"attempt_id": str(uuid.uuid4()), "generation": state["generation"], "head": state["head"],
                   "request": dict(data), "status": "active", "completion": None}
        state["attempts"][data["request_id"]] = attempt
        return attempt
    if command == "complete":
        completion_shape(data)
        current(state, data["head"])
        attempt = next((a for a in state["attempts"].values() if a["attempt_id"] == data["attempt_id"]), None)
        require(attempt is not None, "Unknown attempt")
        require(attempt["status"] != "invalidated" and data["generation"] == state["generation"] and
                data["generation"] == attempt["generation"] and data["head"] == attempt["head"], "Stale attempt")
        evidence(data["evidence"])
        if attempt["completion"] is not None:
            require(attempt["completion"] == data, "Completion replay differs")
        else:
            attempt["completion"] = dict(data)
            attempt["status"] = "completed"
        return attempt
    if command in ("check", "review"):
        fields(data, CHECK if command == "check" else REVIEW)
        receipt_shape(data, review=command == "review")
        current(state, data["head"], clean=True)
        require(data["generation"] == state["generation"], "Stale receipt generation")
        evidence(data["evidence"])
        require(not any(a["status"] == "active" and a["request"]["role"] == "worker"
                        for a in state["attempts"].values()), "Active writer must finish before checks/review")
        receipt = dict(data)
        if command == "check":
            require(data["name"] in state["required_checks"], "Unknown acceptance/check ID")
            if state["checks"].get(data["name"]) == data:
                return state["checks"][data["name"]]
            require(data["proof_revision"] == state["proof_revision"], "Stale proof revision")
            state["checks"][data["name"]] = receipt
            state["proof_revision"] += 1
            state["review"] = None
        else:
            checks_pass(state)
            require(data["actor"] not in authors(state), "Author cannot review own work")
            if state["review"] == data:
                return state["review"]
            require(data["proof_revision"] == state["proof_revision"], "Stale reviewed proof revision")
            state["review"] = receipt
            state["proof_revision"] += 1
        return receipt
    if command == "gate":
        fields(data, ("action", "target"))
        text(data["action"])
        text(data["target"])
        current(state, clean=True)
        checks_pass(state)
        require(not any(a["status"] == "active" and a["request"]["role"] == "worker"
                        for a in state["attempts"].values()), "Active writer blocks publication")
        review = state["review"]
        require(review is not None and review["verdict"] == "ship" and review["actor"] not in authors(state),
                "Independent ship review required")
        evidence(review["evidence"])
        require(data["target"] not in state["blocked_targets"], "Target is independently blocked")
        require(data in state["grants"], "No exact action/target grant")
        return dict(data, allowed=True, executed=False, head=state["head"], generation=state["generation"],
                    proof_revision=state["proof_revision"])
    raise Rejected("Unknown command")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True)
    parser.add_argument("command", choices=("init", "status", "candidate", "begin", "complete", "check",
                                           "review", "pause", "resume", "gate"))
    parser.add_argument("--input")
    args = parser.parse_args(argv)
    try:
        path = absolute(args.state)
        data = read_json(absolute(args.input)) if args.input else {}
        with locked(path, shared=args.command in ("status", "gate")):
            if args.command == "init":
                require(not path.exists(), "State already exists; initialization never overwrites")
                state = initialize(data)
                output = state
            else:
                state = read_json(path)
                validate(state)
                output = transition(state, args.command, data)
            if args.command not in ("status", "gate"):
                atomic_write(path, state)
        print(json.dumps(output, sort_keys=True))
        return 0
    except (Rejected, OSError, ValueError) as error:
        print(json.dumps({"ok": False, "code": getattr(error, "code", "invalid-state-or-input"),
                          "error": str(error)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
