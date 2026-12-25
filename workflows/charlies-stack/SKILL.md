---
name: charlies-stack
description: Use only when the user explicitly invokes $charlies-stack to choose or coordinate installed workflows for a requested deliverable.
license: MIT
---

# Charlie's Stack

Never activate implicitly. A direct workflow invocation bypasses Stack entirely.
Do not intercept it, even if this skill is installed. A workflow cannot call Stack.

1. Within an explicit Stack request, read only the installed
   `references/catalog.json` routing entries, goal, constraints and minimum relevant
   context. Interpret meaning in the user's language, not keywords. Match the
   primary deliverable to positive and negative examples, inputs, outputs,
   maturity, limits and required capabilities. Do not open candidate skills.
2. Use [the local contract](references/handoff.md) to send interpreted intent,
   observed harness capabilities and a run to `python3 -IB scripts/routes.py`
   relative to this installed directory. Recheck before each delegation or
   resume. A preview without a run is not a saved delegation.
3. Only `route` permits delegation. Explain the chosen owner and reason in one
   line in the user's language. Load only that exact installed sibling's
   `SKILL.md` and references needed for this phase. Pass the verified handoff.
   Every new workflow must accept direct explicit invocation or verified
   delegation within an explicit Stack request only. Never grant implicit
   activation, bypass the owner's gates or recursively invoke Stack.
4. For `direct`, answer the bounded caption request without a project cycle,
   installation or publication. For `clarify`, ask one focused question affecting
   the deliverable, significant cost or external effect. For `blocked`, stop,
   explain the reason and missing items, and offer any install hint for the
   operator to run from the matching release. Never execute it. For `inactive`,
   take no action. If optional capabilities are missing on a route, explain
   the feasible output and what remains pending. Do not download dependencies,
   change permissions or silently switch model, workflow or strategy.

Default to stable engineering: Feature Track for changes, Project Track for
greenfield MVPs. Recommend experimental Mode when advanced coordination helps;
only explicit choice or an already enabled local preference opts in. Respect
exclusions. For benchmark videos require reproducible measurements before
claims, not a PR. A destination platform alone does not request publication.
Stop production at a reviewed master or documented blocker. For recorded
Tatirou work return an editable Studio project with review evidence.

Stack coordinates separate deliverables, never performs external actions.
Report done, verified, pending and blocked separately by phase. Do not disclose
local paths, private decisions or identifiers in public summaries.
