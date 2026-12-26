# Scope, approval and evidence

1. Discover the requested outcome, constraints, exclusions, acceptance criteria,
   available material, decisions and authority. Reuse current decisions, specs,
   plans and evidence on transfer or resume. Ask only about unresolved material
   choices, cost or authority. For a clear bounded edit, the instruction supplies
   scope and approval. Check the result inline; no project files are required.
2. For multi-stage work, write a concise spec with acceptance IDs, deliverables,
   assumptions and non-goals. Interactive spec approval is the default: present
   it and wait for approval. Explicit `auto`, `autonomous` or `no questions`
   permits a documented self-review of grounded choices, never extra authority,
   skipped quality checks or a substitute for required visual approval.
3. Bind approval to `spec_sha256`. Derive a separate plan with ordered tasks,
   inputs, owners, outputs, checks and evidence per acceptance ID. Record
   `plan_source_spec_sha256` and require a match before production. Changed spec
   bytes invalidate that binding; material changes reopen discovery and approval.
4. Keep one evidence ledger keyed by acceptance ID and artifact version or hash.
   Keep private state in an authorized private location. Recheck evidence affected
   by changes. Report done, verified, pending and blocked separately per phase;
   a missing check is not a pass. Never infer external authorization from scope.
