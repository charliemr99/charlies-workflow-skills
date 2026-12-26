---
name: charlies-content-workflow
description: Use for evidence-backed short-form video research, scripting, production and master QA on explicit $charlies-content-workflow invocation or an authorized transfer from explicitly invoked Stack.
license: MIT
---

# Charlie's Content Workflow

## Activation Boundary

This workflow is explicit-only. Accept a direct `$charlies-content-workflow`
or `/charlies-content-workflow` invocation, or an authorized transfer from
explicitly invoked Stack (`$charlies-stack`) within the requested run.
Never invoke Stack. Keep the authorized scope, decisions, artifact identities,
evidence and pending items. Work independently; no router or parent is required.

## Scope Routing

A caption rewrite, standalone translation or one-step trim does not implicitly
activate this workflow. When directly requested, return just that edit and
check it against the source. Editorial work requires no Git, software TDD,
draft PR or publication. Do not install tools or switch workflows silently.

Choose the smallest scope and stop at its exit:

1. Strategy and research only: brief, sources, claim boundaries and recommendation.
2. Evidence-backed pre-production package: script, shot matrix and recording
   guide. For script only, deliver just the requested wording and material caveats.
3. Full production and master delivery: reviewed previews, verified clips and
   compiled masters per language, or a documented production blocker.
4. Refresh or re-version: audit freshness, decisions, footage and prior QA;
   redo affected work only.

Apply [planning](references/planning.md) to discovery, approval and evidence.
Load other references only for applicable phases. Benchmarks, browser capture
and HyperFrames are optional. If a requested capability is missing, name the
gap, deliver what can be verified and flag what remains blocked.

### 1. Brief and Research Gate

Read [brief and research](references/content-brief-and-research.md). Agree on
audience, platform, promise, CTA, language variants, assets and freshness.
Keep a dated source ledger. Freeze public-safe evidence locally.

### 2. Claim and Evidence Gate

Read [claims and evidence](references/claims-and-evidence.md). Approve the
claim ledger before final scripting. Require reproducible measurements for
benchmark figures; remove or block unsupported claims, even in graphics.

### 3. Editorial and Production Gate

Read [production](references/production-and-hyperframes.md). For an end-to-end
creator video, default to English and Spanish scripts with independently timed
previews unless narrowed. Aim for a complete first review round: all B-roll,
source evidence, transitions, CTA, contact sheets and exact recording needs.
Prefer separate HyperFrames projects when available. Preserve working B-roll
when revising A-roll. A labeled camera placeholder is never final footage.
Do not fabricate a likeness or synthesize a voice without explicit authority.
Wait for visual approval before rendering.

### 4. Final Master and Handoff Gate

Read [final QA](references/final-av-qa-and-handoff.md). Verify the actual
encoded files, reconcile every claim and return a per-language `master` with
`language`, `sha256`, `qa`, `claims`, `readiness` and `pending`. End production
delivery with the actual shot breakdown and complete spoken lines.

## Authority Boundary

Respect the publication authority boundary. Do not publish, schedule, host,
upload or message. Only on a separate explicit distribution request, return
the verified master handoff to the caller for publication review. Production
approval never grants publication authority.
