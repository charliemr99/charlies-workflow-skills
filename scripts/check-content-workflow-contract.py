#!/usr/bin/env python3
"""Check the portable content contract and synthetic evidence, not real media."""

import json
import re
from pathlib import Path
from statistics import median

import yaml

from skill_relationships import validate_all

ROOT = Path(__file__).resolve().parents[1]
NAME = "charlies-content-workflow"
REFERENCES = {
    "planning.md": [
        "Interactive spec approval is the default", "autonomous", "plan_source_spec_sha256",
        "material changes reopen discovery and approval", "evidence ledger",
    ],
    "content-brief-and-research.md": [
        "one core promise", "one CTA", "funnel stage", "Capture date", "Freshness",
        "known, assumed, time-sensitive, deferred, or blocked",
        "primary or authoritative current sources",
    ],
    "claims-and-evidence.md": [
        "`fact`", "`computation`", "`benchmark`", "`projection`", "`opinion`", "`blocked`",
        "within 24 hours of final export", "public-safe", "Real site footage",
        "Benchmarks are optional", "source repository", "machine", "routes", "commands",
        "runtime", "package manager", "warmups", "measured runs", "statistics and ranges",
        "raw logs", "benchmark manifest", "project-specific scope",
    ],
    "production-and-hyperframes.md": [
        "English and Spanish are separately timed variants",
        "Natural recorded audio becomes the edit master clock", "Final visual owner",
        "Exact script EN", "Exact script ES", "On-screen text", "Evidence source",
        "Caveat", "Edit instruction", "Readiness", "Final asset", "framing", "eye line",
        "safe areas", "alternate takes", "handles", "room tone", "Preserve original recordings",
        "real brand assets", "mobile", "consistent safe margins", "compact layouts",
        "proportional comparisons", "deterministic timelines", "HyperFrames is optional",
        "one HyperFrames project per visible-language variant", "hyperframes check",
        "one representative frame per beat", "Rendering waits for visual approval",
        "placeholder is `previsualized`", "Full-decode every rendered clip",
        "No motion text", "burned-in", "no more than two", "lower-middle",
        "-14 LUFS", "<= -1.5 dBTP", "final encode",
    ],
    "final-av-qa-and-handoff.md": [
        "Final compiled output", "Full-decode", "ffprobe", "frame rate", "codecs",
        "integrated loudness", "true peak", "A/V sync", "captions cover every spoken word",
        "motion-text decision", "matched source and final A-roll frames", "HDR-to-SDR",
        "contact sheets", "black frames", "stale labels", "final claim ledger",
        "source evidence", "final masters", "video-stream identity", "English and Spanish masters",
        "changed master invalidates QA and publication approval",
        "Production completion does not authorize publishing",
        "`language`", "`sha256`", "`qa`", "`claims`", "`readiness`", "`pending`",
    ],
}


def require_text(path: Path, phrases: list[str]) -> None:
    content = path.read_text(encoding="utf-8")
    normalized = " ".join(content.split())
    missing = [
        phrase
        for phrase in phrases
        if " ".join(phrase.split()) not in normalized
    ]
    if missing:
        raise AssertionError(f"{path}: missing {missing}")
    for forced in ("every content request must run a benchmark", "benchmarks are mandatory",
                   "hyperframes is required for every", "every request requires hyperframes"):
        if forced in normalized.lower():
            raise AssertionError(f"{path}: benchmark and HyperFrames routes must remain optional")


def require_ordered_text(path: Path, phrases: list[str]) -> None:
    content = path.read_text(encoding="utf-8")
    cursor = 0
    for phrase in phrases:
        position = content.find(phrase, cursor)
        if position < 0:
            if phrase in content:
                raise AssertionError(f"{path}: phrase out of order {phrase!r}")
            raise AssertionError(f"{path}: missing ordered phrase {phrase!r}")
        cursor = position + len(phrase)


def validate_openai_metadata(path: Path) -> None:
    content = path.read_text(encoding="utf-8")
    document = yaml.safe_load(content)
    interface = document.get("interface") if isinstance(document, dict) else None
    if not isinstance(interface, dict):
        raise AssertionError(f"{path}: interface metadata is missing")

    expected = {
        "display_name": "Charlie's Content Workflow",
        "short_description": "Evidence-backed short-form content production",
        "default_prompt": (
            "Use $charlies-content-workflow to research, prove, script, produce, "
            "caption, verify, and hand off an evidence-backed short-form video."
        ),
    }
    for key, value in expected.items():
        if interface.get(key) != value:
            raise AssertionError(f"{path}: invalid {key}; expected {value!r}")
        if f'  {key}: "{value}"' not in content.splitlines():
            raise AssertionError(f"{path}: {key} must be quoted")
    policy = document.get("policy")
    if not isinstance(policy, dict) or policy.get("allow_implicit_invocation") is not False:
        raise AssertionError(f"{path}: implicit invocation must remain disabled")


def validate_unit(unit: Path) -> None:
    validate_openai_metadata(unit / "agents/openai.yaml")
    skill = unit / "SKILL.md"
    content = skill.read_text(encoding="utf-8")
    if len(content.splitlines()) > 180 or (unit / "actions").exists():
        raise AssertionError("Keep the entry thin and independent of engineering actions")
    if "charlies-workflow" in content or "## Parent Handoff" in content:
        raise AssertionError("Content may not depend on engineering")
    require_text(skill, [
        "$charlies-content-workflow", "explicit-only", "authorized transfer from explicitly invoked Stack",
        "Never invoke Stack", "no Git, software TDD, draft PR or publication",
        "Strategy and research only", "Evidence-backed pre-production package",
        "Full production and master delivery", "Refresh or re-version", "source ledger",
        "claim ledger", "shot matrix", "compiled masters", "publication authority boundary",
        "HyperFrames are optional", "default to English and Spanish scripts",
        "camera placeholder is never final footage", "Wait for visual approval",
        *(f"(references/{name})" for name in REFERENCES),
    ])
    require_ordered_text(skill, [
        "## Activation Boundary", "## Scope Routing", "### 1. Brief and Research Gate",
        "### 2. Claim and Evidence Gate", "### 3. Editorial and Production Gate",
        "### 4. Final Master and Handoff Gate", "## Authority Boundary",
    ])
    for name, phrases in REFERENCES.items():
        require_text(unit / "references" / name, phrases)


# These fixtures model spoken, subtitled masters with both camera and B-roll.
# "publishable" means eligible for separate review, never permission to post.
MASTER_CHECKS = {
    "visual-approval", "camera", "b-roll", "motion-text", "compiled-output", "full-decode",
    "probe", "audio", "sync", "captions", "caption-face-safety", "color", "framing",
    "final-claim-reconciliation",
}


def supports_speedup(measurement: dict, percent: int) -> bool:
    """Recompute the synthetic fixture's median speedup, not elapsed-time reduction."""
    if not isinstance(measurement, dict) or type(percent) is not int or percent <= 0:
        return False
    for key in ("scope", "source", "machine", "command", "runtime", "package_manager",
                "baseline_config", "candidate_config"):
        value = measurement.get(key)
        if not isinstance(value, str) or not value.strip():
            return False
    if measurement["baseline_config"].strip() == measurement["candidate_config"].strip():
        return False
    warmups = measurement.get("warmups")
    if type(warmups) is not int or warmups < 0 or measurement.get("statistic") != "median":
        return False
    baseline = measurement.get("baseline_ms")
    candidate = measurement.get("candidate_ms")
    for runs in (baseline, candidate):
        if not isinstance(runs, list) or len(runs) < 3:
            return False
        if any(type(ms) is not int or ms <= 0 for ms in runs):
            return False
    return (len(baseline) == len(candidate)
            and median(baseline) * 100 == median(candidate) * (100 + percent))


def benchmark_blockers(case: dict) -> set[str]:
    ids = case.get("claims")
    ledger = case.get("benchmark_claims")
    measurements = case.get("measurements")
    if (not isinstance(ids, list) or not ids
            or not all(isinstance(key, str) and key.strip() for key in ids)
            or not isinstance(ledger, dict)):
        return {"benchmark-claims"}
    pending = set()
    for key in ids:
        claim = ledger.get(key)
        if not isinstance(claim, dict):
            pending.add("benchmark-claims")
            continue
        if claim.get("status") != "ready" or claim.get("public_safe") != "approved":
            pending.add("benchmark-claims")
        if not isinstance(measurements, dict) or not supports_speedup(
                measurements.get(key), claim.get("speedup_percent")):
            pending.add("benchmark-measurements")
    return pending


def evaluate(case: dict) -> dict:
    """Simulate readiness only. P09 owns A9 media verification."""
    scope = case["scope"]
    if scope == "edit":
        return {"simulation": True, "readiness": "direct", "previews": [], "publishable": False}
    evidence = set(case["evidence"])
    required = {"source-ledger", "claim-ledger", "freshness"}
    if scope != "script":
        required.add("shot-matrix")
    if scope == "master":
        required.update(MASTER_CHECKS)
    pending = required - evidence
    if case.get("benchmark") or "benchmark_claims" in case:
        if "benchmark-protocol" not in evidence:
            pending.add("benchmark-protocol")
        pending.update(benchmark_blockers(case))
    previews = []
    readiness = "script"
    digest = case.get("sha256")
    if scope == "preview":
        for lang, shot in case.get("previews", {}).items():
            if shot["line"] and shot["voice_seconds"] == shot["cut_seconds"] > 0:
                previews.append(lang)
        readiness = "checked preview"
        if not previews or set(previews) != set(case["languages"]):
            pending.add("timing")
    elif scope == "master":
        if not re.fullmatch("[0-9a-f]{64}", digest or "") or digest != case.get("qa_sha256"):
            pending.add("sha256")
        language = case.get("language")
        if not isinstance(language, str) or not language.strip() or language != case.get("qa_language"):
            pending.add("language")
        readiness = "final"
    if case.get("placeholder"):
        pending.add("camera")
        readiness = "previsualized"
    if pending and not (case.get("placeholder") and pending == {"camera"}):
        readiness = "blocked"
    return {
        "simulation": True,
        "language": case.get("language"), "sha256": digest, "qa": sorted(evidence),
        "claims": case.get("claims", []), "readiness": readiness, "pending": sorted(pending),
        "previews": previews, "publishable": readiness == "final",
    }


def evaluate_fixtures(document: dict) -> dict:
    if (document["schema_version"] != 1 or
            document["evidence_boundary"] != "deterministic-content-routing-contract"):
        raise AssertionError("Expected deterministic content fixtures")
    results = {}
    for case in document["positive_cases"] + document["negative_cases"]:
        name = case["id"]
        if name in results:
            raise AssertionError(f"Duplicate fixture: {name}")
        if case["scope"] == "edit" and case.get("must_not_implicitly_invoke") is not True:
            raise AssertionError(f"{name}: must not implicitly invoke content")
        if name == "benchmark-reel-bilingual":
            gates = {"claim-ledger", "freshness", "benchmark-protocol", "shot-matrix",
                     "bilingual-timing", "compiled-output", "caption-face-safety",
                     "full-decode", "final-claim-reconciliation"}
            if not gates.issubset(case["required_gates"]):
                raise AssertionError(f"{name}: incomplete gates")
        result = evaluate(case)
        if result["readiness"] != case["expected"]:
            raise AssertionError(f"{name}: unexpected readiness {result}")
        results[name] = result
    required = {"benchmark-reel-bilingual", "script-only", "verified-master",
                "translation", "caption-rewrite", "unverified-benchmark",
                "camera-placeholder", "incomplete-captions"}
    if missing := required - results.keys():
        raise AssertionError(f"Missing content fixtures: {sorted(missing)}")
    return results


def validate_contract(root: Path = ROOT) -> None:
    validate_all(root)
    manifest = json.loads((root / "manifest.json").read_text())
    entry, = (s for s in manifest["skills"] if s["name"] == NAME)
    package = f"workflows/{NAME}"
    expected = {
        "kind": "workflow", "package_path": package, "ownership": "greenbyte-authored",
        "license": "MIT", "activation": {"role": "explicit-entry", "implicit": False},
        "source": {"type": "repository-owned", "path": package},
        "resources": [], "capabilities": [],
        "dependencies": {"bundled": [], "external_required": [], "external_optional": []},
        "required_resources": ["agents/openai.yaml", *(f"references/{n}" for n in REFERENCES)],
    }
    for key, value in expected.items():
        if entry.get(key) != value:
            raise AssertionError(f"{NAME}: unexpected {key}")
    if entry["routing"].get("deliverables") != ["video"]:
        raise AssertionError("Only video should route to content")
    validate_unit(root / package)
    evaluate_fixtures(json.loads((root / "evals" / f"{NAME}-contract.json").read_text()))


if __name__ == "__main__":
    validate_contract()
    print("Content workflow contract is valid (synthetic simulation only; no media verified).")
