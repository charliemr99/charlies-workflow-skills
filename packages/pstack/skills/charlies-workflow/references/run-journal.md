# Durable run journal

The state CLI validates approval/candidate/attempt/check/review/hold metadata. It does not store a program graph, native agent IDs, a current playbook step, retry budgets or forge-operation outcomes. Keep those in one companion `handoff.md` outside versioned source, beside the state and immutable evidence files. The coordinator owns this journal; workers return reports without editing it.

Use the following fields and retain links to original requirements rather than copying a progressively shortened summary:

```text
Goal and done predicate:
Authorized terminal destination:
Original instructions and later directives: [durable references]
Spec, plan, approval and state: [absolute paths and approved hashes]
Selected model/effort; observed identity if available:
Standing restrictions and separately held targets:
Active playbook / current step / last completed step:
Repository / branch / current HEAD / base HEAD / dependency HEADs:
Units: ID | acceptance IDs | dependencies | owner | status | artifact
Native workers: local request ID | attempt ID | generation | native ID | scope | observed status
Required proof: acceptance ID | tested HEAD | command/surface | evidence | result
Pending actions: intent ID | exact action/target | expected HEAD | status | external ID/readback
Retry budget and attempts already spent:
Last reconciled observations and uncertainty:
Next dependency-ready action:
```

Update after a meaningful observed transition and before yielding. Write a temporary file then replace the journal when practical; do not treat an interrupted write or a missing report as completion. Persist external-operation intent before invoking it. If a response is lost, mark it uncertain and inspect the actual native agent or forge before deciding whether a retry is safe. A local intent ID is a correlation key, not a remote idempotency guarantee.

Before dispatch, get current state and pass its generation to `begin`. Persist the returned attempt/generation and the native spawn identity. Worker activity can advance generation even at the same commit; never fill an old check/review with a newly read generation. A verifier receives the exact HEAD, generation and proof revision it is reviewing and returns those same identities with its evidence. The proof revision covers checks and review verdicts. Check publication also uses the caller-observed proof revision; reconcile a conflict instead of overwriting a newer result. A changed generation requires fresh work or a separately justified evidence reuse decision with preserved tested inputs; never relabel stale receipts.

On pickup, read original directives, this entrypoint, the active playbook, state and journal. Reconcile actual Git, native agents and authorized forge state. Preserve completed artifacts, reject stale receipts, account for pending/uncertain actions and do not spawn a replacement while the original's outcome is unknown. Resume a user pause only with a new instruction naming the applicable hold and the current pause identity. A journal entry cannot grant permission or clear an independent target hold.

For a program, use a separate state per repository/candidate unit and one program journal for dependencies. One controller cannot atomically gate an entire multi-repository program. Avoid pretending a Markdown status table is a scheduler or a transactional queue. If continuation needs a future turn, state that explicitly and leave the next action concrete.
