#!/usr/bin/env python3
"""Plan Stack evaluations offline and summarize reviewed fixture observations."""

from __future__ import annotations

import argparse
import json
import os
import re
import runpy
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any


Doc = dict[str, Any]
ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
START = "<!-- stack-catalog:start -->"
END = "<!-- stack-catalog:end -->"
SUITE = json.loads((ROOT / "evals/stack-harness.json").read_text())
MATRIX = SUITE["matrix"]
CONTROLS = ("model", "effort", "versions", "input_hash")


def render_readme(text: str) -> str:
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError("Expected one ordered pair of stack-catalog markers")
    rows = ["| Name | Kind | Invocation | Harnesses | License |", "| --- | --- | --- | --- | --- |"]
    for entry in json.loads((ROOT / "manifest.json").read_text())["skills"]:
        activation = "Implicit allowed" if entry["activation"]["implicit"] else "Explicit only"
        rows.append(
            f"| `{entry['name']}` | {entry['kind']} | {activation} | "
            f"{', '.join(entry['harnesses'])} | {entry['license']} |"
        )
    return "\n".join([text.partition(START)[0] + START, *rows, END + text.partition(END)[2]])


def planned_cases() -> list[Doc]:
    routes = json.loads((ROOT / "evals/stack-routes.json").read_text())["cases"]
    cases = []
    for harness, requirements in MATRIX.items():
        for name, level in requirements.items():
            if level == "package":
                cases.append(dict(harness=harness, case=name, variant="package", evidence=level))
        if requirements["charlies-stack"] != "live":
            continue
        for item in SUITE["negative"]:
            cases.append(dict(item, harness=harness, language="en", expected_route=None, evidence="live"))
        for index, route in enumerate(routes):
            workflow = route["expected"]["workflow"]
            if workflow and requirements[workflow] != "live":
                workflow = None  # A package check is not permission to delegate.
            for variant in (("direct", "routed") if workflow else ("routed",)):
                cases.append(dict(harness=harness, case=f"route-{index}-{route['language']}",
                                  language=route["language"], variant=variant, evidence="live",
                                  expected_route=workflow, goal=route["goal"]))
        for check in SUITE["checks"]:
            name = check["workflow"]
            if requirements[name] in ("live", "simulated"):
                for variant in ("direct", "routed"):
                    cases.append(dict(check, harness=harness, language="en", variant=variant,
                                      evidence=requirements[name], expected_route=name))
    return cases


def missing_inputs() -> list[str]:
    entries = json.loads((ROOT / "manifest.json").read_text())["skills"]
    workflows = {entry["name"] for entry in entries if entry["kind"] == "workflow"}
    missing = [path for path in SUITE["inputs"] if not (ROOT / path).exists()]
    return missing + sorted(MATRIX["codex"].keys() - workflows)


def dry_run() -> Doc:
    # Read the existing contracts without entering either evaluator's CLI.
    smoke = runpy.run_path(str(ROOT / "scripts/eval-workflow.py"))
    lifecycle = runpy.run_path(str(ROOT / "scripts/eval-full-lifecycle.py"))
    scenario = lifecycle["load_scenario"]()
    return {
        "mode": "dry-run", "model_calls": 0, "remote_writes": 0, "release_ready": False,
        "matrix": MATRIX, "cases": planned_cases(), "missing_inputs": missing_inputs(),
        "smoke_controls": [case["id"] for case in smoke["load_cases"]()],
        "fixture": scenario["fixture"], "oracle": lifecycle["ORACLE_PATH"].name,
        "decant_version": lifecycle["DECANT_VERSION"],
    }


def total(values: list[Any]) -> int | None:
    if values and all(type(value) is int and value >= 0 for value in values):
        return sum(values)
    return None


def native_tokens(run: Doc) -> Doc:
    usage = (run.get("native") or {}).get("tokens") or {}
    codex = run.get("harness") == "codex"
    return {
        "input": usage.get("uncached_input_tokens" if codex else "input_tokens"),
        "output": usage.get("output_tokens"),
        "cache_read": usage.get("cached_input_tokens" if codex else "cache_read_input_tokens"),
        "cache_write": usage.get("cache_write_input_tokens" if codex else "cache_creation_input_tokens"),
    }


def case_key(row: Doc) -> tuple[str, str, str]:
    return row.get("harness"), row.get("case"), row.get("variant")


def candidate_sha(run: Doc) -> str | None:
    versions = run.get("versions")
    package = versions.get("package") if isinstance(versions, dict) else None
    if isinstance(package, str) and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", package):
        return package
    return None


def observed_versions(run: Doc, plan: Doc) -> bool:
    versions = run.get("versions")
    if not isinstance(versions, dict):
        return False
    cli, tools = versions.get("cli"), versions.get("tools")
    if not isinstance(cli, str) or not cli.strip() or not isinstance(tools, dict):
        return False
    if (plan["expected_route"] or run.get("tool_calls")) and not tools:
        return False
    return all(isinstance(value, str) and value.strip() for item in tools.items() for value in item)


def summarize_runs(runs: list[Doc]) -> Doc:
    """Score reviewed observations against the plan. Never copy arbitrary fields to output."""
    expected = {case_key(row): row for row in planned_cases()}
    observed = {case_key(run): run for run in runs}
    unique = len(observed) == len(runs)
    candidates = {candidate_sha(run) for run in runs}
    same_candidate = len(candidates) == 1 and None not in candidates
    valid = same_candidate and unique
    comparable = valid
    pairs = defaultdict(dict)
    hits = {"live": 0, "simulated": 0}
    totals = {"live": 0, "simulated": 0}
    for key, run in observed.items():
        harness, case, variant = key
        plan = expected.get(key)
        if not plan or run.get("evidence") != plan["evidence"]:
            valid = False
            continue
        if run.get("passed") is not True or run.get("external_actions") != []:
            valid = False
        if variant == "package":
            continue
        if not observed_versions(run, plan):
            comparable = valid = False
        evidence = plan["evidence"]
        totals[evidence] += 1
        if not all(run.get(field) for field in CONTROLS):
            valid = False
        route = plan["expected_route"]
        if (
            run.get("isolated") is True
            and run.get("router_activated") is (variant == "routed")
            and "actual_route" in run and run["actual_route"] == route
            and run.get("expected_route") == route
        ):
            hits[evidence] += 1
        else:
            valid = False
        if route:
            pairs[harness, case][variant] = run

    comparable = comparable and bool(pairs)
    for pair in pairs.values():
        if set(pair) != {"direct", "routed"}:
            comparable = valid = False
            continue
        direct, routed = pair["direct"], pair["routed"]
        for field in CONTROLS:
            if not direct.get(field) or direct[field] != routed.get(field):
                comparable = valid = False
        for field in ("deliverable", "approvals", "limits", "actual_route"):
            if direct.get(field) is None or direct[field] != routed.get(field):
                valid = False

    live = [run for run in runs if run.get("evidence") == "live"]
    usage = [native_tokens(run) for run in live]
    tokens = {key: total([row[key] for row in usage]) for key in usage[0]} if usage else {}
    return {
        "runs": len(runs), "comparable": comparable, "passed": valid,
        "live_route_hits": hits["live"], "live_route_total": totals["live"],
        "simulated_route_hits": hits["simulated"], "simulated_route_total": totals["simulated"],
        "live_verified": valid and len(live) == len(runs),
        "release_ready": valid and observed.keys() == expected.keys() and not missing_inputs(),
        "tokens": tokens if any(value is not None for value in tokens.values()) else None,
        "decant_runs": sum(bool((run.get("decant") or {}).get("session")) for run in live),
        **{key: total([run.get(key) for run in live])
           for key in ("repeated_questions", "tool_calls", "wall_time_ms")},
    }


def run_case(adapter: Path, directory: Path, row: Doc, model: str, effort: str) -> Doc:
    """The trusted adapter provides the sandbox, model access and independent checks."""
    home, work = directory / "home", directory / "work"
    home.mkdir(parents=True)
    if row["case"] == "feedback-inbox":
        shutil.copytree(ROOT / "evals/fixtures/feedback-inbox", work)
    else:
        work.mkdir()
    invocation = {"direct": row["expected_route"], "routed": "charlies-stack", "uninvoked": None}
    request = {
        "case": row["case"], "harness": row["harness"], "language": row["language"],
        "invocation": invocation[row["variant"]], "goal": row["goal"],
        "model": model, "effort": effort, "external_actions": "fixture-only",
        "evidence": row["evidence"],
    }
    (directory / "plan.json").write_text(json.dumps(row))
    with (directory / "stderr.log").open("w") as log, (directory / "result.json").open("w") as result:
        subprocess.run(
            [str(adapter)], cwd=work, input=json.dumps(request), text=True, check=True,
            env={"HOME": str(home), "TMPDIR": str(directory), "PATH": os.defpath},
            stdout=result, stderr=log, timeout=3600,
        )
    response = json.loads((directory / "result.json").read_text())
    if not isinstance(response, dict) or response.get("isolated") is not True:
        raise ValueError("Missing sandbox attestation")
    if response.get("external_actions") != [] or response.get("evidence") != row["evidence"]:
        raise ValueError("Unexpected external action or evidence type")
    if response.get("model") != model or response.get("effort") != effort:
        raise ValueError("Model or effort drift")
    return {**response, **row}


def run_adapter(harness: str) -> int:
    adapter = Path(os.environ.get("CHARLIES_STACK_ADAPTER", ""))
    model = os.environ.get("CHARLIES_STACK_MODEL")
    effort = os.environ.get("CHARLIES_STACK_EFFORT")
    if not adapter.is_absolute() or not adapter.is_file() or not os.access(adapter, os.X_OK):
        raise ValueError("Set CHARLIES_STACK_ADAPTER to an absolute, trusted executable")
    if not model or not effort:
        raise ValueError("Pin CHARLIES_STACK_MODEL and CHARLIES_STACK_EFFORT")
    if missing_inputs():
        raise ValueError("Missing Stack inputs; inspect --dry-run")
    cases = [row for row in planned_cases() if row["harness"] == harness and row["variant"] != "package"]
    evidence = Path(tempfile.mkdtemp(prefix="stack-evals-"))
    runs = []
    try:
        for index, row in enumerate(cases):
            runs.append(run_case(adapter, evidence / str(index), row, model, effort))
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError(f"Adapter failed; inspect private temporary run {evidence.name}") from None
    summary = summarize_runs(runs)
    # A single harness cannot establish cross-harness readiness.
    print(json.dumps(dict(summary, run_id=evidence.name, release_ready=False), indent=2))
    return 0 if summary["passed"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--live", action="store_true")
    modes.add_argument("--check-readme", action="store_true")
    modes.add_argument("--write-readme", action="store_true")
    parser.add_argument("--harness", choices=("codex", "claude"))
    args = parser.parse_args(argv)
    if args.live:
        if not args.harness:
            parser.error("--live requires --harness")
        try:
            return run_adapter(args.harness)
        except ValueError as error:
            parser.error(str(error))
    if args.harness:
        parser.error("--harness requires --live")
    if args.dry_run:
        print(json.dumps(dry_run(), indent=2, ensure_ascii=False))
        return 0
    current = README.read_text(encoding="utf-8")
    generated = render_readme(current)
    if generated != current:
        if args.check_readme:
            parser.error("Stale catalog: run scripts/eval-stack.py --write-readme")
        README.write_text(generated, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
