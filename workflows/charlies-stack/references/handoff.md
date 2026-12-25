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

Saved exclusions remain in force across owners. Changing the active owner's
version clears prior evidence and approvals.
Refresh `artifacts` from actual files and repository state every time, including
`head` (exact Git HEAD), `master` (SHA-256 of the final file) and other relevant
version or digest keys. Adding, removing or changing an input invalidates
dependent evidence and approvals, even if resubmitted in the same request.
Checkpoint the change first, then record fresh checks.

- `tests` and `review` depend on `head`, `spec` and `plan`. Adding a demo master
  does not invalidate engineering checks for the same HEAD.
- `qa` and `publish` depend on `master`, `format`, `file` and `language`.
  Publication also depends on `account`, `copy` and `time`.
- Each record also depends on any artifact or decision with its own key.
  For other dependencies include input names in the record, for example
  `"build": {"depends_on": ["head", "platform"], "result": "passed"}`.
  These extend, never replace, the standard checks. Records without any
  known dependencies expire on any input change.

Reserve `next` for a separately requested output. Finish and checkpoint the
first phase before passing `advance: true` with that deliverable as the new
intent, not another next request. For engineering to demo, carry exact HEAD,
test evidence and design choices into video. For video to publish, verify the
master and QA (a saved publishing route requires the lowercase master SHA-256
in `artifacts.master`), then show exact account, file, language, copy and scheduled
time and await explicit confirmation in the publishing workflow. Never send
from Stack. Report `run.external: "uncertain"` immediately for an unknown
outcome. This blocks the run before installation or capability checks and
preserves the last verified handoff. Reconcile remotely through the authorized
owner before any retry. Only then supply `run.external: "reconciled"` on the
same run. The block remains until that request passes verification and
checkpoints successfully. A completed handoff cannot route back.

## Installation boundary

The installer embeds `references/catalog.json` as `{"entries": {name: entry}}`
before computing the router's installed digest. Include the full v2 catalog,
including helper dependencies and uninstalled workflows. Populate each
workflow's `routing` directly from the package manifest at catalog build
time. All routing fields are string arrays except `maturity` (string):
`deliverables`, `positive`, `negative`, `inputs`, `outputs`, `limits` and
`optional_capabilities`. Required capabilities and harnesses are on the entry.
The script reads the generated catalog, never the source manifest.

Use the same target's v2 receipt. The ordered names in `skills` must match
`resolved_skills` exactly, without duplicates. Each staged unit's
`catalog_digest` is the SHA-256 hex digest of UTF-8 `json.dumps(entry,
sort_keys=True)` with default separators and the top-level `source_digest`
removed. Stack, the owner and all their bundled dependencies must match the
installed catalog. Migrated records without this pin remain manageable but
require an explicit update before delegation. Update Stack and the affected
workflows together from the same release, including shared consumers.

Per-skill `package_version` overrides the receipt version. Mode ships a pinned
private archive inside its installed wrapper, verified against its receipt
before extraction outside discovery. For other private resources the
receipt's `resources` maps each canonical package key to an absolute installed
`path` and `installed_digest`. A missing proof blocks the route. The installer
and local receipt are trusted; hashes detect drift, not a forged installation.
