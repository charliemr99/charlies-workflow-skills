# Installed router contract

Use the installed script with JSON on standard input and read one JSON result
on standard output. Run with Python 3.11+, isolated and without bytecode writes
(`python3 -IB scripts/routes.py`). Never send private material to an evaluator.
This is policy for an already interpreted request, not a language classifier.
No script action installs a module, invokes a model or makes a remote request.

## Local inputs

Example using synthetic paths. Replace paths with actual absolute paths. For
a preview omit `run`; for delegation supply it. Do not infer harness resolution
from a receipt, search order or matching name.

```json
{
  "intent": {
    "invocation": "charlies-stack", "deliverable": "feature",
    "exclude": [], "next": "video"
  },
  "capabilities": {
    "harness": "codex", "available": [], "external": {},
    "resolved": {
      "charlies-stack": "/target/charlies-stack",
      "charlies-workflow": "/target/charlies-workflow"
    }
  },
  "run": {
    "id": "demo-01", "project": "/project", "goal": "Fix and demonstrate",
    "scope": "Local change and demo only", "artifacts": {},
    "decisions": {"format": "vertical"}, "pending": ["Review the demo"]
  }
}
```

- Set invocation only from the explicit request. Deliverable is `feature`,
  `project`, `video`, `studio`, `publish` or bounded `caption`. Set `workflow`
  only for an explicit name, `exclude` to excluded names, `benchmark` for
  measured comparisons and `ambiguity` to `deliverable`, `cost` or `external`
  only for a material unresolved choice. No silent fallback.
- Supply observed `harness`, `available` capability names, exact external
  versions by tool name, and canonical skill directories in `resolved` for
  Stack and the owner. Report any helper overrides too. Unknown or conflicting
  workflow resolution blocks delegation. Only set `prefer_mode: true` from
  a previously enabled local preference. A preference is not install state.
- Use the result's `status`, `workflow`, `reason`, `missing` and `install_hint`.
  A route also names its version, next deliverable and, for a saved run,
  private handoff path. A route never conveys external authorization.

## One owner at a time

Use a fresh run ID per goal and scope. Use a single writer. The script writes
`output/charlies-stack/<id>/handoff.json` only when Git ignores the directory
and file. Otherwise use private user storage outside the project. Read the
saved handoff locally, not into public logs. Keep only decision summaries,
local references and artifact identities. No credentials, sessions or media.
Mode's execution state stays in its own journal.

On resume use the same project, ID, scope and current artifact map. Reuse valid
answers, spec and plan references in `decisions`; do not interview the user again.
Supply complete updated `pending` lists and `evidence` and `approvals` maps
when changing them. Record what each approval covered, its fingerprint and
expiry. Validate them with the owner's gates every time. Never treat a saved
boolean or prior QA alone as permission. A changed scope needs a new approved
run. Reuse only reviewed, still applicable decisions.

Saved exclusions remain in force across owners. Superseding a decision or
changing the active owner's version clears prior evidence and approvals.
Refresh `artifacts` from actual files and repository state every time, including
`head` (exact Git HEAD), `master` (SHA-256 of the final file) and other relevant
version or digest keys. A changed map invalidates evidence and approvals;
checkpoint the change first, then record fresh checks. Invalidate tests and
review after code changes, QA and publication approval after master changes.
Revalidate any change in account, file, language, copy or time, even if the
master is unchanged. Do not carry stale approvals across a transition.

Reserve `next` for a separately requested output. Finish and checkpoint the
first phase before passing `advance: true` with that deliverable as the new
intent, not another next request. For engineering to demo, carry exact HEAD,
test evidence and design choices into video. For video to publish, verify the
master and QA (a saved publishing route requires the lowercase master SHA-256
in `artifacts.master`), then show exact account, file, language, copy and scheduled
time and await explicit confirmation in the publishing workflow. Never send
from Stack. Record `external: "uncertain"` for an unknown outcome. Stop and
reconcile remotely through the authorized owner before any retry; the run
stays blocked. A completed handoff cannot route back.

## Installation boundary

The installer embeds `references/catalog.json` as `{"entries": {name: entry}}`
before computing the router's installed digest. Include the full v2 catalog,
including helper dependencies and uninstalled workflows. Populate each
workflow's `routing` from the matching key in `routing.json` at catalog build
time. All routing fields are string arrays except `maturity` (string):
`deliverables`, `positive`, `negative`, `inputs`, `outputs`, `limits` and
`optional_capabilities`. Required capabilities and harnesses are on the entry.
The script reads the generated catalog, never the source manifest.

Use the same target's v2 receipt with v1 skill records. Per-skill
`package_version` overrides the receipt version. For private resources the
receipt's `resources` maps each canonical package key to an absolute installed
`path` and `installed_digest`. A missing proof blocks the route. The installer
and local receipt are trusted; hashes detect drift, not a forged installation.
