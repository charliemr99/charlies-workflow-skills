# Offline publishing runbook

Use Python 3.11+ with system timezone data. From this entry run
`python3 -IB scripts/publishing.py` with one JSON object on stdin:
`{"request": {...}, "state": null}` for a new batch. On resume always supply
the last returned `state` and refresh input from original sources. Keep the
journal, file paths, review and evidence private, outside version control.
Only one trusted local writer may advance the journal. No adapter is bundled.

## Request

- `harness`: `codex`. `file`: absolute path to the finished local file.
- `master`: the final content record with `language`, lowercase `sha256`,
  `readiness: "final"`, empty `pending`, `qa` evidence IDs and `claims` IDs.
  Direct entry uses the same fields without requiring the content workflow.
- `qa`: independently reviewed record with matching `sha256`, `language`,
  `evidence` (same ordered IDs), and `passed: true`. Check the actual compiled
  output evidence before using the record. Rehash at each review and
  confirmation. Changed bytes invalidate QA and approval; repeat QA first.
- `claim_ledger`: map each final claim ID to `status: "verified"`, allowed
  `wording`, nonempty `sources` IDs and offset-aware ISO `valid_until` covering
  the last delivery. Use an empty object for no claims. Check copy against
  allowed wording manually. Never invent QA, claim records or observations.
- `accounts` and `destinations`: separate arrays per [routing](account-routing.md).
- `batch`: nonempty ordered rows. Show every field verbatim: `account`,
  `platform`, `language`, `sha256`, `copy`, `schedule` (future ISO date and time
  with offset) and `timezone` (matching IANA zone). Also show the exact file,
  simulation-only action, review ID and expiry. No abbreviated copy.
- For a routed request also supply the current Stack `handoff` unchanged.
  Require publishing ownership, deliverable `publish`, no exclusion, matching
  `artifacts.master` and `external: "none"`. The review binds `pending` along
  with goal, scope, version, decisions and artifacts. Require `pending: []`
  at preview and confirmation. Treat every outstanding item as unresolved,
  including withdrawn destination approval. Checkpoint the block, resolve
  it in Stack and review again with a new ID. Do not drop a blocked handoff
  to retry directly. A scope change needs a new authorized run. Never use
  handoff approvals for this action. Direct entry omits `handoff` entirely.

## Journal trust boundary

The review ID stays fixed across an attempt and its lookup. A separate
`journal_sha256` covers all other state fields, including the review ID,
status and any post IDs. It detects accidental edits, not forgery, deletion
or rollback to an earlier valid checkpoint. The trusted caller must supply
the latest journal and current inputs, serialize transitions and prevent
replay. Use `null` only for a genuinely new batch.

A missing or invalid checksum (including an older journal without one)
returns `blocked` with `reconciliation_only: true` and no effect. This block
cannot be cleared by resubmitting the request. Preserve the damaged journal
and reconcile independently against trusted simulation records. Never
recompute the checksum, restore a preview or start over to retry an attempt.

## Transitions and authority

1. A valid preview is `prepared`; no effect. Invalid inputs are `blocked`.
   Resolve blockers and show the whole batch again. Missing or corrupted
   journal after an attempt: stop and reconcile, never start over.
2. Ask whether to simulate this exact batch. Only after a new affirmative
   answer to that review may the trusted caller pass
   `--confirm-simulation REVIEW` separately, or `confirm=review` to
   `step(request, state, *, confirm=None, observation=None)`. Never populate
   it automatically or from input JSON. The ID binds the review, not identity
   or consent. Expiry (15 minutes), changed context, path or any row requires
   fresh review and `awaiting-confirmation` once valid. No real authority.
3. Checkpoint returned `state` **before** consuming any `effect`. A confirmed
   attempt becomes `unknown` before the single `simulate-publish` effect.
   Never replay an old state or effect. Without a simulation adapter stop;
   do not claim completion. On lost response record `external: "uncertain"`
   in Stack. Resume the original journal; only `simulate-lookup` is allowed.
4. The local simulation host may pass an independent lookup as the Python
   keyword `observation`: original `review`, identical ordered `batch`, and
   one distinct nonempty `post_ids` entry per row in order. Only a complete
   match becomes terminal `verified` (simulation only). Missing or partial
   observations remain `unknown`; never resubmit automatically.
