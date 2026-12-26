#!/usr/bin/env python3
"""Local Codex reducer. Effects are simulation instructions, never network calls."""

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import secrets
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo


OWNER = "charlies-social-publishing"
ROUTE = {"platform", "account", "language"}
FIELDS = ROUTE | {"sha256", "copy", "schedule", "timezone"}
REVIEW_SECONDS = 900


def text(value):
    return isinstance(value, str) and bool(value.strip())


def strings(values):
    return isinstance(values, list) and bool(values) and all(map(text, values))


def digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def checked_master(request):
    master = request["master"]
    path = Path(request["file"])
    if not path.is_absolute() or not path.is_file() or not path.stat().st_size:
        raise ValueError
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    qa = request["qa"]
    if (master["readiness"] != "final" or master["pending"] != []
            or master["sha256"] != actual or qa["sha256"] != actual
            or qa["language"] != master["language"] or qa["passed"] is not True
            or not strings(master["qa"]) or qa["evidence"] != master["qa"]
            or not isinstance(master["claims"], list)
            or not isinstance(request["claim_ledger"], dict)):
        raise ValueError
    return master


def checked_handoff(request, master):
    if "handoff" not in request:
        return None
    handoff = request["handoff"]
    if (handoff["owner"] != OWNER or handoff["deliverable"] != "publish"
            or handoff["external"] != "none" or handoff["artifacts"]["master"] != master["sha256"]
            or handoff["pending"] != []
            or not isinstance(handoff["exclude"], list) or OWNER in handoff["exclude"]
            or not all(text(handoff[key]) for key in ("goal", "scope", "version"))):
        raise ValueError
    fields = ("goal", "scope", "version", "decisions", "pending", "artifacts")
    return {key: handoff[key] for key in fields}


def checked_batch(request, master, now):
    rows = request["batch"]
    if not isinstance(rows, list) or not rows:
        raise ValueError
    seen = set()
    latest = now
    for row in rows:
        if not isinstance(row, dict) or row.keys() != FIELDS or not all(map(text, row.values())):
            raise ValueError
        if row["sha256"] != master["sha256"] or row["language"] != master["language"]:
            raise ValueError
        route = {key: row[key] for key in ROUTE}
        for field in ("accounts", "destinations"):
            routes = request[field]
            if not isinstance(routes, list) or routes.count(route) != 1:
                raise ValueError
        destination = (row["platform"], row["account"])
        if destination in seen:
            raise ValueError
        seen.add(destination)
        when = datetime.fromisoformat(row["schedule"])
        zone = ZoneInfo(row["timezone"])
        if (when.tzinfo is None or when.timestamp() <= now
                or when.astimezone(zone).utcoffset() != when.utcoffset()):
            raise ValueError
        latest = max(latest, when.timestamp())
    for claim_id in master["claims"]:
        claim = request["claim_ledger"][claim_id]
        until = datetime.fromisoformat(claim["valid_until"])
        if (claim["status"] != "verified" or not text(claim_id)
                or not text(claim["wording"]) or not strings(claim["sources"])
                or until.tzinfo is None or until.timestamp() < latest):
            raise ValueError
    return [row.copy() for row in rows]


def result(state, action=None):
    effect = None
    if action:
        effect = {"action": action, "review": state["review"], "batch": deepcopy(state["batch"])}
    # The review stays stable for lookup; the journal also binds status and proof.
    return {"state": dict(state, journal_sha256=digest(state)), "effect": effect}


def complete_ids(ids, batch):
    return strings(ids) and len(set(ids)) == len(ids) == len(batch)


def reconcile(state, observation):
    # Only an independent simulated read of the original, complete batch counts.
    if isinstance(observation, dict):
        ids = observation.get("post_ids")
        if (observation.get("review") == state["review"]
                and observation.get("batch") == state["batch"]
                and complete_ids(ids, state["batch"])):
            return result(dict(state, status="verified", post_ids=ids.copy()))
    return result(state, "simulate-lookup")


def step(request, state=None, *, confirm=None, observation=None):
    """Advance one trusted local journal. Only the separate caller can confirm."""
    try:
        if state is None:
            state = {}
        else:
            state = deepcopy(state)
            checksum = state.pop("journal_sha256")
            if checksum != digest(state):
                raise ValueError
            if state.get("reconciliation_only"):
                return result(state)
        status = state.get("status")
        if status in ("prepared", "awaiting-confirmation", "unknown", "verified"):
            fields = ("simulation", "file", "batch", "context", "expires", "nonce")
            snapshot = {key: state[key] for key in fields}
            if (state["simulation"] is not True or not state["batch"]
                    or state["review"] != digest(snapshot)):
                raise ValueError
        # Never allow a new request (even a changed file) to overwrite an attempt.
        if status == "unknown":
            return reconcile(state, observation)
        if status == "verified":
            if not complete_ids(state["post_ids"], state["batch"]):
                raise ValueError
            return result(state)
        if state and status not in ("prepared", "awaiting-confirmation", "blocked"):
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return result({"status": "blocked", "simulation": True, "reconciliation_only": True,
                       "reason": "Invalid journal. Stop and reconcile any prior attempt."})

    try:
        reason = "Codex simulation only."
        if request["harness"] != "codex":
            raise ValueError
        reason = "Check the finished file, language and digest-bound QA evidence."
        master = checked_master(request)
        reason = "Check handoff ownership, master, pending decisions, exclusions and remote uncertainty."
        context = checked_handoff(request, master)
        reason = "Check exact destinations, batch, claim ledger and schedule."
        now = int(time.time())
        batch = checked_batch(request, master, now)
        delivery = {"simulation": True, "file": request["file"], "batch": batch,
                    "context": digest([master, request["claim_ledger"], context])}
        if status in ("prepared", "awaiting-confirmation"):
            if (now < state["expires"] <= now + REVIEW_SECONDS
                    and all(state[key] == value for key, value in delivery.items())):
                if confirm == state["review"]:
                    return result(dict(state, status="unknown"), "simulate-publish")
                return result(dict(state, status="awaiting-confirmation"))
        snapshot = dict(delivery, expires=now + REVIEW_SECONDS, nonce=secrets.token_hex(16))
        stage = "prepared" if not state and confirm is None else "awaiting-confirmation"
        return result(dict(snapshot, review=digest(snapshot), status=stage))
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, OSError):
        return result({"status": "blocked", "simulation": True, "reason": reason})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-simulation", metavar="REVIEW")
    args = parser.parse_args()
    data = json.load(sys.stdin)
    print(json.dumps(step(data["request"], data.get("state"), confirm=args.confirm_simulation)))
