# Charlie’s Mode durable local run state

`skills/charlies-workflow/scripts/run_state.py` is a Python 3.9+ standard-library
CLI for recording the private workflow's approvals, candidate HEAD, attributed attempts,
checks, review, holds, and explicitly scoped grants. It uses POSIX `flock` and
filesystem synchronization on macOS/Linux. It does not spawn agents, run checks,
call GitHub, install anything, merge, deploy, or change existing permissions.
Its only subprocesses are fixed, read-only Git inspections.

**Evidence is documentary. This is not a security boundary, cryptographic actor
identity, or proof that a claimed external check actually ran.** A user who can
edit the state can forge a structurally valid history. The CLI enforces metadata
consistency for cooperating callers; it does not confer platform permissions.

## Invocation and files

Use the wrapper result for `controller` and `state`. Set `run_dir` to the
parent of `state`. Replace all example values with verified run inputs.

```sh
python3 "$controller" --state "$state" init --input "$run_dir/init.json"
python3 "$controller" --state "$state" candidate
python3 "$controller" --state "$state" status
```

The state parent must already exist. All paths in payloads are normalized,
absolute paths. Use canonical paths from the wrapper. State, lock, artifacts, input, and evidence paths reject
symlinks, including symlink ancestors. Artifacts and evidence must be nonempty
regular files. Paths inside a Git checkout are accepted for state, its
`run.json.lock` sidecar, and temporary writes only when `git check-ignore` proves
each ignored. An ignored directory is the simplest choice. Git administrative
storage is forbidden. Store state and evidence outside versioned source.

Every successful command prints one JSON value to stdout. `status` prints the
full validated state. Rejections return exit code 1 and JSON on stderr:
`{"ok":false,"code":"rejected","error":"..."}`. Malformed JSON, unsupported
schemas, duplicate keys, unknown fields, inconsistent generations, and malformed
nested records fail closed. CLI usage errors use argparse's exit code 2.

Mutations take an exclusive sidecar lock, load and validate schema 2, apply the
transition, validate again, write and fsync a same-directory temporary file,
atomically replace the state, and fsync its directory. `status` and `gate` use a
shared lock and do not rewrite state; they may create the lock sidecar. Never
delete or replace the sidecar while commands may be running. A crashed process
releases its OS lock. An interrupted write leaves the prior or next complete
JSON, never a partial replacement; a crash before replacement can leave an
orphan `run.json.tmp-*` file. Clean those up only with no active writers.

## Payload schema

All commands accept `--input` containing a JSON object. `status` and `candidate`
accept no input or `{}`. Other commands require the fields listed below. Unknown
fields are rejected. Strings are nonempty; lists contain unique entries.

Schema 2 requires caller-supplied freshness fields. Schema 1 states and legacy
payloads fail closed; they are never silently upgraded or stamped as fresh.
To move from an old state, preserve its history externally and obtain explicit
approval for a new state path carrying forward the applicable restrictions,
target holds, and grants. There is no automatic migration or historical-author
import; the coordinator must retain earlier producer identities in companion
records and exclude them from independent review across runs.

`generation` is the evidence generation, not a commit counter. It advances on
initial candidate binding, each changed HEAD, each new worker dispatch, and each
pause after a candidate has been bound. These advances clear all checks/review
and invalidate every prior worker/verifier attempt while retaining its history.
A return from HEAD A through B back to A therefore has a different generation.

`proof_revision` starts at 0 and monotonically advances whenever a changed check
or review receipt is accepted. Both `check` and `review` must carry the revision
they observed. This compare-and-set rule prevents an old pass from overwriting a
newer failure, binds review to the exact check set reviewed, and prevents an old
ship verdict from overwriting a newer iterate verdict. It does not advance for
an exact replay of a still-stored receipt. Read `status` for the
current generation/revision before assigning work and retain those values with
the assignment; do not attach fresh values to a delayed old result. A stale
request requires reconciliation and, where applicable, new work and evidence.

### `init`

```json
{
  "repo": "<resolved-repository>",
  "goal": "Implement the approved change",
  "author": "author-identity",
  "model": "selected-model",
  "effort": "high",
  "spec": "<resolved-approved-spec.md>",
  "plan": "<resolved-approved-plan.md>",
  "approval_evidence": "<resolved-user-approval.md>",
  "required_checks": ["unit", "acceptance"],
  "grants": [{"action": "publish", "target": "approved-target"}],
  "blocked_targets": ["blocked-target"],
  "terminal_destination": "review candidate",
  "standing_restrictions": ["No live external actions during implementation"]
}
```

The repository must be the actual Git working-tree root with a valid HEAD.
`required_checks` must contain at least one acceptance/check ID. `grants` and
`blocked_targets` are optional and default to empty lists. All other fields are
required. An empty `standing_restrictions` list explicitly means none. No grants
are inferred from a goal, terminal destination, or review. The example grant is
illustrative; omit it unless the user explicitly authorized that action/target.
The requested model and effort are preserved literally; the CLI has no default
model and does not substitute another one.

Initialization records HEAD, SHA-256 hashes of spec and plan bytes, and the
approved spec hash that the plan is bound to. Approval evidence documents the
user's authorization for this exact configuration; the CLI cannot interpret
consent in prose. Existing state is never overwritten. Generation starts at 0;
call `candidate` before recording work.

### `candidate`

Requires an unpaused run, unchanged approval artifacts, and a clean real checkout
(tracked and untracked changes fail; ignored files are allowed). This is the only
command that binds a new HEAD. The initial binding or a changed HEAD increments
generation, clears checks and review, and invalidates all old attempts while
retaining their historical attribution. Repeating the same clean HEAD is a
no-op. Ship review never transfers to a different HEAD.

Changed/missing spec or plan returns `code: "needs-reapproval"`; hashes are never
silently refreshed. Obtain explicit approval and initialize a new state path for
a changed spec/plan. Preserve all still-applicable restrictions and target holds
in that newly approved configuration. There is deliberately no automatic
reauthorization or grant-editing command.

### `begin`

```json
{"request_id":"unique-request","role":"worker","actor":"worker-identity","model":"selected-model","effort":"high","head":"<full-current-HEAD>","generation":1}
```

`role` is `worker` or `verifier`. HEAD must match both the state and actual Git
HEAD, and a new request's `generation` must equal the current generation. Exact
model/effort must match initialization. Returns a persisted attempt with UUID
`attempt_id`, generation, HEAD, request, status, and optional completion. A worker
request expecting generation G advances it and receives attempt generation G+1;
a verifier request receives G without advancing it. Use the returned attempt's
generation for completion, not the dispatch request's generation.

An identical request ID/payload is idempotent while its attempt remains current:
it returns that same attempt without another generation advance. This replay is
recognized before comparing the dispatch generation to current generation.
Different input under the same ID fails. Invalidated IDs cannot be reused. A
new request ID with an old generation also fails, even if HEAD is unchanged.
Only one active worker is allowed. Verifiers may coexist, but a new worker
invalidates all existing verifier attempts; they must be explicitly reassigned
at the new generation. Worker/verifier attribution is separate.

A newly begun worker advances generation and clears checks/review, even at the
same HEAD. Active
workers block checks, review, and publication gates. A missing report says nothing
about process liveness. The CLI does not kill a worker when it invalidates one.
Begin and complete allow a dirty working tree so an attempt can report work;
candidate, checks, review, and gate require cleanliness. If actual HEAD changes,
the old attempt cannot complete: bind a new candidate and use a new request ID.

When a worker commits HEAD A to HEAD B before completing, preserve its original
report as an external evidence file with the original attempt ID, generation,
actor, and both HEADs. A rejected stale completion does not attach that report to
state or turn it into a successful receipt. `candidate` retains the invalidated
attempt and its original worker attribution; any completion already recorded
before the HEAD change also remains historical. All those workers remain authors
for the rest of the run and cannot independently review B.

If a current-candidate worker receipt is needed, begin a **real follow-up** at B
with a new request ID and the same worker identity. Inspect/reconcile B, then
complete that new attempt with a new report linking the original report and
attempt. Describe only the follow-up actually performed; do not relabel old work
as a new success or substitute a fresh actor identity to evade authorship. The
original attempt stays invalidated, and its stale completion stays rejected.
Run fresh checks and obtain an independent review of B after that follow-up.

### `complete`

```json
{"attempt_id":"<returned-UUID>","generation":2,"head":"<full-current-HEAD>","result":"success","evidence":"<resolved-report.md>"}
```

`result` is `success` or `failure`. Attempt ID, generation, and HEAD must match
exactly. Requires an unpaused current candidate and existing evidence. Identical
completion replay is idempotent; changed completion data is rejected. Stale or
invalidated attempts, including late reports after pause, fail. Completion never
becomes a check or independent ship review automatically. A verifier receipt
alone cannot authorize publication.

### `check`

```json
{"name":"unit","head":"<full-current-HEAD>","generation":2,"proof_revision":0,"verdict":"pass","evidence":"<resolved-test-output.txt>"}
```

`name` must be a declared required check. `verdict` is `pass`, `fail`, or `pending`.
Caller `generation` must equal current generation. A changed receipt also requires
caller `proof_revision` to equal the current revision; acceptance increments that
revision and clears prior review. For the example, the receipt retains its
submitted revision 0 while state advances to revision 1. Submit the next required
check with revision 1, or obtain the current revision from `status` if another
command may have run. Concurrent different checks assigned the same revision
cannot both commit: reconcile the losing submission against the new check set.

An exact replay of the still-stored receipt is a no-op: it does not increment
revision or invalidate review. A superseded receipt fails its stale revision
check. Every required ID must have a pass receipt; failed, pending, or absent
receipts are never passing. The evidence file must exist and be nonempty.
**This records a reported result; it does not execute or independently validate
the test.**

### `review`

```json
{"actor":"independent-reviewer","head":"<full-current-HEAD>","generation":2,"proof_revision":2,"verdict":"ship","evidence":"<resolved-review.md>"}
```

`verdict` is `ship` or `iterate`. Requires a current, clean, unpaused candidate and
all required checks passing. Caller `generation` must equal the current state.
A changed review also requires caller `proof_revision` to equal the current
revision, then advances the state revision by one. The example assumes two
accepted required checks at generation 2: review submits revision 2, retains 2
in its receipt, and advances state to 3. A later review must expect revision 3.
A receipt from an earlier check set or superseded verdict cannot replace current
review, even when HEAD/generation match and checks now pass again.

An exact replay of the still-stored current review is recognized before the
revision comparison and returns that receipt without advancing revision. It
cannot restore a review cleared by work, pause, changed HEAD, or changed checks.
The actor must differ from the init author and every worker ever attributed to
this run, including earlier generations and invalidated attempts.
When there is no worker, the init author still cannot self-review. Actor strings
are documentary identities, not authenticated principals. `iterate` never ships.

### `pause` and `resume`

```json
{"reason":"User asked to stop pending reconciliation"}
```

Every pause creates a unique `pause_id` and persists its reason/history. Its
response includes `paused:true`, `pause_id`, `reason`, and current `generation`.
If a candidate is bound, pause advances generation, invalidates all attempts,
and clears checks/review. Before initial candidate binding, generation remains
0 and the unique pause ID still distinguishes holds. Repeating `pause` is a new
hold, even with the same reason; it is not an idempotent retry. It has no remote
effects. Existing standing restrictions and target blocks remain. Time passing
never resumes a run.

```json
{"pause_id":"<ID-of-the-specific-pause-being-resumed>","evidence":"<resolved-new-explicit-resume-approval.md>"}
```

Resume requires the exact current `pause_id` and a nonempty evidence file whose path differs
from initial approval and all prior resume receipts. This records a new explicit
resume instruction; callers must ensure the file actually documents that
instruction for that specific pause. A delayed resume for P1 cannot clear P2,
including when both pauses occurred before candidate binding. Obtain new
explicit evidence for the current hold; do not retarget an old approval. No
other payload fields are accepted. Resume neither clears target
blocks nor grants permissions, revives old attempts, or restores ship review.
Even an unchanged candidate needs fresh checks and independent review after
pause/resume. Resume does not advance generation again.

### `gate`

```json
{"action":"publish","target":"approved-target"}
```

Requires clean real HEAD, current approval hashes, all required passing check
receipts, an independent current ship review, no active worker, an unpaused run,
an unblocked target, and an exact stored action/target grant. Both fields use
literal string equality; no wildcard expansion or target-alias resolution is
performed. A block takes precedence even when a matching grant exists.

Success returns `{"allowed":true,"executed":false,"action":"...","target":"...",
"head":"...","generation":2,"proof_revision":3}`. Rejection exits nonzero. This is a read-only
decision at inspection time, not a publish action or a future authorization
token. Recheck immediately before a separately authorized action. Any uncertainty
about whether an external action ran requires reconciliation with its actual
system; a gate receipt never proves execution.

## Limits and verification

The lock serializes this CLI's state transitions, not repository edits or external
services. Another process can change Git HEAD, files, or permissions after an
inspection. Path checks reduce accidental symlink misuse but do not defend against
a hostile filesystem owner racing parent directories. Normal Git status semantics
apply, including Git index flags. Evidence content is not authenticated, hashed,
or semantically evaluated; the spec/plan bytes are hashed. Required evidence is
checked again when gates use it. A state writer can still forge valid metadata.
Freshness fields reject unchanged stale requests from cooperating callers; they
cannot detect someone copying old evidence into a newly constructed request with
current identity fields. Native agent identity, execution liveness, and assignment
delivery/reconciliation still require the coordinator's companion records.

Directory fsync and advisory locking depend on local filesystem guarantees; NFS,
Windows, and power-loss behavior are not certified by these tests. If replacement
succeeds but later fsync or output delivery fails, read `status` to reconcile the
outcome before retrying. Reuse exact begin/completion IDs for idempotent replay.
The interruption test kills a subprocess just before `os.replace`; it does not
simulate power failure. There is no production failpoint or gate bypass.

Maintainers can run the offline suite from the source checkout (not installed):

```sh
python3 -m unittest discover -s packages/pstack/tests -p test_run_state.py
```

The suite uses selected-model/high as its explicit requested model/effort, fixture-only
unsigned commits with hooks disabled, concurrent command processes, and an
injected subprocess interruption. It performs no network or external actions.
