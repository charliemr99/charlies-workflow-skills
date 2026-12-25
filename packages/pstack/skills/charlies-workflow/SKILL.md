# Private Mode coordination

This document belongs only to the verified Mode wrapper. Never search for or
invoke another workflow by this directory's name. The wrapper's authorization
and capability checks apply throughout, including after interruption.

1. Read [quality gates](references/quality-gates.md) and
   [native coordination](references/codex-coordination.md). Reuse the original
   requirements, constraints, approved artifacts and proof where still valid.
   Verify the actual repository, HEAD, scope, model and effort. A changed
   requirement or candidate invalidates dependent approvals or proof.
2. Use the returned state path and its sibling [run journal](references/run-journal.md).
   Record the wrapper revision, resource digest and actual run identity. Follow
   the [controller protocol](../../docs/run-state.md): initialize once with the
   approved inputs, then bind the clean candidate. For existing state, inspect
   status first; never initialize over it. Keep artifacts beside state, not in
   the verified resource tree or source. The coordinator alone writes state.
3. Choose [Autonomous run](playbooks/autonomous-run.md) for a bounded change or
   [Orchestrate](playbooks/orchestrate.md) for multiple dependent units. Each
   unit needs a disjoint write scope, acceptance criteria and independent proof.
   Serialize writers per controller. Record begin before dispatch and complete
   only observed attempts. Reconcile changes to HEAD before admitting evidence.
4. [Pause safely](playbooks/pause-safely.md) immediately on a hold. Follow
   [Session pickup](playbooks/session-pickup.md) on interruption. Preserve
   pending outcomes and require fresh authorization for the exact pause.
5. Check the final HEAD independently. Report completed, verified, pending
   and blocked work separately with evidence and the next safe action. Return
   only scoped results to a caller, never private state. Never invoke Stack.
   Local delivery is the default; a recorded grant cannot expand live authority.
