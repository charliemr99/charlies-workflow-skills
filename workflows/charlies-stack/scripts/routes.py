#!/usr/bin/env python3
"""Installed, standard-library-only policy. Read one interpreted request from stdin."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
from typing import Any

Doc = dict[str, Any]
STACK = "charlies-stack"
MODE = "charlies-mode"
TARGET = Path(__file__).resolve().parents[2]
STATE = TARGET / ".charlies-workflow-skills"
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
DIGEST = re.compile(r"[a-f0-9]{64}")
INVALID = (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, RuntimeError)
CHECK_INPUTS = {
    "tests": {"head", "spec", "plan"},
    "review": {"head", "spec", "plan"},
    "qa": {"master", "format", "file", "language"},
    "publish": {"master", "format", "file", "language", "account", "copy", "time"},
}


def result(status: str, reason: str, workflow=None, missing=(), install_hint="") -> Doc:
    return {"status": status, "workflow": workflow, "reason": reason,
            "missing": sorted(set(missing)), "install_hint": install_hint}


def tree_digest(root: Path) -> str:
    """Mirror skill-package.py's length-framed digest; refuse links before delegation."""
    digest = hashlib.sha256()

    def feed(data: bytes):
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)

    if not root.is_absolute() or root.resolve(strict=True) != root:
        raise ValueError("noncanonical installation")
    for path in [root, *sorted(root.rglob("*"), key=Path.as_posix)]:
        feed(path.relative_to(root).as_posix().encode())
        feed(f"{path.lstat().st_mode & 0o111:o}".encode())
        if path.is_symlink():
            raise ValueError("linked resource")
        if path.is_dir():
            feed(b"directory")
        elif path.is_file():
            feed(b"file")
            with path.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    feed(chunk)
        else:
            raise ValueError("unsupported resource")
    return digest.hexdigest()


def verify(name: str, entries: Doc, records: Doc, receipt: Doc, caps: Doc) -> Doc | None:
    """Check one workflow and just its transitive closure, never discover by name."""
    harness = caps["harness"]
    missing = []
    optional = []
    seen = set()
    pending = [name]
    while pending:
        unit = pending.pop()
        if unit in seen:
            continue
        seen.add(unit)
        if not NAME.fullmatch(unit):
            raise ValueError("invalid name")
        entry = entries[unit]
        path = TARGET / unit
        resolved = caps["resolved"].get(unit)
        if entry["name"] != unit or harness not in entry["harnesses"]:
            return result("blocked", "Incompatible package identity or harness.", missing=[unit])
        if unit not in records:
            if path.exists() or path.is_symlink() or resolved:
                return result("blocked", "Unmanaged or conflicting copy; check with doctor.", missing=[unit])
            hint = shlex.join(["./scripts/install.sh", "--target-dir", str(TARGET),
                               "--harness", harness, "--workflow", name])
            return result("blocked", "Required module is not installed.", missing=[unit], install_hint=hint)
        if (unit == name or resolved is not None) and resolved != str(path):
            return result("blocked", "Harness resolution is unknown or shadowed.", missing=[unit])
        record = records[unit]
        metadata = {key: value for key, value in entry.items() if key != "source_digest"}
        catalog_digest = hashlib.sha256(json.dumps(metadata, sort_keys=True).encode()).hexdigest()
        if (record.get("catalog_digest") != catalog_digest
                or entry["source"] != record["source"]
                or entry["source_digest"] != record["source_digest"]
                or entry["dependencies"]["bundled"] != record["bundled"]
                or entry["dependencies"]["external_required"] != record["external_required"]):
            return result("blocked", "Catalog and receipt differ; update Stack and workflow together.",
                          missing=[unit])
        if (record["action"] not in ("created", "replaced")
                or not DIGEST.fullmatch(record["source_digest"])
                or record["installed_digest"] != tree_digest(path)):
            return result("blocked", "Installed files differ from receipt; check with doctor.", missing=[unit])
        for relative in ["SKILL.md", *entry["required_resources"]]:
            resource = path / relative
            if not resource.resolve().is_relative_to(path) or not resource.is_file():
                return result("blocked", "Required installed file is missing.", missing=[unit])
        if unit == name:
            activation = entry["activation"]
            header = (path / "SKILL.md").read_text().split("---", 2)[1].splitlines()
            policy = (path / "agents/openai.yaml").read_text().splitlines()
            if (entry["kind"] != "workflow" or activation["role"] != "explicit-entry"
                    or activation["implicit"] is not False or f"name: {name}" not in header
                    or "  allow_implicit_invocation: false" not in policy
                    or (harness != "codex" and "disable-model-invocation: true" not in header)):
                return result("blocked", "Explicit-only adapter required.", missing=[unit])
        for key in entry["resources"]:
            if unit == MODE and key == "packages/pstack":
                archive = path / "private/pstack.zip"
                digest = hashlib.sha256(archive.read_bytes()).hexdigest()
                if not (digest == record.get("archive_sha256") == entry["source"].get("archive_sha256")):
                    return result("blocked", "Mode archive mismatch.", missing=[unit])
                continue
            proof = receipt["resources"][key]
            if tree_digest(Path(proof["path"])) != proof["installed_digest"]:
                return result("blocked", "Private resource differs from receipt.", missing=[unit])
        missing.extend(set(entry["capabilities"]) - set(caps["available"]))
        deps = entry["dependencies"]
        for tool in deps["external_required"]:
            if caps.get("external", {}).get(tool["name"]) != tool["version"]:
                missing.append(tool["name"])
        pending.extend(deps["bundled"])
        optional.extend(entry["routing"].get("optional_capabilities", []))
    if missing:
        return result("blocked", "Required capabilities unavailable; no substitution.", missing=missing)
    if name == STACK:
        return None
    unavailable = set(optional) - set(caps["available"])
    reason = entries[name]["routing"]["outputs"][0]
    if unavailable:
        reason += "; optional work pending: " + ", ".join(sorted(unavailable))
    return result("route", f"{name}: {reason}.", name, unavailable)


def select(entries: Doc, intent: Doc, caps: Doc) -> Doc | str:
    issue = intent.get("ambiguity")
    if issue:
        questions = {"cost": "What budget is authorized for this phase?",
                     "external": "Should the result stay local or include an external action?"}
        return result("clarify", questions.get(issue, "Which deliverable should come first?"))
    choice = intent.get("workflow")
    excluded = intent.get("exclude", [])
    if choice and (choice == STACK or entries.get(choice, {}).get("kind") != "workflow"):
        return result("blocked", "Not a delegable workflow.")
    if choice and choice in excluded:
        return result("clarify", "Which workflow should be used given the exclusion?")
    task = intent.get("deliverable")
    if task == "caption" and not choice and not intent.get("next"):
        return result("direct", "Bounded caption edit; no workflow or publication.")
    if choice and not task:
        return choice
    candidates = [name for name, entry in entries.items()
                  if name != STACK and entry["kind"] == "workflow"
                  and task in entry["routing"].get("deliverables", [])]
    if choice:
        if choice not in candidates:
            return result("clarify", "Should the named workflow or the requested deliverable take priority?")
        return choice
    if MODE in candidates and MODE not in excluded and caps.get("prefer_mode") is True:
        return MODE
    allowed = [name for name in candidates if name != MODE and name not in excluded]
    if len(allowed) != 1:
        return result("clarify", "Which permitted deliverable or workflow should be used?")
    return allowed[0]


def eligible(index: Doc, receipt: Doc, intent: Doc, capabilities: Doc) -> Doc:
    if intent.get("invocation") != STACK:
        return result("inactive", "No explicit Stack invocation.")
    try:
        entries = index["entries"]
        harness = capabilities["harness"]
        for names in (capabilities["available"], intent.get("exclude", [])):
            if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
                return result("blocked", "Expected capability and exclusion lists.")
        records = {item["name"]: item for item in receipt["skills"]}
        if (receipt["schema_version"] != 2 or receipt["package"] != "charlies-workflow-skills"
                or not receipt["package_version"] or receipt["target_dir"] != str(TARGET)
                or harness not in ("codex", "claude", "cursor") or receipt["harness"] != harness
                or receipt.get("uninstall_status")):
            return result("blocked", "Wrong destination, adapter or inactive receipt.")
        if len(records) != len(receipt["skills"]) or list(records) != receipt["resolved_skills"]:
            return result("blocked", "Receipt inventory is inconsistent; check with doctor.")
        failure = verify(STACK, entries, records, receipt, capabilities)
        if failure:
            return failure
        selected = select(entries, intent, capabilities)
        if isinstance(selected, dict):
            return selected
        follow = intent.get("next")
        if follow:
            candidate = select(entries, {"deliverable": follow, "exclude": intent.get("exclude", [])},
                               capabilities)
            if isinstance(candidate, dict) or candidate == selected:
                return result("clarify", "Which distinct follow-up deliverable is authorized?")
        decision = verify(selected, entries, records, receipt, capabilities)
        if decision["status"] == "route":
            decision["version"] = records[selected].get("package_version", receipt["package_version"])
            decision["next"] = follow
            if selected == "charlies-workflow" and intent.get("deliverable"):
                track = {"feature": "Feature Track", "project": "Project Track"}
                decision["reason"] = f"{selected}: {track[intent['deliverable']]}."
            if intent.get("benchmark"):
                decision["reason"] += " Require reproducible measurements; no PR."
        return decision
    except INVALID:
        return result("blocked", "Cannot verify inventory, resources or adapter.")


def handoff_path(run: Doc) -> Path:
    project = Path(run["project"]).resolve(strict=True)
    if not project.is_dir() or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", run["id"]):
        raise ValueError("invalid project or run")
    local = project / "output/charlies-stack" / run["id"] / "handoff.json"
    home = Path.home().resolve()
    key = hashlib.sha256(os.fsencode(project)).hexdigest()
    private = home / ".charlies-stack/runs" / key / run["id"] / "handoff.json"
    if local.resolve() != local or private.resolve() != private:
        raise ValueError("linked state")
    # Check both the directory and the actual filename (including tracked exceptions).
    try:
        ignored = all(subprocess.run(
            ["git", "-C", str(project), "check-ignore", "-q", "--", str(path)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ).returncode == 0 for path in (local.parent, local))
    except FileNotFoundError:
        ignored = False
    if local.exists() and (not ignored or private.exists()):
        raise ValueError("unsafe or ambiguous state")
    if ignored and not private.exists():
        return local
    if private.is_relative_to(project):
        raise ValueError("no private location")
    return private


def save(path: Path, state: Doc):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as stream:
        try:
            json.dump(state, stream, indent=2)
            stream.flush()
            os.replace(stream.name, path)
        finally:
            Path(stream.name).unlink(missing_ok=True)


def resume(intent: Doc, run: Doc, old: Doc) -> Doc | None:
    if not old:
        if intent.get("advance"):
            return result("blocked", "No saved handoff to advance.")
        return None
    if old["scope"] != run["scope"] or old["goal"] != run.get("goal", old["goal"]):
        return result("clarify", "Should a new run be authorized for the changed scope?")
    intent["exclude"] = sorted(set(old["exclude"] + intent.get("exclude", [])))
    if intent.get("advance"):
        if not old["next"] or intent.get("deliverable") != old["next"] or intent.get("next"):
            return result("blocked", "No matching pending handoff.")
    else:
        if (intent.get("workflow", old["owner"]) != old["owner"]
                or intent.get("deliverable", old["deliverable"]) != old["deliverable"]
                or intent.get("next", old["next"]) != old["next"]):
            return result("clarify", "Start a new run instead of changing the saved route?")
        intent.update(workflow=old["owner"], deliverable=old["deliverable"], next=old["next"])
    return None


def retain_checks(checks: Doc, previous: Doc, inputs: set[str], changed: set[str]) -> Doc:
    retained = {}
    for key, check in checks.items():
        extra = check.get("depends_on", []) if isinstance(check, dict) else []
        if not isinstance(extra, list) or not all(isinstance(name, str) and name for name in extra):
            raise ValueError("invalid check dependencies")
        saved = previous.get(key)
        prior = saved.get("depends_on", []) if isinstance(saved, dict) else []
        if not set(prior).issubset(extra):
            # Keep the saved scope across partial resubmissions, including later resumes.
            extra = sorted(set(extra) | set(prior))
            if isinstance(check, dict):
                check = {**check, "depends_on": extra}
            elif check is True:
                check = {**saved, "depends_on": extra}
            else:
                continue
        dependencies = CHECK_INPUTS.get(key, set()) | set(extra)
        if key in inputs:
            dependencies.add(key)
        # Unscoped legacy records cannot be reused across input changes.
        if not changed or (dependencies and dependencies.isdisjoint(changed)):
            retained[key] = check
    return retained


def checkpoint(path: Path, old: Doc, run: Doc, intent: Doc, decision: Doc) -> Doc:
    owner = decision["workflow"]
    history = old.get("history", [])
    if intent.get("advance"):
        history = [*history, old["owner"]]
    if owner in history:
        return result("blocked", "Cannot return to a previous owner.")
    artifacts = run["artifacts"]
    if not isinstance(artifacts, dict):
        raise ValueError("invalid artifact map")
    if owner == "charlies-social-publishing" and not DIGEST.fullmatch(artifacts.get("master", "")):
        return result("blocked", "Identify the reviewed master before publication preparation.",
                      missing=["master"])
    decisions = {**old.get("decisions", {}), **run.get("decisions", {})}
    state = {
        "owner": owner, "version": decision["version"], "reason": decision["reason"],
        "goal": old["goal"] if old else run["goal"], "scope": run["scope"],
        "deliverable": intent.get("deliverable"), "next": decision["next"], "history": history,
        "decisions": decisions, "exclude": intent.get("exclude", []),
        "pending": run.get("pending", old.get("pending", [])), "artifacts": artifacts,
        "external": run.get("external", old.get("external", "none")),
    }
    inputs, changed = set(), set()
    if old:
        for field in ("artifacts", "decisions"):
            before, after = old[field], state[field]
            keys = before.keys() | after.keys()
            inputs.update(keys)
            changed.update(key for key in keys
                           if key not in before or key not in after or before[key] != after[key])
    upgraded = old and owner == old["owner"] and decision["version"] != old["version"]
    for field in ("approvals", "evidence"):
        checks = run.get(field, old.get(field, {}))
        state[field] = {} if upgraded else retain_checks(checks, old.get(field, {}), inputs, changed)
    save(path, state)
    decision["handoff"] = str(path)
    return decision


def route(request: Doc) -> Doc:
    try:
        intent = dict(request["intent"])
        if intent.get("invocation") != STACK:
            return result("inactive", "No explicit Stack invocation.")
        run = request.get("run")
        if run is not None:
            path = handoff_path(run)
            old = json.loads(path.read_text()) if path.exists() else {}
            # An outcome report must survive even when the installation cannot be verified.
            if run.get("external") == "uncertain":
                old = {**old, "external": "uncertain"}
                save(path, old)
            if old and old["external"] == "uncertain":
                if run.get("external") != "reconciled":
                    return result("blocked", "Verify the remote result and explicitly reconcile before retry.")
                if old == {"external": "uncertain"}:  # No prior delegation to resume.
                    old = {}
            failure = resume(intent, run, old)
            if failure:
                return failure
        elif intent.get("advance"):
            return result("blocked", "A handoff requires a saved run.")
        catalog = TARGET / STACK / "references/catalog.json"
        receipt = STATE / "receipt.json"
        if any(p.resolve(strict=True) != p for p in (catalog, receipt)):
            return result("blocked", "Linked catalog or receipt.")
        index = json.loads(catalog.read_text())
        proof = json.loads(receipt.read_text())
        decision = eligible(index, proof, intent, request["capabilities"])
        if run is not None and decision["status"] == "route":
            return checkpoint(path, old, run, intent, decision)
        return decision
    except INVALID:
        return result("blocked", "Invalid request, installed inventory or private state.")


if __name__ == "__main__":
    try:
        print(json.dumps(route(json.load(sys.stdin))))
    except ValueError:
        print(json.dumps(result("blocked", "Invalid JSON request.")))
