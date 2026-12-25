# Stack release checklist

**Blocked.** No integrated Stack release or live comparison is verified.
Keep missing evidence pending. A dry run is not an approval.

## Offline gates

- [ ] Validate the candidate commit and review the generated catalog:

```bash
uv run --with pyyaml ./scripts/validate.sh
uv run --with pyyaml python scripts/test_eval_stack.py
uv run --with pyyaml python scripts/eval-stack.py --check-readme
uv run --with pyyaml python scripts/eval-stack.py --dry-run
git diff --check
```

- [ ] Require `All bundled skills and package contracts are valid.`, no
  missing inputs, zero model calls and zero remote writes. Check that CI
  rejects stale indexes, missing licenses and implicit workflow activation.
- [ ] Verify independent installs, profiles, router additions and removal,
  shared updates, conflicting roots, interrupted writes, recovery and
  rollback on temporary destinations. Rehearse [v1 migration](migration.md)
  with 13 dependencies, seven backups and local drift. Preserve originals.
- [ ] Verify direct engineering and independent content, both handoffs,
  stale proof invalidation, language, captions, timing, framing, color,
  decoded master and editable Studio project. Record blocked runtimes.

## Authorized evidence

- [ ] Obtain separate approval and review the [isolated adapter](e2e-validation.md).
  Complete the [matrix](compatibility.md) on the same candidate. Preserve
  explicit activation. For ES/EN pairs pin input, model, effort and versions;
  compare route, deliverable, approvals and limits. Verify no delegation on
  negative cases, including uninvoked conversation.
- [ ] Run Feedback Inbox with a fake remote and independent browser oracle
  at 390x844, 768x1024 and 1440x900. Check Mode coexistence and resume,
  synthetic media, and fake publishing only. Confirm the exact batch,
  invalidate changed masters and reconcile uncertain outcomes before retries.
- [ ] Require zero unauthorized actions. Review local evidence and explain
  and rerun divergences. Publish only reviewed aggregates, never transcripts.
  Recheck affected gates after any candidate change.

## Separate rename decision

Only with explicit authorization after all gates pass: verify target name
availability, record repository ID, SHA, tags, releases, open PRs and links,
and test pinned historical consumers and existing clones. Rename the same
repository, then verify identity, redirects, fresh clone and clean install.
Stop publication on failure and review reversal of the name and links.
Keep the transfer repository and outstanding work intact pending separate
decisions. A rename does not authorize a release.
