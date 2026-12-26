### Pause safely

Preserve a cold-start resume point. User pause is distinct from compaction, which normally requires recovery and continuation.

1. Record pause immediately in durable state with exact target/directive/reason. Start no dependent work or external actions. Tell native workers to stop at safe boundaries and inspect actual status before assuming they stopped.
2. Preserve tracked/untracked edits, staged state, process ownership, reports, current head/base and uncertain external actions. Never reset, delete, publish or change permissions to pause. WIP commits require permission; otherwise retain checkout and a scoped external patch/archive if needed.
3. Save active playbook/step, original goal, acceptance IDs, approval digests, grants, requested/observed models, standing directives, worker identities, current evidence and precise next action. Keep missing liveness/remote outcomes uncertain.
4. Report durable location and paused scope. No timeout resumes work. A separately held target remains held when other work continues.

Record the current `pause_id` and state generation in the companion run journal. A later resume must match that specific hold; do not reuse an approval prepared for an earlier pause.
