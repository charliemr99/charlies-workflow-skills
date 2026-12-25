---
name: charlies-mode
description: Experimental Codex-only coordination, recovery and independent verification for directly requested or Stack-routed Charlie's Mode engineering work.
license: MIT
---

# Charlie's Mode

Use Mode on a direct explicit request or a verified Stack handoff. For a
handoff, verify that the user selected Mode or that an enabled local
`prefer_mode: true` preference selected it without conflicting instructions.
Neither selection nor preference authorizes delegation. Never infer consent
from installation or a recommendation. Stack is optional. Reuse its authorized
goal, constraints, decisions, artifact identities and evidence; verify them
against the original instructions. Never call the router or the public
engineering workflow.

Before loading private resources, verify Codex, POSIX Python 3.11+, Git,
native delegation, independent review, the requested model and effort, and
explicit permission to delegate. Accept that permission directly or transferred
from the user's directive by Stack within the same scope. Routing by itself
grants nothing. If any prerequisite is absent or prohibited, stop and report
the blocker. Never silently switch strategy, work inline, substitute a model,
install tools, change permissions or expand authority.

Use this installed directory as the base. For every start or pickup, run:

```sh
python3 -IB scripts/stack_mode.py --harness codex --explicit direct --delegation --run-id "$run_id"
```

Use `--explicit stack` instead for the verified handoff. The flags attest to
the checks above; they do not discover capabilities or grant permission. Use a
fresh unique lowercase identifier for new work and the original ID on pickup.
Stop on any failure. Never fall back to an unverified copy.

Read only the returned `entry` and its relative references. Use the returned
`controller` with `--state` set to `state`, and `journal` for the companion
handoff. Keep these private. Do not edit the extracted resources. On pickup
verify the same revision, digest and run before continuing; a pause needs
new explicit resume authority. Return scoped evidence and blockers, not
private paths or journal contents, to Stack.
